"""Общие структуры без зависимостей от GUI."""
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass(frozen=True)
class Finding:
    """Наблюдение с уровнем риска и экраном для перехода."""
    severity: str
    message: str
    view: int = 1


@dataclass
class AuditSnapshot:
    """Снимок без полных таблиц соединений и секретов."""
    findings: list[Finding] = field(default_factory=list)
    summary: dict[str, str] = field(default_factory=dict)
    created: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass(frozen=True)
class AppEntry:
    """Проверяемая запись каталога."""
    id: str
    name: str
    category: str
    kind: str
    platforms: list[str]
    summary: str
    threat_model_tags: list[str]
    caveats: str
    official_url: str
    allowed_domains: list[str]
    executables: dict[str, list[str]]
    common_paths: dict[str, list[str]]
    process_names: list[str]
    supports_gpg_verify: bool
    recommended_for: str


@dataclass(frozen=True)
class AppStatus:
    """Результат локального обнаружения."""
    path: str = ""
    running: bool = False
    flatpak: str = ""
