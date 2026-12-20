"""Сводка с воспроизводимым расчётом индекса."""
import json
from dataclasses import asdict
from pathlib import Path
from .crypto_store import encrypt, decrypt
from .models import AuditSnapshot
from .paths import atomic
from .task_runner import checkpoint


def score(snapshot: AuditSnapshot) -> int:
    """Ограничение снизу нулём."""
    return max(0, 100 - sum({"Critical": 20, "Warning": 7}.get(f.severity, 0) for f in snapshot.findings))


def render(snapshot: AuditSnapshot, fmt: str = "md") -> str:
    """Выводит фактические наблюдения, включая неполные проверки."""
    if fmt == "json":
        return json.dumps(dict(asdict(snapshot), score=score(snapshot)), ensure_ascii=False, indent=2)
    rows = ["# PrivacyGuard Hub", snapshot.created, "", f"Индекс {score(snapshot)}/100",
            "Critical −20 · Warning −7 · Info 0. Индекс отражает только выполненные проверки.", "",
            "## Сводка", *[f"- {k} · {v}" for k, v in snapshot.summary.items()], "", "## Наблюдения"]
    return "\n".join(rows + [f"- **{f.severity}** · {f.message}" for f in snapshot.findings])


def export(path: Path, snapshot: AuditSnapshot, password: str | None = None) -> None:
    """Без перезаписи, .enc никогда не сохраняется открытым текстом."""
    data = render(snapshot, path.suffix[1:]).encode()
    if path.suffix == ".enc":
        if not password or len(password) < 12:
            raise ValueError("Слишком короткий пароль")
        data = encrypt(data, password, "report")
    elif path.suffix not in (".json", ".md") or password is not None:
        raise ValueError("Неверное расширение")
    checkpoint()
    atomic(path, data, False)


def read_encrypted(path: Path, password: str) -> str:
    """Расшифровка только для предпросмотра в памяти."""
    return decrypt(path.read_bytes(), password, "report").decode()
