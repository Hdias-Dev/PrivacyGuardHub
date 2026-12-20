"""Настройки текущего пользователя."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
from dataclasses import replace
from tkinter import filedialog
import customtkinter as c
from gui.task_status import INFO_READY
from core import logger
from gui.widgets import AnimatedSlider, row,label,button,entry,check,output,show,confirm
from .tunnels_tab import Tunnels


class Settings(c.CTkFrame):
    """Настройки сети, заставки и журнала."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        self.tabs = tabs = c.CTkTabview(self)
        tabs.pack(fill="both",expand=True)
        names = ("Общие","Заставка","Журнал","Туннели и маршруты")
        for name in names:
            tabs.add(name)
        general,splash,log,network = [tabs.tab(x) for x in names]
        cfg = app.cfg
        self.offline = check(row(general),"Запускать в Offline",cfg.offline_mode)
        self.fields = {}
        for k,title in (("ipv4","IPv4 · HTTPS, текстовый ответ"),("ipv6","IPv6 · HTTPS, текстовый ответ"),
                        ("interval","Сторож VPN · интервал в секундах"),("reports","Папка отчётов")):
            label(general,title)
            bar = row(general)
            self.fields[k] = entry(bar,value=getattr(cfg,k))
        button(bar,"Обзор",self.folder)
        bar = row(general)
        button(bar,"Сохранить",self.save,True)
        button(bar,"Сбросить пути приложений",self.reset)
        self.splash = check(row(splash),"Показывать заставку",cfg.show_splash_screen)
        self.rotate = check(row(splash),"Менять советы",cfg.rotate_tips_on_splash)
        self.seconds = label(splash,f"Длительность  ·  {cfg.splash_min_duration_ms/1000:g} с")
        self.duration = AnimatedSlider(splash,from_=5,to=10,number_of_steps=10,
            command=lambda v:self.seconds.configure(text=f"Длительность  ·  {v:g} с"))
        self.duration.set(cfg.splash_min_duration_ms / 1000)
        self.duration.pack(fill="x",padx=15,pady=15)
        button(row(splash),"Сохранить",self.save,True)
        bar = row(log)
        button(bar,"Показать журнал",lambda:app.run("Чтение журнала",lambda t:logger.FILE.read_text(encoding="utf-8"),lambda s:show(self.log,s),completion=INFO_READY))
        button(bar,"Очистить",self.clear)
        self.log = output(log)
        self.tunnels = Tunnels(network,app)

    def folder(self) -> None:
        """Выбрать каталог отчётов."""
        path = filedialog.askdirectory()
        if path:
            field = self.fields["reports"]
            field.delete(0,"end")
            field.insert(0,path)

    def reset(self) -> None:
        """Подтвердить сброс ручных путей."""
        if confirm("Сбросить все заданные вручную пути приложений?"):
            self.app.cfg.paths.clear()
            self.app.persist()
            self.app.views[3].scan()

    def clear(self) -> None:
        """Очистить локальный журнал после подтверждения."""
        if confirm("Очистить журнал и его резервные копии?"):
            self.app.run("Очистка лога",lambda t:logger.clear(),lambda _:show(self.log,""))

    def save(self) -> None:
        """Проверить и сохранить выбранные параметры."""
        try:
            values = {k:w.get().strip() for k,w in self.fields.items()}
            values.update(interval=int(values["interval"]),offline_mode=bool(self.offline.get()),
                          splash_min_duration_ms=round(self.duration.get()*1000),show_splash_screen=bool(self.splash.get()),
                          rotate_tips_on_splash=bool(self.rotate.get()))
            new = replace(self.app.cfg,**values)
            new.validate()
        except (ValueError,TypeError):
            return self.app.toast.notify("Проверьте HTTPS, путь, интервал 5–86400 с и длительность 5–10 с",True)
        vars(self.app.cfg).update(values)
        self.app.persist()
