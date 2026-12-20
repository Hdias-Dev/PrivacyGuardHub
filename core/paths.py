"""Пути, приватная запись и проверка исполняемых файлов."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
DATA, ASSETS = ROOT / "data", ROOT / "assets"
WINDOWS = os.name == "nt"
HOME = Path.home()
if WINDOWS:
    CONFIG = Path(os.getenv("LOCALAPPDATA", HOME / "AppData/Local")) / "PrivacyGuardHub"
    STATE = STORAGE = CONFIG
else:
    CONFIG, STATE, STORAGE = (
        Path(os.getenv(f"XDG_{key}_HOME") or HOME / path) / "privacyguard-hub"
        for key, path in (("CONFIG", ".config"), ("STATE", ".local/state"), ("DATA", ".local/share"))
    )
LOGS, REPORTS = STATE / "logs", STORAGE / "reports"
STORE = CONFIG / "tunnels.enc.json"
SETTINGS = CONFIG / "config.json"


def atomic(path: Path, data: bytes, replace: bool = True) -> None:
    """Записать в том же каталоге, не затирая чужой файл при replace=False."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if replace:
            os.replace(name, path)
        else:
            os.link(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def executable(path: str, confirmed: bool = False) -> str:
    """Разрешить реальный бинарник из доверенной папки или ручного выбора."""
    if not path or (WINDOWS and path.startswith(("\\\\", "//"))):
        raise ValueError("Выберите локальный исполняемый файл")
    p = Path(path)
    if not p.is_absolute():
        raise ValueError("Нужен абсолютный путь")
    p = p.resolve(strict=True)
    if not p.is_file() or not os.access(p, os.X_OK) or (WINDOWS and p.suffix.lower() != ".exe"):
        raise ValueError("Это не исполняемый файл")
    roots = ([Path(os.environ[k]) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA", "SystemRoot")
              if k in os.environ] if WINDOWS else
             [Path("/usr/bin"), Path("/usr/local/bin"), Path("/opt"), HOME / ".local/bin", Path("/snap/bin")])
    if not confirmed and not any(p.is_relative_to(r.resolve()) for r in roots):
        raise ValueError("Требуется подтверждение пути")
    return str(p)


def locate(name: str) -> str:
    """Найти утилиту без запуска из произвольной рабочей папки."""
    try:
        return executable(shutil.which(name) or "")
    except (ValueError, OSError):
        return ""
