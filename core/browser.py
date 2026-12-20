"""Одноразовый профиль Chromium с проверяемым выходом через сохранённый маршрут."""
from __future__ import annotations

import ipaddress
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from .network_guard import NetworkGuard
from . import geonode
from .navigation import site_url
from .paths import executable, locate, WINDOWS
from .task_runner import UserError, Token


PROJECT_CHANNEL = "https://t.me/privacyguard_hub"
CHROME_PATH = "Google/Chrome/Application/chrome.exe"


def _find_browser(names: tuple[str, ...], windows_paths: tuple[str, ...]) -> str:
    for name in names:
        found = locate(name)
        if found:
            return found
    if WINDOWS:
        for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            if var not in os.environ:
                continue
            for path in windows_paths:
                try:
                    return executable(str(Path(os.environ[var]) / path))
                except (ValueError, OSError):
                    continue
    return ""


def discover() -> str:
    """Искать только известные браузеры в стандартных местах."""
    return _find_browser(
        ("chromium", "chromium-browser", "google-chrome", "brave-browser", "chrome.exe", "msedge.exe"),
        (CHROME_PATH, "Microsoft/Edge/Application/msedge.exe", "BraveSoftware/Brave-Browser/Application/brave.exe"),
    )


def channel_browser() -> tuple[str, str]:
    """Предпочесть Chrome, предложить Chromium при отсутствии Chrome."""
    names = ("chrome.exe",) if WINDOWS else ("google-chrome", "google-chrome-stable")
    chrome = _find_browser(names, (CHROME_PATH,))
    if chrome:
        return "Chrome", chrome
    chromium = _find_browser(("chromium", "chromium-browser"), ())
    return ("Chromium", chromium) if chromium else ("", "")


def open_channel(binary: str, guard: NetworkGuard, epoch: int) -> None:
    """Открыть только адрес канала после подтверждения прямого запуска."""
    guard.ensure_online(epoch)
    try:
        path = executable(binary)
    except (ValueError, OSError):
        raise UserError("Браузер недоступен. Проверьте установку Chrome или Chromium.") from None
    with guard.lock:
        guard.ensure_online(epoch)
        if guard.hub_proxy:
            raise UserError("Для общего прокси Hub выберите изолированный браузер")
        subprocess.Popen([path, PROJECT_CHANNEL], shell=False, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def browser_args(binary: str, folder: str, proxy: str, private: bool, url: str = "") -> list[str]:
    """Только SOCKS5 по IP без логина и пароля в аргументах процесса."""
    u = urlsplit(proxy)
    if u.scheme != "socks5h" or not u.hostname or not u.port or u.username is not None:
        raise UserError("Нужен VLESS или SOCKS5h без пароля и логина")
    try:
        addr = ipaddress.ip_address(u.hostname)
    except ValueError:
        raise UserError("Для SOCKS5h укажите IP сервера вместо доменного имени") from None
    host = f"[{addr}]" if addr.version == 6 else str(addr)
    args = [binary, "--user-data-dir=" + folder, "--disk-cache-dir=" + str(Path(folder)/"Cache"),
            "--proxy-server=socks5://" + host + ":" + str(u.port), "--host-resolver-rules=MAP * ~NOTFOUND",
            "--disable-quic", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            "--disable-sync", "--disable-background-mode", "--disable-background-networking",
            "--no-first-run", "--no-default-browser-check", "--disable-extensions"]
    if private:
        args.append("--inprivate" if Path(binary).name.lower()=="msedge.exe" else "--incognito")
    return [*args, site_url(url) if url else "about:blank"]


class BrowserSession:
    """Отдельный процесс, блокировка повторного запуска и очистка временного каталога."""
    def __init__(self, guard: NetworkGuard) -> None:
        self.guard = guard
        self.busy = threading.Lock()
        self.running = threading.Event()

    def launch(self, token: Token, key: str, binary: str, utc: bool, private: bool, url: str = "") -> None:
        """Сравнить IP до запуска. Смена профиля или Offline завершает сеанс."""
        g = self.guard
        g.ensure_online()
        if not key or key == "direct":
            raise UserError("Выберите профиль из хранилища")
        if not self.busy.acquire(False):
            raise UserError("Браузер уже запущен")
        try:
            token.check()
            path = executable(binary, True)
            if Path(path).stem.lower() not in ("chromium","chromium-browser","google-chrome","google-chrome-stable",
                                                "chrome","msedge","brave","brave-browser","brave-browser-stable"):
                raise UserError("Выберите поддерживаемый Chromium, Chrome, Edge или Brave")
            revision, expected = g.tunnels.binding(key)
            if not expected:
                raise UserError("Сначала сохраните ожидаемый адрес выхода")
            with g.route("app_launch",key) as (epoch, proxy), tempfile.TemporaryDirectory(prefix="pgh-") as folder:
                if g.tunnels.revision != revision:
                    raise UserError("Профиль изменился во время запуска")
                args = browser_args(path,folder,proxy,private,url)
                env = {k:v for k,v in os.environ.items() if k.lower() not in
                       ("http_proxy","https_proxy","all_proxy","no_proxy","chrome_user_data_dir")}
                if utc and not WINDOWS:
                    env["TZ"] = "UTC"
                if key in g.tunnels.free_ids():
                    actual = geonode.exit_ip(g.get(geonode.IP_ECHO,"app_launch",key))
                else:
                    actual = str(ipaddress.IPv4Address(g.get(g.config.ipv4,"app_launch",key)))
                if actual != expected:
                    raise UserError("Внешний IPv4 не совпал с сохранённым. Запуск отменён")
                with g.tunnels.mutex, g.lock:
                    g.ensure_online(epoch)
                    if g.tunnels.revision != revision or not g.tunnels.available(key):
                        raise UserError("Маршрут изменился. Проверьте профиль")
                    token.check()
                    proc = subprocess.Popen(args,env=env,shell=False,start_new_session=True,
                                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                self.running.set()
                try:
                    while proc.poll() is None:
                        if token.stop.wait(.2) or g.offline or g.epoch != epoch or g.tunnels.revision != revision:
                            break
                        if not g.tunnels.available(key):
                            break
                    if proc.returncode:
                        raise UserError("Браузер завершился с ошибкой")
                finally:
                    self.running.clear()
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait(timeout=3)
        finally:
            self.busy.release()
