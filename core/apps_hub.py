"""Каталог, поиск и подтверждённый запуск."""
import json
import os
import re
import subprocess
import webbrowser
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit
from .file_opsec import hashes, verify_signature
from .models import AppEntry, AppStatus
from .paths import WINDOWS, DATA, locate, executable
from .network_guard import NetworkGuard
from .task_runner import UserError, checkpoint

PLATFORM = "windows" if WINDOWS else "linux"


def allowed(app: AppEntry) -> bool:
    """Сопоставление домена целиком без допуска произвольных поддоменов."""
    u = urlsplit(app.official_url)
    return (u.scheme == "https" and u.hostname in app.allowed_domains and u.username is None
            and u.port in (None, 443) and not re.search(r"[\s\\]", app.official_url))


def load(path: Path = DATA / "privacy_apps.json") -> list[AppEntry]:
    """Не использовать некорректный каталог."""
    entries = [AppEntry(**row) for row in json.loads(path.read_text(encoding="utf-8"))]
    if len(set(a.id for a in entries)) != len(entries) or any(
        not allowed(a) or a.kind not in ("desktop_app", "cli_tool", "web_service", "mobile_ref", "os_image")
        or not re.fullmatch("[a-z0-9_-]+", a.id) or not a.summary or not a.caveats
        or any(not re.fullmatch(r"[\w .+-]+", name) for names in a.executables.values() for name in names)
        for a in entries
    ):
        raise UserError("Ошибка проверки каталога")
    return entries


def _index() -> dict[str, str]:
    result = {}
    if WINDOWS:
        for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            if var not in os.environ:
                continue
            root = Path(os.environ[var])
            for base, dirs, files in os.walk(root):
                checkpoint()
                if len(Path(base).relative_to(root).parts) >= 3:
                    dirs.clear()
                dirs[:] = [n for n in dirs if not Path(base, n).is_symlink()][:250]
                for n in files:
                    if n.lower().endswith(".exe"):
                        result.setdefault(n.lower(), str(Path(base, n)))
    return result


def scan(entries: list[AppEntry], manual: dict[str, str], deep: bool = False) -> dict[str, AppStatus]:
    """Поиск только среди известных имён и путей."""
    import psutil
    processes, paths = set(), set()
    for proc in psutil.process_iter(["name", "exe"]):
        try:
            processes.add((proc.info["name"] or "").lower())
            paths.add(os.path.normcase(proc.info["exe"] or ""))
        except psutil.Error:
            continue
    index = _index() if deep else {}
    result = {}
    for a in entries:
        checkpoint()
        found = flat = ""
        names = a.executables.get(PLATFORM, [])
        candidates = [manual.get(a.id, ""), *a.common_paths.get(PLATFORM, []),
                      *(locate(n) for n in names), *(index.get(n.lower(), "") for n in names)]
        for candidate in candidates:
            if candidate.startswith("flatpak:"):
                appid = candidate[8:]
                if re.fullmatch(r"[a-zA-Z0-9._-]+", appid) and any((base / appid).is_dir() for base in
                        [Path.home()/".local/share/flatpak/app", Path("/var/lib/flatpak/app")]):
                    found = locate("flatpak")
                    if found:
                        flat = appid
                        break
            elif candidate:
                try:
                    found = executable(os.path.expandvars(os.path.expanduser(candidate)), candidate == manual.get(a.id))
                    break
                except (ValueError, OSError):
                    continue
        running = bool(found and not flat and os.path.normcase(found) in paths) or any(n.lower() in processes for n in a.process_names)
        result[a.id] = AppStatus(found, running, flat)
    return result


def launch(app: AppEntry, status: AppStatus, guard: NetworkGuard, use_proxy: bool = False) -> None:
    """Запуск подтверждённого файла. Настройки среды действуют только на дочерний процесс."""
    guard.ensure_online()
    binary = executable(status.path, True)
    args = [binary]
    if status.flatpak:
        if binary != locate("flatpak") or "flatpak:" + status.flatpak not in app.common_paths["linux"]:
            raise UserError("Проверьте Flatpak ID")
        args += ["run", status.flatpak]
    env = {k: v for k, v in os.environ.items() if k.lower() not in ("all_proxy", "http_proxy", "https_proxy", "no_proxy")}
    if app.kind not in ("desktop_app","cli_tool"):
        raise UserError("Доступна только справка")
    if use_proxy and app.id == "tor":
        raise UserError("Tor Browser использует собственную маршрутизацию")
    with guard.route("app_launch", "" if use_proxy else "direct") as (epoch, proxy):
        if proxy:
            if urlsplit(proxy).username is not None:
                raise UserError("Передача логина или пароля дочернему приложению запрещена")
            env.update(ALL_PROXY=proxy, HTTP_PROXY=proxy, HTTPS_PROXY=proxy)
            key = guard.route_id("app_launch")
            with guard.tunnels.mutex:
                if key in guard.tunnels.pool:
                    guard.tunnels.pool[key].manual = True
        guard.ensure_online(epoch)
        subprocess.Popen(args, shell=False, start_new_session=True, env=env)


def open_site(app: AppEntry, guard: NetworkGuard) -> None:
    """Только после подтверждения пользователем."""
    guard.ensure_online()
    if guard.hub_proxy:
        raise UserError("Для общего прокси Hub выберите изолированный браузер")
    if not allowed(app) or not webbrowser.open(app.official_url):
        raise UserError("Не удалось открыть разрешённый сайт")


def verify_installer(file_path: Path, expected_sha256: str | None = None, signature_path: Path | None = None,
                     progress: Callable[[float], None] | None = None) -> dict[str, str]:
    """Вычисление без запуска проверяемого файла."""
    result = hashes(file_path, progress)
    if expected_sha256:
        if not re.fullmatch("[0-9a-fA-F]{64}", expected_sha256):
            raise UserError("Введите 64 шестнадцатеричные цифры SHA-256")
        result["SHA-256"] = "Совпадает" if result["sha256"] == expected_sha256.lower() else "НЕ СОВПАДАЕТ"
    if signature_path:
        result["PGP"] = verify_signature(file_path, signature_path)
    return result
