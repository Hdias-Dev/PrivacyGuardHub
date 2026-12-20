"""Одна итерация на событие таймера GUI."""
import ipaddress
from .network_guard import NetworkGuard
from .models import Finding
from .leak_check import interfaces


class Watchdog:
    """Пассивное наблюдение за одним адаптером без изменений ОС."""
    def __init__(self, guard: NetworkGuard, name: str) -> None:
        self.guard, self.name = guard, name
        self.state = "INITIALIZING"
        self.last = ""
        self.route = ""

    def stop(self) -> None:
        """Остановить последующие наблюдения."""
        self.state = "STOPPED"

    def tick(self) -> list[Finding]:
        """Проверить переход, не дублировать постоянное событие."""
        prev = self.state
        if prev == "STOPPED":
            return []
        findings = []
        if not any(a.name == self.name and a.up for a in interfaces()):
            state = "VPN_DOWN"
            if prev != state:
                findings.append(Finding("Critical", "Выбранный интерфейс VPN отключён"))
        elif self.guard.offline:
            self.last, state = "", "LOCAL_ONLY"
        else:
            route = self.guard.route_id("vpn_watchdog")
            try:
                ip = str(ipaddress.ip_address(self.guard.get(self.guard.config.ipv4, "vpn_watchdog", route)))
                state = "MONITORING"
                if route == self.route and self.last and self.last != ip:
                    state = "IP_CHANGED"
                    findings.append(Finding("Warning", "Внешний IP выбранного маршрута изменился"))
                self.last, self.route = ip, route
            except (OSError, ValueError):
                state = "LOCAL_ONLY" if self.guard.offline else "DEGRADED"
        if self.state == "STOPPED":
            return []
        if prev in ("VPN_DOWN", "DEGRADED") and state in ("LOCAL_ONLY", "MONITORING"):
            findings.append(Finding("Info", "Наблюдение за VPN восстановлено"))
        self.state = state
        return findings
