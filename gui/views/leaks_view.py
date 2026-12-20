"""Проверка внешнего контура и наблюдение."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
from core.leak_check import Adapter
import customtkinter as c
from gui.widgets import RouteMenu, Table, button, row, output, show, menu, label
from gui.theme import SOFT
from core.vpn_watchdog import Watchdog
from core.logger import LOG


class Leaks(c.CTkFrame):
    """Экран сетевого состояния."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        bar = row(self)
        self.route = RouteMenu(bar,app)
        button(bar,"Проверить сеть",lambda:app.audit(False,self.route.get()),True)
        label(self,"В Online проверка обращается к двум IP-сервисам из настроек и ipinfo.io. Туннель показывает свой выход.",13,SOFT)
        self.info = output(self,140,False)
        bar = row(self)
        self.select = menu(bar,["Выберите адаптер"],width=230)
        self.toggle = button(bar,"Включить сторож",self.watch)
        self.state = c.CTkLabel(bar,text="STOPPED")
        self.state.pack(side="left",padx=12)
        self.table = Table(self,("Адаптер","Состояние","Адреса","VPN"))
        self.watchdog = None
        self.refresh(app.adapters,{})

    def refresh(self,adapters: list[Adapter],summary: dict[str, str]) -> None:
        """Синхронизировать отображение с текущим состоянием."""
        self.table.update_rows([(a.name,"UP" if a.up else "DOWN",", ".join(a.addresses),"VPN" if a.vpn else "—") for a in adapters])
        self.table.tree.tag_configure("VPN",foreground="#12BCA0")
        choices = [a.name for a in sorted(adapters,key=lambda x:not x.vpn)] or ["Выберите адаптер"]
        self.select.configure(values=choices)
        if self.select.get() not in choices:
            self.select.set(choices[0])
        show(self.info,"\n".join(f"{k}    {v}" for k,v in summary.items()) or "Доступен локальный просмотр. Для анализа нажмите «Проверить сеть».")

    def watch(self) -> None:
        """Переключить наблюдение за адаптером."""
        if self.watchdog:
            self.watchdog.stop()
            self.watchdog = None
            self.state.configure(text="STOPPED")
            self.app.watch_label.configure(text="Сторож VPN   ·   выкл")
            self.toggle.configure(text="Включить сторож")
            self.select.configure(state="normal")
        elif self.app.adapters:
            self.watchdog = Watchdog(self.app.guard,self.select.get())
            self.select.configure(state="disabled")
            self.toggle.configure(text="Остановить сторож")
            self.tick(self.watchdog)

    def tick(self,watch: Watchdog) -> None:
        """Запланировать следующую итерацию."""
        if self.watchdog is not watch or self.app.closing:
            return
        def done(events: list[Any]) -> None:
            if self.watchdog is not watch:
                return
            self.state.configure(text=watch.state)
            self.app.watch_label.configure(text="VPN   ·   "+watch.state)
            for f in events:
                LOG.info("VPN_EVENT")
                self.app.toast.notify(f.message,f.severity!="Info")
                self.app.history.append(f)
            self.app.sync()
            self.after(self.app.cfg.interval*1000,self.tick,watch)
        self.app.run("Сторож",lambda t:watch.tick(),done,quiet=True,failed=lambda:done([]))
