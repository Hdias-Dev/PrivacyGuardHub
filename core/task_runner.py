"""Диспетчер фоновых работ. Результаты читает только UI."""
import threading
from contextlib import ExitStack
from contextvars import ContextVar
import secrets
from concurrent.futures import ThreadPoolExecutor, CancelledError, Future
from dataclasses import dataclass
from queue import Queue
from typing import Callable, Any, TypeVar
from time import monotonic
from .logger import LOG


class UserError(ValueError):
    """Сообщение без чувствительных данных, пригодное для показа."""


@dataclass(frozen=True)
class ProgressEvent:
    """Доля завершения задачи."""
    task_id: str
    value: float


@dataclass(frozen=True)
class StatusEvent:
    """Текст текущего этапа."""
    task_id: str
    message: str


@dataclass(frozen=True)
class ResultEvent:
    """Завершённое вычисление."""
    task_id: str
    value: Any


@dataclass(frozen=True)
class ErrorEvent:
    """Безопасное описание ошибки."""
    task_id: str
    message: str


Event = ProgressEvent | StatusEvent | ResultEvent | ErrorEvent


class Token:
    """Кооперативная отмена и публикация событий."""
    def __init__(self, events: Queue[Event]) -> None:
        self.id = secrets.token_hex(8)
        self.stop = threading.Event()
        self.events = events
        # Очистка в том же рабочем потоке после отправки результата в GUI.
        self.after_result = ExitStack()
        self.last = -1

    def check(self) -> None:
        """Прервать выполнение в ближайшей безопасной точке."""
        if self.stop.is_set():
            raise CancelledError

    def progress(self, value: float) -> None:
        """Ограничить число промежуточных обновлений."""
        self.check()
        if int(value * 1000) != self.last:
            self.last = int(value * 1000)
            self.events.put(ProgressEvent(self.id, value))

    def status(self, text: str) -> None:
        """Опубликовать описание этапа."""
        self.events.put(StatusEvent(self.id, text))


current_token: ContextVar[Token | None] = ContextVar("current_token", default=None)


def checkpoint() -> None:
    """Отменить операцию на ближайшей границе цикла."""
    token = current_token.get()
    if token:
        token.check()


_T = TypeVar("_T")
_read_slots = threading.BoundedSemaphore(4)


def bounded_read(read: Callable[[], _T], seconds: float, check: Callable[[], None]) -> _T:
    """Ограничить ожидание сетевого чтения, включая DNS и закрытие клиента.

    Только вызывающая задача вправе менять маршрут или хранилище. Отозванное
    чтение не публикует событий в GUI и не занимает поток основного пула.
    """
    check()
    deadline = monotonic() + seconds
    if seconds <= 0:
        raise TimeoutError
    if not _read_slots.acquire(blocking=False):
        raise UserError("Предыдущие запросы ещё закрываются. Повторите проверку позже.")
    token = Token(Queue())
    result: Future[_T] = Future()
    ready = threading.Event()

    def worker() -> None:
        reset = current_token.set(token)
        try:
            token.check()
            result.set_result(read())
        except Exception as exc:
            result.set_exception(exc)
        finally:
            current_token.reset(reset)
            _read_slots.release()
            ready.set()

    try:
        threading.Thread(target=worker, name="HubNetworkRead", daemon=True).start()
    except RuntimeError:
        _read_slots.release()
        raise
    try:
        while True:
            check()
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError
            if ready.wait(min(remaining, .075)):
                check()
                if monotonic() >= deadline:
                    raise TimeoutError
                return result.result()
    finally:
        token.stop.set()


def describe(exc: Exception) -> str:
    """Исключить утечки через текст исключений библиотек."""
    if isinstance(exc, UserError):
        return str(exc)
    for cls, msg in ((CancelledError, "Отменено"), (PermissionError, "Недостаточно прав"),
                     (FileExistsError, "Файл уже существует"), (FileNotFoundError, "Файл не найден"),
                     (TimeoutError, "Превышено время ожидания"), (ImportError, "Отсутствует компонент"),
                     (ValueError, "Проверьте данные, пароль или формат файла"),
                     (OSError, "Ошибка доступа к файлу или соединению")):
        if isinstance(exc, cls):
            return msg
    return "Операция не выполнена. Проверьте параметры и доступность компонентов"


class TaskRunner:
    """Пул задач с изолированной очередью и отменой по ID."""
    def __init__(self) -> None:
        self.pool = ThreadPoolExecutor(max_workers=6)
        self.events: Queue[Event] = Queue()
        self.active: dict[str, Token] = {}
        self.futures: dict[str, Future[None]] = {}

    def submit(self, fn: Callable[[Token], Any]) -> str:
        """Вызывать из потока интерфейса."""
        t = Token(self.events)
        self.active[t.id] = t

        def run() -> None:
            reset = current_token.set(t)
            try:
                t.check()
                result = fn(t)
                LOG.info("TASK_OK")
                self.events.put(ResultEvent(t.id, result))
            except Exception as exc:
                LOG.error("TASK_ERROR")
                self.events.put(ErrorEvent(t.id, describe(exc)))
            finally:
                current_token.reset(reset)
                t.after_result.close()
        self.futures[t.id] = self.pool.submit(run)
        return t.id

    def cancel(self, key: str) -> None:
        """Запросить остановку."""
        if key in self.active:
            self.active[key].stop.set()

    def close(self) -> None:
        """Запретить новые задания без блокировки Tk."""
        for token in self.active.values():
            token.stop.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
