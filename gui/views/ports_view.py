"""Вкладки локальных сокетов."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
import customtkinter as c
from gui.task_status import INFO_READY
from core.host_audit import audit
from gui.widgets import row,label,button,Table


class Ports(c.CTkFrame):
    """Инвентаризация без отправки пакетов."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        button(row(self),"Обновить",lambda:app.run("Таблица соединений",lambda t:audit(),self.apply,completion=INFO_READY),True)
        self.fire = label(self,"Брандмауэр · нет данных",wraplength=810)
        tabs = c.CTkTabview(self)
        tabs.pack(fill="both",expand=True)
        cols = ("Тип","Адрес","Порт","Удалённый","Статус","PID","Процесс","Риск")
        names = ("Активные соединения","Listening-порты")
        for name in names:
            tabs.add(name)
        self.active,self.listen = [Table(tabs.tab(s),cols,True) for s in names]

    def apply(self,data: tuple[Any, ...]) -> None:
        """Перенести результат проверки сокетов в таблицы."""
        active,listening,fw,findings = data
        self.active.update_rows(active)
        self.listen.update_rows(listening)
        self.fire.configure(text="Брандмауэр · "+fw)
        self.app.ports_checked = True
        self.app.port_findings = findings
        self.app.snapshot.summary.update({"Брандмауэр":fw,"Привязанные сокеты":str(len(listening))})
        self.app.sync()
