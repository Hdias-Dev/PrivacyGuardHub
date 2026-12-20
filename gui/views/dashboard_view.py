"""Обзор результатов."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
import customtkinter as c
from gui.motion import SmoothFrame
from gui.widgets import MetricCard, SeverityBadge, label, button, row
from gui.theme import PANEL, SOFT, ACCENT, EDGE
from core.report import score


class Dashboard(c.CTkFrame):
    """Метрики и быстрые переходы."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        hero = c.CTkFrame(self,fg_color=PANEL,corner_radius=18,height=167,border_width=1,border_color=EDGE)
        hero.pack(fill="x",pady=(0,12))
        hero.pack_propagate(False)
        self.eagle = c.CTkLabel(hero,text="",image=app.watermark)
        self.decorate()
        inner = c.CTkFrame(hero,fg_color="transparent")
        inner.pack(side="left",padx=23)
        label(inner,"НАСТРОЙКИ ЗАЩИТЫ",12,SOFT)
        self.percent = label(inner,"",23,ACCENT)
        self.meter = c.CTkProgressBar(inner,width=410,height=6,fg_color=EDGE,progress_color="#24B499")
        self.meter.pack(anchor="w",pady=8)
        button(row(inner),"Настроить функции",lambda:app.navigate(9))
        bar = row(self)
        bar.grid_columnconfigure((0,1,2,3),weight=1,uniform="kpi")
        self.cards = [MetricCard(bar,t,i) for i,t in enumerate(("Индекс гигиены","VPN-интерфейсы","Риски портов","Установлено"))]
        bar = row(self)
        button(bar,"Запустить полный аудит",lambda:app.audit(True),True)
        c.CTkLabel(bar,text="   Critical −20    /    Warning −7    /    Info 0",text_color=SOFT).pack(side="left")
        label(self,"Рекомендации",19)
        self.feed = SmoothFrame(self,fg_color=PANEL)
        self.feed.pack(fill="both",expand=True)
        self.refresh()

    def decorate(self) -> None:
        """Переключить фоновое изображение."""
        if self.app.cfg.watermark:
            self.eagle.place(relx=.96,rely=.5,anchor="e")
        else:
            self.eagle.place_forget()

    def refresh(self) -> None:
        """Синхронизировать отображение с текущим состоянием."""
        a = self.app
        self.percent.configure(text=a.protection_text())
        enabled,total = a.protection()
        self.meter.set(enabled/max(total,1))
        values = [f"{score(a.snapshot)}/100" if a.audited else "—",
                  str(sum(x.up and x.vpn for x in a.adapters)),
                  str(len(a.port_findings)) if a.ports_checked else "—",
                  f"{sum(bool(x.path) for x in a.statuses.values())} / {len(a.entries)}"]
        for card,value in zip(self.cards,values):
            card.value.configure(text=value)
        state = (a.audited,tuple(a.snapshot.findings))
        if getattr(self,"last_feed",None)==state:
            return
        self.last_feed = state
        self.feed.wheel.reset()
        for w in self.feed.winfo_children():
            w.destroy()
        if not a.snapshot.findings:
            label(self.feed,"   Нет замечаний по выполненным проверкам" if a.audited else "   Запустите аудит для получения рекомендаций.",color=SOFT)
        for f in sorted(a.snapshot.findings,key=lambda x:{"Critical":0,"Warning":1}.get(x.severity,2))[:100]:
            bar = row(self.feed)
            SeverityBadge(bar,f.severity)
            button(bar,"Открыть",lambda i=f.view:a.navigate(i))
            label(bar,f.message,wraplength=590)
