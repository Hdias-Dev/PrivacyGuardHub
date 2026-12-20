"""Зашифрованные профили и управляемые процессы Xray."""
import json
from ipaddress import IPv4Address
import re
import subprocess as sp
import threading
import time
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterator
from . import crypto_store, geonode
from .network_guard import NetworkGuard, free_port
from .paths import STORE, atomic, executable, locate
from .task_runner import UserError, bounded_read, checkpoint, current_token
from .tunnel_models import TunnelProfile, TunnelRuntimeState as State
from .vless_parser import parse_profile, build_xray_config

FLAGS = getattr(sp, "CREATE_NO_WINDOW", 0)


@dataclass
class Process:
    """Один привязанный к профилю процесс."""
    proc: sp.Popen
    port: int
    manual: bool
    last: float
    users: int = 0


class TunnelManager:
    """Операции с профилями и пулом сериализованы отдельным замком."""
    def __init__(self, guard: NetworkGuard, path: Path = STORE) -> None:
        self.guard = guard
        guard.tunnels = self
        self.path = path
        self._password = ""
        self._profiles: dict[str, TunnelProfile] = {}
        self.pool: dict[str, Process] = {}
        self.states: dict[str, State] = {}
        self.mutex = threading.RLock()
        self.closed = False
        self.revision = 0
        self._pins: dict[str, str] = {}

    def unlock(self, password: str) -> None:
        """Открыть имеющийся конверт либо создать новый без перезаписи."""
        with self.mutex:
            if self.closed or self._password:
                raise UserError("Сначала заблокируйте хранилище")
            if self.path.exists():
                raw = crypto_store.decrypt(self.path.read_bytes(), password, "tunnels")
                data = json.loads(raw)
                if not isinstance(data, dict) or len(data) > 10 or any(not re.fullmatch("[0-9a-f]{16}", k) for k in data):
                    raise UserError("Повреждён каталог профилей")
                profiles = {}
                pins = {}
                for k, v in data.items():
                    free = isinstance(v, dict) and v.get("source") == "geonode"
                    if isinstance(v, dict):
                        pins[k] = str(IPv4Address(v["ip"]))
                        v = v["uri"]
                    profile = parse_profile(v,k)
                    if free:
                        geonode.public_ipv4(pins[k])
                        if v != geonode.proxy_uri(profile.host, profile.port):
                            raise UserError("Повреждён профиль GeoNode")
                        profile = replace(profile, geonode=True)
                    profiles[k] = profile
                if sum(p.geonode for p in profiles.values()) > geonode.LIMIT:
                    raise UserError("Превышен лимит адресов GeoNode")
            else:
                if len(password) < 12:
                    raise UserError("Новый мастер-пароль должен содержать минимум 12 символов")
                blob = crypto_store.encrypt(b"{}", password, "tunnels")
                checkpoint()
                atomic(self.path, blob, False)
                profiles, pins = {}, {}
            self._pins = pins
            self._profiles, self._password = profiles, password

    def lock(self, closing: bool = False) -> None:
        """Удалить ссылки на секреты и остановить процессы."""
        with self.mutex:
            self.closed |= closing
            self._password = ""
            self._profiles.clear()
            self._pins.clear()
            self.guard.clear_cache()
            self.revision += 1
            self.stop_all()
            self.states.clear()

    def snapshot(self) -> tuple[bool, dict[str, str]]:
        """Для интерфейса доступны только ID и типы."""
        with self.mutex:
            return bool(self._password), {k: p.scheme for k, p in self._profiles.items()}

    def change(self, uri: str | None, key: str = "") -> tuple[str, ...]:
        """Заменить, добавить или удалить профиль только после успешной записи."""
        with self.mutex:
            if not self._password or (key and key not in self._profiles):
                raise UserError("Откройте хранилище и выберите профиль")
            if key and key == self.guard.hub_proxy:
                raise UserError("Сначала отключите общий прокси Hub")
            updated = self._profiles.copy()
            warnings: tuple[str, ...] = ()
            if uri is None:
                del updated[key]
            else:
                if key and updated[key].geonode:
                    raise UserError("Удалите профиль GeoNode и добавьте личный отдельно")
                p = parse_profile(uri, key)
                warnings = p.warnings
                updated[p.id] = p
            if len(updated) > 10:
                raise UserError("Допустимо не более 10 профилей")
            pins = {k:v for k,v in self._pins.items() if k!=key}
            self._commit(updated,pins)
            self.stop(key)
            return warnings

    def _commit(self, profiles: dict[str,TunnelProfile], pins: dict[str,str],
                epoch: int | None = None) -> None:
        blob = self._encode(profiles, pins)
        checkpoint()
        if epoch is not None:
            self.guard.ensure_online(epoch)
        self._publish(profiles, pins, blob)

    def _encode(self, profiles: dict[str, TunnelProfile], pins: dict[str, str]) -> bytes:
        records: dict[str, str | dict[str, str]] = {}
        for key, p in profiles.items():
            if p.geonode:
                records[key] = {"source": "geonode", "uri": p.uri, "ip": pins[key]}
            elif key in pins:
                records[key] = {"uri": p.uri, "ip": pins[key]}
            else:
                records[key] = p.uri
        data = json.dumps(records).encode()
        return crypto_store.encrypt(data,self._password,"tunnels")

    def _publish(self, profiles: dict[str, TunnelProfile], pins: dict[str, str], blob: bytes) -> None:
        atomic(self.path,blob)
        self._profiles, self._pins = profiles, pins
        self.guard.clear_cache()
        self.revision += 1

    def free_snapshot(self) -> tuple[int, dict[str, TunnelProfile], dict[str, str], set[str]]:
        """Снимок бесплатных профилей для фоновой проверки без удержания замка в сети."""
        with self.mutex:
            if not self._password:
                raise UserError("Сначала откройте хранилище туннелей")
            free = {k: p for k, p in self._profiles.items() if p.geonode}
            if not free and len(self._profiles) >= 10:
                raise UserError("Освободите место в хранилище")
            return (self.revision, free, {k: self._pins[k] for k in free},
                    {p.host for p in self._profiles.values()})

    def activate_free(self, profile: TunnelProfile, ip: str, epoch: int, revision: int) -> None:
        """Применить проверенный выход GeoNode без промежуточного перехода на Direct."""
        with self.mutex:
            self.guard.ensure_online(epoch)
            if revision != self.revision or not self._password:
                raise UserError("Хранилище изменилось. Повторите подключение")
            key = profile.id
            if not profile.geonode or profile.uri != geonode.proxy_uri(profile.host, profile.port):
                raise UserError("Профиль не принадлежит GeoNode")
            geonode.public_ipv4(ip)
            if key in self._profiles:
                if self._profiles[key] != profile or self._pins.get(key) != ip:
                    raise UserError("Профиль GeoNode изменился")
                self.guard.set_hub_verified(key, epoch, revision)
                return
            profiles, pins = self._profiles.copy(), self._pins.copy()
            free = [k for k, p in profiles.items() if p.geonode]
            if any(pins[k] == ip for k in free):
                raise UserError("Этот IP выхода уже сохранён")
            if len(free) >= geonode.LIMIT or len(profiles) >= 10:
                if not free:
                    raise UserError("Освободите место в хранилище")
                # При первом подключении все сохранённые уже проверены без успеха.
                old = self.guard.hub_proxy or free[0]
                if old not in free:
                    raise UserError("Активный профиль недоступен")
                del profiles[old], pins[old]
            profiles[key], pins[key] = profile, ip
            blob = self._encode(profiles, pins)
            with self.guard.hub_change(key, epoch):
                self._publish(profiles, pins, blob)

    def pin(self, key: str, address: str) -> None:
        """Сохранить эталонный IPv4 вместе с выбранным зашифрованным профилем."""
        with self.mutex:
            if self._profile(key).geonode:
                raise UserError("Для GeoNode выход уже сохранён. Запустите перепроверку в настройках")
            ip = IPv4Address(address)
            if not ip.is_global or ip.is_multicast:
                raise UserError("Введите публичный IPv4 выхода туннеля")
            self._commit(self._profiles, {**self._pins, key:str(ip)})

    def binding(self, key: str) -> tuple[int,str]:
        """Вернуть версию хранилища и ожидаемый выход только для проверки."""
        with self.mutex:
            self._profile(key)
            return self.revision, self._pins.get(key,"")

    def free_ids(self) -> set[str]:
        """Идентификаторы публичных прокси для маркировки в меню."""
        with self.mutex:
            return {key for key, p in self._profiles.items() if p.geonode}

    def refresh_free(self, replenish: bool = True) -> geonode.FreeResult:
        """Проверить сохранённые выходы и при необходимости заполнить свободные места."""
        guard = self.guard
        epoch = guard.epoch
        guard.ensure_online(epoch)
        if guard.hub_proxy:
            raise UserError("Для проверки других IP отключите общий прокси Hub")
        route = guard.route_id("default")
        with self.mutex:
            if not self._password:
                raise UserError("Сначала откройте хранилище туннелей")
            revision = self.revision
            profiles, pins = self._profiles.copy(), self._pins.copy()
        deadline = time.monotonic() + geonode.SEARCH_SECONDS
        saved = [p for p in profiles.values() if p.geonode]
        capacity = min(geonode.LIMIT, 10 - len(profiles) + len(saved))
        if not capacity:
            raise UserError("Освободите место в хранилище. Личные профили сохраняются")
        if not saved and not replenish:
            raise UserError("Нет сохранённых IP GeoNode")
        token = current_token.get()

        def check_state() -> None:
            guard.ensure_online(epoch)
            if self.revision != revision or guard.route_id("default") != route:
                raise UserError("Хранилище или маршрут изменились. Повторите проверку")

        def fetch(url: str) -> str:
            budget = min(geonode.VERIFY_SECONDS, deadline - time.monotonic())
            try:
                return bounded_read(lambda: guard.get(url, "default", route), budget, check_state)
            except TimeoutError:
                raise UserError("Время проверки GeoNode истекло. Хранилище не изменено.") from None

        def control() -> str:
            value = fetch(geonode.IP_ECHO)
            try:
                return geonode.exit_ip(value)
            except ValueError:
                raise UserError("Сервис проверки IP недоступен. Профили сохранены") from None

        if token:
            token.status("Проверяем доступ к ipify…")
        baseline = control()
        exits: set[str] = {baseline} if route == "direct" else set()
        hosts = {p.host for p in profiles.values()}
        checked = removed = added = 0

        def probe(p: TunnelProfile) -> str | None:
            nonlocal checked
            check_state()
            checked += 1
            if token:
                token.status(f"GeoNode · проверка {checked} · осталось {max(1, int(deadline - time.monotonic()))} с")
            budget = min(geonode.PROBE_SECONDS, deadline - time.monotonic())
            try:
                address = bounded_read(lambda: guard.proxy_exit(p.host, p.port, epoch), budget, check_state)
            except TimeoutError:
                if p.id in pins and time.monotonic() >= deadline:
                    raise UserError("Проверка прервана по времени. Сохранённые IP не изменены.") from None
                return None
            check_state()
            return address if address not in exits else None

        for p in saved:
            address = probe(p)
            if address != pins[p.id]:
                address = probe(p)
            if address != pins[p.id]:
                del profiles[p.id], pins[p.id]
                removed += 1
            else:
                exits.add(pins[p.id])
        total = len(saved) - removed
        if replenish and total < capacity:
            check_state()
            if token:
                token.status("Загрузка списка GeoNode…")
            items = geonode.candidates(fetch(geonode.LIST_URL))
            for index, p in enumerate(items):
                if time.monotonic() >= deadline:
                    break
                if token:
                    token.progress(index / len(items))
                if p.host in hosts or p.host == baseline or p.id in profiles:
                    continue
                address = probe(p)
                if address is None:
                    continue
                profiles[p.id], pins[p.id] = p, address
                exits.add(address)
                added += 1
                if total + added == capacity:
                    break
        if removed:
            # Не стирать профили при общем сбое сети или недоступности ipify.
            control()
        if not (total + added) and time.monotonic() >= deadline:
            raise UserError("Время поиска истекло. Рабочие IP не найдены, хранилище не изменено.")
        with self.mutex:
            check_state()
            if added or removed:
                self._commit(profiles, pins, epoch)
        return geonode.FreeResult(total + added, added, removed, checked)

    def available(self, key: str) -> bool:
        """Проверить наличие профиля и состояние управляемого процесса."""
        with self.mutex:
            p = self._profiles.get(key)
            return bool(p and (p.scheme!="vless" or (key in self.pool and self.pool[key].proc.poll() is None)))

    def binary(self) -> str:
        """Путь задан пользователем или найден в стандартном месте."""
        path = self.guard.config.xray
        result = executable(path, True) if path else locate("xray")
        if not result:
            raise UserError("Укажите путь к официальной сборке Xray")
        return result

    def version(self) -> str:
        """Ограниченный вывод версии."""
        res = sp.run([self.binary(), "version"], capture_output=True, timeout=5, shell=False, creationflags=FLAGS)
        if res.returncode:
            raise UserError("Не удалось проверить версию Xray")
        return res.stdout.decode(errors="replace").splitlines()[0][:100]

    def _profile(self, key: str) -> TunnelProfile:
        if key not in self._profiles:
            raise UserError("Маршрут недоступен. Проверьте хранилище и выбор профиля")
        return self._profiles[key]

    def check(self, key: str, port: int = 0) -> bytes:
        """Xray -test читает только stdin. Диагностика с ключами отбрасывается."""
        with self.mutex:
            data = json.dumps(build_xray_config(self._profile(key), port or free_port())).encode()
            res = sp.run([self.binary(), "run", "-test", "-config", "stdin:"], input=data, timeout=7,
                         stdout=sp.DEVNULL, stderr=sp.DEVNULL, shell=False, creationflags=FLAGS)
            if res.returncode:
                raise UserError("Xray отклонил параметры профиля")
            return data

    def start(self, key: str, manual: bool = True, epoch: int | None = None) -> None:
        """Запустить после тестирования, подтвердить локальный SOCKS handshake."""
        with self.mutex:
            epoch = self.guard.epoch if epoch is None else epoch
            self.guard.ensure_online(epoch)
            if self.guard.hub_proxy:
                raise UserError("Для запуска Xray отключите общий прокси Hub")
            if self._profile(key).scheme != "vless":
                raise UserError("Для обычного прокси используйте кнопку теста")
            self.reap()
            if key in self.pool:
                self.pool[key].manual |= manual
                return
            if len(self.pool) >= 3:
                raise UserError("Уже работают три процесса Xray")
            self.states[key] = State.TESTING
            try:
                port = free_port()
                data = self.check(key, port)
                self.states[key] = State.STARTING
                exe = self.binary()
                with self.guard.lock:
                    self.guard.ensure_online(epoch)
                    proc = sp.Popen([exe, "run", "-config", "stdin:"], stdin=sp.PIPE, stdout=sp.DEVNULL,
                                    stderr=sp.DEVNULL, shell=False, creationflags=FLAGS)
                    self.pool[key] = Process(proc, port, manual, time.monotonic())
                assert proc.stdin is not None
                with proc.stdin:
                    proc.stdin.write(data)
                until = time.monotonic() + 5
                while time.monotonic() < until and proc.poll() is None:
                    if self.guard.ready(port, epoch) and proc.poll() is None:
                        self.states[key] = State.RUNNING
                        return
                    time.sleep(.06)
                raise UserError("Локальный SOCKS Xray не готов")
            except Exception:
                self.stop(key)
                self.states[key] = State.FAILED
                raise

    @contextmanager
    def acquire(self, key: str, epoch: int) -> Iterator[str]:
        """Дать вызывающей стороне маршрут ровно на время запроса."""
        job = None
        with self.mutex:
            self.guard.ensure_online(epoch)
            p = self._profile(key)
            proxy = p.uri.split("#", 1)[0]
            if p.scheme == "vless":
                self.start(key, False, epoch)
                job = self.pool[key]
                job.users += 1
                proxy = f"socks5h://127.0.0.1:{job.port}"
        try:
            yield proxy
        finally:
            if job:
                with self.mutex:
                    job.users -= 1
                    job.last = time.monotonic()

    def stop(self, key: str) -> None:
        """Мягкая остановка с принудительным завершением по таймауту."""
        with self.mutex:
            job = self.pool.get(key)
            if job:
                self.states[key] = State.STOPPING
                if job.proc.poll() is None:
                    with suppress(ProcessLookupError):
                        job.proc.terminate()
                    try:
                        job.proc.wait(timeout=2)
                    except sp.TimeoutExpired:
                        job.proc.kill()
                        job.proc.wait(timeout=2)
                del self.pool[key]
                self.states[key] = State.STOPPED

    def stop_all(self) -> None:
        """Пройти весь пул даже при ошибке одного процесса."""
        with self.mutex:
            for key in list(self.pool):
                with suppress(OSError, sp.TimeoutExpired):
                    self.stop(key)
            if self.pool:
                raise UserError("Не удалось завершить все процессы Xray")

    def reap(self) -> None:
        """Удалить завершившиеся и простаивающие автоматически поднятые процессы."""
        with self.mutex:
            for key, job in list(self.pool.items()):
                if job.proc.poll() is not None:
                    del self.pool[key]
                    self.states[key] = State.FAILED
                elif not job.manual and not job.users and time.monotonic() - job.last >= 120:
                    self.stop(key)
