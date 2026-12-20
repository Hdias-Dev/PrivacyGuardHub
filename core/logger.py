"""Журнал принимает только фиксированные коды событий."""
import logging
from logging.handlers import RotatingFileHandler
from .paths import LOGS

LOG = logging.getLogger("privacyguard")
LOG.propagate = False
LOG.addHandler(logging.NullHandler())
FILE = LOGS / "privacyguard.log"


class SafeFilter(logging.Filter):
    """Отбрасывает свободный текст, исключения и аргументы целиком."""
    def filter(self, record: logging.LogRecord) -> bool:
        """Удалить параметры и трассировку до форматирования."""
        if record.msg not in ("START", "STOP", "TASK_ERROR", "OFFLINE", "ONLINE", "VPN_EVENT", "TASK_OK"):
            record.msg = "REDACTED"
        record.args = ()
        record.exc_info = record.exc_text = record.stack_info = None
        return True


def setup() -> None:
    """Запустить ротацию локального лога."""
    LOGS.mkdir(mode=0o700, parents=True, exist_ok=True)
    handler = RotatingFileHandler(FILE, maxBytes=262144, backupCount=3, encoding="utf-8")
    handler.addFilter(SafeFilter())
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    LOG.setLevel(logging.INFO)
    LOG.addHandler(handler)
    LOG.info("START")


def clear() -> None:
    """Очистить текущий лог и резервные копии."""
    for h in LOG.handlers:
        if isinstance(h, RotatingFileHandler):
            with h.lock:
                h.flush()
                FILE.write_bytes(b"")
                for i in range(1, 4):
                    FILE.with_name(FILE.name + f".{i}").unlink(missing_ok=True)
