"""Состояние нижней панели. Все обновления выполняются в главном потоке Tk."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App

IDLE = "Загрузок нет"
FILE_READY = "Загрузка завершена"
INFO_READY = "Информация загружена"
Completion = str | Callable[[Any], str]


@dataclass
class Activity:
    """Последний статус видимой задачи, включая её маршрут и прогресс."""
    title: str
    action: str
    route: str
    completion: Completion
    progress: float | None = None


class ActivityBar:
    """Сохранять ход параллельных задач и кратко показывать результат."""
    def __init__(self, app: App) -> None:
        self.app = app
        self.jobs: dict[str, Activity] = {}
        self.current = ""
        self.notice = ""
        self.timer: str | None = None
        self.running = False

    def start(self, key: str, task: Activity) -> None:
        """Новая загрузка заменяет сообщение о предыдущей."""
        if task.completion:
            self._clear_notice()
        self.jobs[key] = task
        self._select()

    def _select(self) -> None:
        # Приоритет у последней загрузки. «Отмена» относится к видимой задаче.
        self.current = next((k for k in reversed(self.jobs) if self.jobs[k].action == "download"),
                            next(reversed(self.jobs), ""))
        task = self.jobs.get(self.current)
        self.app.cancel_button.configure(state="normal" if task else "disabled")
        if task:
            self.app.route_label(task.action,task.route)
        else:
            self.app.route_label()
        self.draw()

    def finish(self, key: str, success: bool, value: Any = None) -> None:
        """Показать подтверждение только при успешном завершении."""
        task = self.jobs.pop(key,None)
        if task is None:
            return
        if success and task.completion:
            self._clear_notice()
            self.notice = task.completion(value) if callable(task.completion) else task.completion
            self.timer = self.app.after(2000,self._expire)
        self._select()

    def _clear_notice(self) -> None:
        if self.timer is not None:
            self.app.after_cancel(self.timer)
        self.timer = None
        self.notice = ""

    def _expire(self) -> None:
        self.timer = None
        self.notice = ""
        if not self.app.closing:
            self.draw()

    def draw(self) -> None:
        """Показать известную долю или движение полосы при неизвестном объёме."""
        task = self.jobs.get(self.current)
        if task:
            text = task.title
            if self.notice:
                text += "\n" + self.notice
            progress = task.progress
        else:
            text = self.notice or IDLE
            progress = 1.0 if self.notice else 0.0
        self.app.status.configure(text=text)
        animate = progress is None and self.app.cfg.animations
        if self.running != animate:
            self.running = animate
            if animate:
                self.app.progress.configure(mode="indeterminate")
                self.app.progress.start()
            else:
                self.app.progress.stop()
                self.app.progress.configure(mode="determinate")
        if not animate:
            self.app.progress.set(progress or 0.0)
