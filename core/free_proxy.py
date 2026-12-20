"""Подключение и контроль бесплатного выхода Hub. Все запросы проходят через NetworkGuard."""
from dataclasses import dataclass
from time import monotonic

from . import geonode
from .task_runner import UserError, bounded_read, current_token
from .tunnel_manager import TunnelManager
from .tunnel_models import TunnelProfile

INTERVAL_MS = 5000
MAX_DELAY = 2.0
SLOW = "высокой задержки"
DOWN = "ошибки проверки через прокси"
CHANGED = "несовпадения выходного IPv4"


@dataclass(frozen=True, repr=False)
class Health:
    """Результат одной проверки для интерфейса. Адреса не передаются в лог."""
    epoch: int
    ip: str
    ms: int
    reason: str = ""
    previous: str = ""


class FreeProxy:
    """Один сеанс. Список кандидатов хранится в памяти, сеть обслуживает один работник."""
    def __init__(self, tm: TunnelManager) -> None:
        self.tm = tm
        self.guard = tm.guard
        self.pending: list[TunnelProfile] = []
        self.baseline = ""
        self.cursor = 0
        self.reload_at = 0.0

    def _check(self, epoch: int, revision: int) -> None:
        self.guard.ensure_online(epoch)
        if self.tm.revision != revision:
            raise UserError("Хранилище изменилось. Проверка остановлена")

    def _fetch(self, url: str, route: str, epoch: int, revision: int, budget: float) -> str:
        return bounded_read(lambda: self.guard.get(url, "default", route), budget,
                            lambda: self._check(epoch, revision))

    @staticmethod
    def _matches(profile: TunnelProfile, ip: str, pins: dict[str, str]) -> bool:
        if profile.id in pins:
            return ip == pins[profile.id]
        return ip not in pins.values()

    def _probe(self, p: TunnelProfile, epoch: int, revision: int, active: str,
               budget: float = MAX_DELAY) -> tuple[str, int, str]:
        started = monotonic()
        try:
            ip = bounded_read(
                lambda: self.guard.proxy_exit(p.host, p.port, epoch, active_key=active),
                min(budget, MAX_DELAY), lambda: self._check(epoch, revision))
        except TimeoutError:
            self._check(epoch, revision)
            return "", int(MAX_DELAY * 1000), SLOW
        elapsed = monotonic() - started
        ms = round(elapsed * 1000)
        if elapsed >= MAX_DELAY:
            return "", ms, SLOW
        if not ip or ip == self.baseline:
            return "", ms, DOWN if not ip else CHANGED
        return ip, ms, ""

    def _list(self, route: str, epoch: int, revision: int, budget: float) -> None:
        raw = self._fetch(geonode.LIST_URL, route, epoch, revision, budget)
        self.pending = geonode.candidates(raw)
        self.reload_at = monotonic() + 300

    def _refresh_reserves(self, active: str, epoch: int, revision: int) -> None:
        if monotonic() < self.reload_at:
            return
        try:
            self._list(active, epoch, revision, MAX_DELAY)
        except (UserError, TimeoutError, OSError):
            self._check(epoch, revision)
            self.reload_at = monotonic() + 60

    def prepare(self, epoch: int) -> None:
        """Получить резерв через вручную подключённый прокси до первого такта."""
        self.guard.ensure_online(epoch)
        active = self.guard.hub_proxy
        revision, saved, _, _ = self.tm.free_snapshot()
        if active in saved and not self.guard.hub_unavailable:
            self._refresh_reserves(active, epoch, revision)

    def connect(self, epoch: int) -> Health:
        """Остановить поиск на первом подтверждённом адресе и сразу включить его."""
        self.guard.ensure_online(epoch)
        if self.guard.hub_proxy:
            raise UserError("Общий прокси уже подключён")
        revision, saved, pins, hosts = self.tm.free_snapshot()
        route = self.guard.route_id("default")
        deadline = monotonic() + geonode.SEARCH_SECONDS
        token = current_token.get()
        if token:
            token.status("Проверяем доступ к ipify…")
        try:
            data = self._fetch(geonode.IP_ECHO, route, epoch, revision, geonode.VERIFY_SECONDS)
            baseline = geonode.exit_ip(data)
        except UserError:
            raise
        except (TimeoutError, ValueError):
            raise UserError("Не удалось проверить исходный IPv4 через ipify") from None
        self.baseline = baseline if route == "direct" else ""
        if token:
            token.status("Запрашиваем список GeoNode…")
        try:
            self._list(route, epoch, revision, MAX_DELAY if saved else geonode.VERIFY_SECONDS)
        except (UserError, TimeoutError, OSError):
            self._check(epoch, revision)
            if not saved:
                raise
        choices = list(saved.values()) + [p for p in self.pending if p.host not in hosts]
        for index, p in enumerate(choices):
            self._check(epoch, revision)
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            if token:
                token.status(f"GeoNode · проверяем выход {index + 1} из {len(choices)}")
            if p.host == self.baseline:
                continue
            ip, ms, _ = self._probe(p, epoch, revision, "", remaining)
            if not ip or not self._matches(p, ip, pins):
                continue
            if route != self.guard.route_id("default"):
                raise UserError("Маршрут изменился. Повторите поиск")
            self.tm.activate_free(p, ip, epoch, revision)
            # Сначала пробовать ещё не проверенные адреса.
            self.pending = [q for q in choices[index + 1:] + choices[:index] if q.id not in saved]
            return Health(epoch + 1, ip, ms)
        raise UserError("Рабочий IP GeoNode за время поиска не найден. Маршрут сохранён")

    def check(self, epoch: int) -> Health:
        """Проверить активный выход и при сбое попробовать следующий независимый выход."""
        self.guard.ensure_online(epoch)
        active = self.guard.hub_proxy
        revision, saved, pins, hosts = self.tm.free_snapshot()
        if active not in saved:
            raise UserError("Нет активного прокси GeoNode")
        old = pins[active]
        ip, ms, reason = self._probe(saved[active], epoch, revision, active)
        if ip and ip != old:
            reason = CHANGED
        with self.tm.mutex, self.guard.lock:
            self._check(epoch, revision)
            self.guard.hub_unavailable = bool(reason)
        if not reason:
            self.cursor = 0
            self._refresh_reserves(active, epoch, revision)
            return Health(epoch, ip, ms)

        # При недоступности текущего выхода не обращаться к GeoNode напрямую.
        # Одна попытка на такт оставляет время на повторную проверку основного выхода.
        choices = [p for p in saved.values() if p.id != active]
        choices.extend(p for p in self.pending if p.host not in hosts and p.host != self.baseline)
        if choices:
            candidate = choices[self.cursor % len(choices)]
            self.cursor += 1
            new, latency, _ = self._probe(candidate, epoch, revision, active)
            if new and new != old and self._matches(candidate, new, pins):
                self.tm.activate_free(candidate, new, epoch, revision)
                self.cursor = 0
                self.pending = [p for p in self.pending if p.host != candidate.host]
                return Health(epoch + 1, new, latency, reason, old)
        return Health(epoch, "", ms, reason, old)
