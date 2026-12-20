"""Настройки без секретов."""
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from .paths import SETTINGS, REPORTS, atomic

ACTIONS = ("default", "leak_check", "url_tls", "vpn_watchdog", "app_launch", "download")


@dataclass
class Config:
    """Только настройки интерфейса, пути и непрозрачные ID маршрутов."""
    offline_mode: bool = True
    show_splash_screen: bool = True
    rotate_tips_on_splash: bool = True
    splash_min_duration_ms: int = 7000
    animations: bool = True
    transparency: bool = True
    opacity: int = 96
    watermark: bool = True
    browser_utc: bool = True
    browser_path: str = ""
    isolate_cache: bool = True
    cache_metadata: bool = True
    startup_watch: bool = True
    startup_known: bool = True
    startup_notify: bool = True
    interval: int = 15
    ipv4: str = "https://api.ipify.org"
    ipv6: str = "https://api6.ipify.org"
    reports: str = str(REPORTS)
    xray: str = ""
    paths: dict[str, str] = field(default_factory=dict)
    action_routing: dict[str, str] = field(default_factory=lambda: {"default": "direct"})

    def validate(self) -> None:
        """Отбросить неправильные типы, маршруты и URL с учётными данными."""
        for key, value in vars(Config()).items():
            if type(getattr(self, key)) is not type(value):
                raise ValueError("Неверный тип настройки")
        if not (5000 <= self.splash_min_duration_ms <= 10000 and 85 <= self.opacity <= 100 and 5 <= self.interval <= 86400):
            raise ValueError("Заставка 5000–10000 мс, интервал 5–86400 с")
        for url in (self.ipv4, self.ipv6):
            u = urlsplit(url)
            if u.scheme != "https" or not u.hostname or u.username is not None or u.query or u.fragment or u.port == 0:
                raise ValueError("Требуется HTTPS без параметров и логина")
        if not Path(self.reports).is_absolute() or any(
            not isinstance(p, str) or not Path(p).is_absolute() for p in [*self.paths.values(), self.xray, self.browser_path] if p != ""
        ):
            raise ValueError("Проверьте пути")
        if any(not isinstance(p, str) or not p for p in self.paths.values()):
            raise ValueError("Пустой путь")
        for k, v in self.action_routing.items():
            if k not in ACTIONS or not isinstance(v, str) or not re.fullmatch("direct|[0-9a-f]{16}", v):
                raise ValueError("Недопустимый маршрут")

    def save(self, path: Path = SETTINGS) -> None:
        """Атомарная запись конфигурации."""
        self.validate()
        atomic(path, json.dumps(asdict(self), ensure_ascii=False, indent=2).encode())

    @classmethod
    def load(cls: type["Config"], path: Path = SETTINGS) -> "Config":
        """Ошибки передаются загрузчику для безопасного старта."""
        if not path.exists():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Проверьте формат настроек")
        data.pop("dark", None)  # Совместимость со старыми настройками.
        obj = cls(**data)
        if type(obj.splash_min_duration_ms) is int and 0 <= obj.splash_min_duration_ms <= 30000:
            if not 5000 <= obj.splash_min_duration_ms <= 10000:
                obj.splash_min_duration_ms = 7000
        obj.validate()
        return obj
