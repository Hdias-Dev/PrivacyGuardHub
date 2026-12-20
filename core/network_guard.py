"""Единая политика исходящих запросов и жизненного цикла соединений."""
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from contextlib import contextmanager, suppress
from concurrent.futures import CancelledError
from typing import Iterator, TYPE_CHECKING, Any
from urllib.parse import urlsplit
from .config import Config
from . import geonode
from .task_runner import UserError, current_token, bounded_read, checkpoint
from .tunnel_models import TunnelTestResult

if TYPE_CHECKING:
    from .tunnel_manager import TunnelManager


class OfflineModeError(UserError):
    """Сетевое действие запрещено глобальной политикой."""
    def __init__(self) -> None:
        super().__init__("Сеть заблокирована режимом Offline")


def free_port() -> int:
    """Выбрать локальный порт без обращения к сети."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _socks5h_transport(proxy: str) -> Any:
    """Ограничить ожидание приветствия и CONNECT, оставив DNS на стороне SOCKS5."""
    from httpx_socks import SyncProxyTransport
    return SyncProxyTransport.from_url(proxy.replace("socks5h://", "socks5://", 1),
                                       rdns=True, trust_env=False)


class NetworkGuard:
    """Смена поколения отменяет разрешения даже при быстром Offline → Online."""
    tunnels: "TunnelManager"

    def __init__(self, config: Config) -> None:
        self.config = config
        self.offline = config.offline_mode
        self.epoch = 0
        self.hub_proxy = ""
        self.hub_unavailable = False
        self.lock = threading.RLock()
        self.resources: dict[Any, int] = {}
        self._metadata: dict[tuple[str,str],tuple[float,str]] = {}

    def ensure_online(self, epoch: int | None = None) -> None:
        """Проверить приоритет Offline перед транспортом."""
        if self.offline or (epoch is not None and epoch != self.epoch):
            raise OfflineModeError
        token = current_token.get()
        if token:
            token.check()

    def switch(self, offline: bool) -> None:
        """Синхронно закрыть доступ новым операциям."""
        with self.lock:
            self.offline = offline
            if offline:
                self.epoch += 1
                self._metadata.clear()

    def cleanup(self) -> None:
        """Закрыть отозванные ресурсы в фоновом потоке."""
        self._close_revoked()
        self.tunnels.stop_all()

    def _close_revoked(self) -> None:
        with self.lock:
            old = [(r, gen) for r, gen in self.resources.items() if gen != self.epoch]
        for r, gen in old:
            # Пока один клиент закрывается, другие могут завершиться самостоятельно.
            with self.lock:
                if self.resources.get(r) != gen:
                    continue
                del self.resources[r]
            with suppress(Exception):
                r.close()

    def set_hub_proxy(self, key: str, epoch: int) -> None:
        """Применить проверенный прокси на время сеанса или вернуть матрицу маршрутов."""
        if key:
            self.ensure_online(epoch)
            if self.hub_proxy:
                raise UserError("Сначала отключите текущий прокси Hub")
            revision, expected = self.tunnels.binding(key)
            if key not in self.tunnels.free_ids() or not expected:
                raise UserError("Выберите проверенный профиль GeoNode")
            try:
                payload = bounded_read(lambda: self.get(geonode.IP_ECHO, "default", key),
                                       geonode.VERIFY_SECONDS, lambda: self.ensure_online(epoch))
            except TimeoutError:
                raise UserError("Прокси не ответил вовремя. Выберите другой IP или повторите проверку.") from None
            try:
                actual = geonode.exit_ip(payload)
            except ValueError:
                raise UserError("Не удалось подтвердить IPv4 выхода. Маршруты не изменены") from None
            if actual != expected:
                raise UserError("IPv4 выхода изменился. Перепроверьте список GeoNode")
        self.set_hub_verified(key, epoch, revision if key else 0)

    def set_hub_verified(self, key: str, epoch: int, revision: int) -> None:
        """Включить ранее проверенный профиль при неизменной версии хранилища."""
        with self.hub_change(key, epoch):
            if key and revision != self.tunnels.revision:
                raise UserError("Хранилище изменилось. Повторите подключение")

    @contextmanager
    def hub_change(self, key: str, epoch: int) -> Iterator[None]:
        """Опубликовать новый маршрут только после успешной записи под теми же замками."""
        with self.tunnels.mutex, self.lock:
            checkpoint()
            if key:
                self.ensure_online(epoch)
            elif epoch != self.epoch or not self.hub_proxy:
                raise UserError("Состояние сети изменилось. Проверьте маршрут")
            yield
            self.hub_unavailable = False
            self.hub_proxy = key
            self.epoch += 1
            self._metadata.clear()
        # Маршрут уже изменён, доступ по старому поколению отозван.
        # Закрытие клиента с незавершённым чтением может задержаться.
        token = current_token.get()
        if token is None:
            self._close_revoked()
        else:
            token.after_result.callback(self._close_revoked)

    def route_id(self, action: str, override: str = "") -> str:
        """Пустая строка означает наследование."""
        routes = self.config.action_routing
        return self.hub_proxy or override or routes.get(action, routes.get("default", "direct"))

    @contextmanager
    def route(self, action: str, override: str = "") -> Iterator[tuple[int, str]]:
        """Удерживать выбранный процесс на время операции."""
        epoch = self.epoch
        self.ensure_online(epoch)
        key = self.route_id(action, override)
        if self.hub_unavailable:
            raise UserError("Прокси Hub не прошёл проверку. Ожидается рабочий IP")
        if self.hub_proxy and override and override != self.hub_proxy:
            raise UserError("Подключён общий прокси Hub. Отключите его для смены маршрута")
        if key == "direct":
            self.ensure_online(epoch)
            yield epoch, ""
        else:
            with self.tunnels.acquire(key, epoch) as proxy:
                self.ensure_online(epoch)
                yield epoch, proxy

    @contextmanager
    def track(self, resource: Any, epoch: int) -> Iterator[None]:
        """Учёт закрываемых сетевых объектов."""
        registered = False
        try:
            with self.lock:
                self.ensure_online(epoch)
                self.resources[resource] = epoch
                registered = True
            yield
        finally:
            with self.lock:
                close_here = not registered or self.resources.pop(resource, None) is not None
            if close_here:
                resource.close()

    def ready(self, port: int, epoch: int) -> bool:
        """Проверка локального SOCKS5 handshake."""
        self.ensure_online(epoch)
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=.4) as sock:
                sock.sendall(b"\x05\x01\x00")
                return sock.recv(2) == b"\x05\x00"
        except OSError:
            return False

    def clear_cache(self) -> None:
        """Забыть справочные сведения о выходных IP."""
        with self.lock:
            self._metadata.clear()

    def ip_metadata(self, route: str, address: str) -> str:
        """Использовать только публичные сведения о подтверждённом адресе."""
        self.ensure_online()
        with self.lock:
            hit = self._metadata.get((route,address))
            if self.config.cache_metadata and hit and hit[0] > time.monotonic():
                self.ensure_online()
                return hit[1]
        return self.get("https://ipinfo.io/json","leak_check",route,metadata_ip=address)

    def _remember(self, route: str, address: str, result: str, headers: Any, epoch: int) -> None:
        policy = headers.get("cache-control","").lower()
        match = re.search(r"(?:^|,) *max-age=([0-9]{1,9})(?:,|$)",policy)
        if (not match or "public" not in policy or "set-cookie" in headers or "vary" in headers or
                any(x in policy for x in ("private","no-store","no-cache"))):
            return
        data = json.loads(result)
        if not isinstance(data,dict) or data.get("ip") != address:
            return
        ttl = min(300,int(match[1])-int(headers.get("age","0")))
        if ttl <= 0:
            return
        minimal = json.dumps({k:str(data.get(k,"?"))[:120] for k in ("org","country")})
        with self.lock:
            self.ensure_online(epoch)
            if self.config.cache_metadata:
                if len(self._metadata)>=32:
                    self._metadata.pop(next(iter(self._metadata)))
                self._metadata[route,address] = (time.monotonic()+ttl,minimal)

    @contextmanager
    def transport(self, action: str, override: str = "", timeout: float = 7) -> Iterator[tuple[int,Any]]:
        """Изолированный HTTP-клиент для проверок и явно запрошенных загрузок."""
        self.ensure_online()
        import httpx
        from httpx_socks import SyncProxyTransport
        from python_socks import ProxyError
        with self.route(action, override) as (epoch, proxy):
            try:
                opts: dict[str, Any] = {}
                scheme = urlsplit(proxy).scheme
                if scheme in ("socks5", "socks4a", "http", "https"):
                    extra: dict[str, Any] = {"rdns": scheme != "socks5"}
                    if scheme == "https":
                        extra["proxy_ssl"] = ssl.create_default_context()
                    address = proxy.replace("socks4a:", "socks4:", 1).replace("https:", "http:", 1)
                    opts["transport"] = SyncProxyTransport.from_url(address, **extra)
                elif scheme == "socks5h":
                    opts["transport"] = _socks5h_transport(proxy)
                elif proxy:
                    raise UserError("Неподдерживаемый транспорт")
                client = httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False, **opts)
                with self.track(client,epoch):
                    self.ensure_online(epoch)
                    yield epoch,client
            except (UserError, CancelledError):
                raise
            except (httpx.TimeoutException, TimeoutError):
                self.ensure_online(epoch)
                raise UserError("Истекло время ожидания ответа. Проверьте подключение или выберите другой IP.") from None
            except (httpx.HTTPError, ProxyError, OSError):
                self.ensure_online(epoch)
                raise UserError("Ошибка HTTPS. Проверьте DNS, прокси и доступность сервиса") from None

    def get(self, url: str, action: str, override: str = "", *, metadata_ip: str = "") -> str:
        """Только ограниченный по размеру ответ HTTPS без перенаправлений."""
        return self._get(url, action, override, metadata_ip=metadata_ip)

    def geonode_sessions(self, username: str, password: str) -> geonode.SessionSummary:
        """Одноразовая Basic-аутентификация только на API аккаунта GeoNode."""
        self.ensure_online()
        if (not username or not password or ":" in username or len(username) > 256 or
                len(password) > 1024 or re.search(r"[\x00-\x1f\x7f]",username + password)):
            raise UserError("Укажите логин и пароль прокси GeoNode")
        route = self.route_id("default")
        if self.hub_proxy or (route != "direct" and route in self.tunnels.free_ids()):
            raise UserError("Для аккаунта выберите доверенный основной маршрут вместо публичного прокси")
        import httpx
        auth = httpx.BasicAuth(username,password)
        payload = self._get(geonode.SESSIONS_URL, "default", route, account_auth=auth)
        return geonode.sessions(payload)

    def _get(self, url: str, action: str, override: str, *, metadata_ip: str = "",
             account_auth: Any = None) -> str:
        self.ensure_online()
        import httpx
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.username is not None:
            raise UserError("Разрешён только HTTPS")
        if account_auth is not None and url != geonode.SESSIONS_URL:
            raise UserError("Недопустимый адрес API аккаунта")
        headers = {"Accept-Encoding":"identity"}
        if url in (geonode.LIST_URL, geonode.SESSIONS_URL, geonode.IP_ECHO):
            headers["Accept"] = "application/json"
        with self.transport(action,override) as (epoch,client):
            try:
                with client.stream("GET", url, headers=headers, auth=account_auth) as res:
                    if url in (geonode.LIST_URL, geonode.SESSIONS_URL):
                        geonode.check_status(res.status_code)
                    if u.hostname == "api.2ip.ua" and res.status_code == 429:
                        raise UserError("Исчерпан лимит 2IP. Повторите проверку позже.")
                    res.raise_for_status()
                    data = bytearray()
                    deadline = time.monotonic() + 15
                    for block in res.iter_raw():
                        if time.monotonic() > deadline:
                            raise TimeoutError
                        self.ensure_online(epoch)
                        data.extend(block)
                        if len(data) > (4*1024*1024 if action=="download" else 65536):
                            raise UserError("Превышен размер ответа")
                    self.ensure_online(epoch)
                    result = data.decode().strip()
                    if metadata_ip and url=="https://ipinfo.io/json" and action=="leak_check":
                        self._remember(override,metadata_ip,result,res.headers,epoch)
                    return result
            except (UserError, CancelledError, TimeoutError, httpx.TimeoutException):
                raise
            except Exception:
                self.ensure_online(epoch)
                raise UserError("Ошибка HTTPS. Проверьте DNS, прокси и доступность сервиса") from None

    def proxy_exit(self, host: str, port: int, epoch: int, *, active_key: str = "") -> str | None:
        """Проверить только фиксированный HTTPS-сервис через кандидата без записи профиля."""
        self.ensure_online(epoch)
        if self.hub_proxy != active_key:
            raise UserError("Изменился общий прокси Hub")
        import httpx
        from python_socks import ProxyError
        proxy = geonode.proxy_uri(host, port)
        client = httpx.Client(transport=_socks5h_transport(proxy), timeout=3.0,
                              trust_env=False, follow_redirects=False)
        try:
            with self.track(client, epoch):
                self.ensure_online(epoch)
                with client.stream("GET", geonode.IP_ECHO,
                                   headers={"Accept-Encoding":"identity","Accept":"application/json"}) as res:
                    if res.status_code != 200:
                        return None
                    data = bytearray()
                    deadline = time.monotonic() + geonode.PROBE_SECONDS
                    for block in res.iter_raw():
                        self.ensure_online(epoch)
                        if len(data) + len(block) > 128 or time.monotonic() > deadline:
                            return None
                        data.extend(block)
                    self.ensure_online(epoch)
                    return geonode.exit_ip(data.decode("ascii"))
        except (UserError, CancelledError):
            raise
        except (httpx.HTTPError, ProxyError, OSError, ValueError):
            self.ensure_online(epoch)
            return None

    def test(self, key: str) -> TunnelTestResult:
        """Проверить выход через заданный профиль."""
        start = time.monotonic()
        ipaddress.ip_address(self.get(self.config.ipv4, "default", key))
        return TunnelTestResult(True, round((time.monotonic() - start) * 1000))
