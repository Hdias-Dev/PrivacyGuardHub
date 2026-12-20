"""Локальные эвристики и отдельный TLS-запрос."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
import customtkinter as c
from gui.task_status import INFO_READY
from core.url_tls import analyze,audit
from gui.widgets import RouteMenu,row,button,entry,check,output,show,label
from gui.site_dialog import request_site
from gui.theme import SOFT


class URLView(c.CTkFrame):
    """По умолчанию не устанавливает соединение."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        bar = row(self)
        self.url = entry(bar,"https://example.org")
        button(bar,"Проверить",self.start,True)
        button(bar,"Открыть сайт",lambda:request_site(app,self.url.get().strip()))
        bar = row(self)
        self.route = RouteMenu(bar,app)
        self.local = check(bar,"Только офлайн-анализ",True)
        label(self,"TLS устанавливает соединение с указанным хостом без загрузки страницы.",13,SOFT)
        self.result = output(self,120,False)
        label(self,"Сертификат и параметры TLS",18)
        self.cert = output(self)

    def start(self) -> None:
        """Выполнить локальную проверку и запрошенный TLS-аудит."""
        value,key = self.url.get().strip(),self.route.get()
        online = not self.local.get() and not self.app.guard.offline
        show(self.cert,"TLS не выполнялся")
        def done(data: Any) -> None:
            host,port,warnings = data
            show(self.result,f"{host}   ·   {port}\n"+("\n".join(warnings) or "Эвристических признаков не найдено. Это не гарантия безопасности."))
            if online:
                self.app.run("TLS",lambda t:audit(value,self.app.guard,key),
                             lambda result:show(self.cert,"\n".join(f"{k}    {v}" for k,v in result.items())),
                             action="url_tls",route=key,completion=INFO_READY)
        self.app.run("Анализ URL",lambda t:analyze(value),done)
