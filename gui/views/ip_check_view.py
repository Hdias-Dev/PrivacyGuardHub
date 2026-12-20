"""Разовая проверка адреса через публичный API 2IP.ua."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

import customtkinter as c

from core.ip_check import IPInfo, check_ip
from core.task_runner import UserError
from gui.motion import SmoothFrame
from gui.task_status import INFO_READY
from gui.theme import ACCENT, EDGE, PANEL, SOFT
from gui.widgets import RouteMenu, button, entry, label, row

if TYPE_CHECKING:
    from gui.app import App


class IPCheckView(SmoothFrame):
    """Карточка одного результата без истории и фоновых запросов."""
    def __init__(self, parent: Any, app: App) -> None:
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.result: IPInfo | None = None
        self.checking = False
        label(self, "Оставьте поле пустым, чтобы узнать внешний IP выбранного подключения.", 14, SOFT)
        controls = row(self)
        self.address = entry(controls, "Публичный IPv4 или IPv6")
        self.address.bind("<Return>", lambda event: self.start())
        self.submit = button(controls, "Проверить IP", self.start, True, width=144)
        self.route = RouteMenu(row(self), app)
        card = c.CTkFrame(self, fg_color=PANEL, corner_radius=16)
        card.pack(fill="x", pady=12)
        box = c.CTkFrame(card, fg_color="transparent")
        box.pack(fill="x", padx=22, pady=14)
        label(box, "2IP.UA    /    ДАННЫЕ СЕТИ", 12, ACCENT)
        self.title = label(box, "Проверка ещё не запускалась", 22)
        c.CTkFrame(box, height=1, fg_color=EDGE).pack(fill="x", pady=8)
        grid = c.CTkFrame(box, fg_color="transparent")
        grid.pack(fill="x")
        grid.grid_columnconfigure((0, 1), weight=1, uniform="pair")
        self.cells = []
        for index, (name, _) in enumerate(IPInfo("").fields()):
            cell = c.CTkFrame(grid, fg_color="transparent")
            cell.grid(row=index // 2, column=index % 2, sticky="new", pady=2)
            label(cell, name, 13, SOFT, height=18)
            self.cells.append(label(cell, "—", 16, wraplength=380))
        actions = row(box)
        self.copy_button = button(actions, "Скопировать результат", self.copy, state="disabled")
        self.note = label(actions, "", 13, SOFT, wraplength=550)
        label(self, "2IP.ua увидит адрес выхода и проверяемый IP. Геолокация показывает примерное "
              "расположение сети. История проверок в Hub не сохраняется.", 13, SOFT, wraplength=810)
        label(self, "Лимит 2IP.ua — 10 запросов в сутки на каждый метод с одного IP.", 13, SOFT)

    def start(self) -> None:
        """Зафиксировать введённый адрес и маршрут до отправки задания."""
        if self.checking:
            return
        guard = self.app.guard
        epoch = guard.epoch
        try:
            guard.ensure_online(epoch)
        except UserError as exc:
            self.app.toast.notify(str(exc), True)
            return
        value = self.address.get().strip()
        route = guard.route_id("leak_check", self.route.get())
        self.checking = True
        self.submit.configure(state="disabled")
        self.address.configure(state="disabled")
        self.copy_button.configure(state="disabled")
        self.result = None
        self.title.configure(text="Получаем данные 2IP…")
        self.note.configure(text="")
        for cell in self.cells:
            cell.configure(text="—")
        self.app.run("Проверка IP · 2IP", lambda t: check_ip(guard, value, route, t, epoch),
                     self.finish, action="leak_check", route=route, failed=self.finish,
                     completion=INFO_READY)

    def finish(self, result: IPInfo | None = None) -> None:
        """Снять блокировку формы при успехе, отмене и сетевой ошибке."""
        self.checking = False
        self.address.configure(state="normal")
        self.submit.configure(state="normal")
        self.result = result
        if result is None:
            self.title.configure(text="Проверка не завершена")
            return
        self.title.configure(text=result.ip)
        for cell, (_, value) in zip(self.cells, result.fields(), strict=True):
            cell.configure(text=value or "—")
        self.note.configure(text=result.note)
        self.copy_button.configure(state="normal")

    def copy(self) -> None:
        """Передать справку системному буферу только по нажатию кнопки."""
        if self.result:
            self.app.clipboard_clear()
            self.app.clipboard_append(self.result.summary())
            self.app.toast.notify("Данные 2IP скопированы")
