"""Непрозрачные идентификаторы для маршрутизации."""
from dataclasses import dataclass, field
from enum import StrEnum


class RoutingAction(StrEnum):
    """Действия с отдельным выбором маршрута."""
    DEFAULT = "default"
    DOWNLOAD = "download"
    LEAK = "leak_check"
    TLS = "url_tls"
    WATCH = "vpn_watchdog"
    APP = "app_launch"


class TunnelRuntimeState(StrEnum):
    """Состояние локального обработчика."""
    STOPPED = "Остановлен"
    TESTING = "Проверка"
    STARTING = "Запуск"
    RUNNING = "Активен"
    FAILED = "Ошибка"
    STOPPING = "Остановка"


@dataclass(frozen=True, repr=False)
class TunnelProfile:
    """Секретные поля не участвуют в repr."""
    id: str
    uri: str
    scheme: str
    host: str
    port: int
    params: dict[str, str] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    geonode: bool = False


@dataclass(frozen=True)
class TunnelTestResult:
    """Результат без адреса выхода."""
    ok: bool
    elapsed_ms: int
