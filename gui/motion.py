"""Прокрутка с накоплением импульсов и одним таймером на область."""
from __future__ import annotations

import math
import sys
from tkinter import TclError
from time import monotonic
from typing import Any
import customtkinter as c


def approach(value: float, goal: float, seconds: float) -> float:
    """Положение зависит от прошедшего времени, в том числе при пропуске кадров."""
    return goal + (value-goal)*math.exp(-max(0.,seconds)/.050)


class Wheel:
    """Применять импульс в координатах yview без синхронного update()."""
    def __init__(self, widget: Any, bind: bool = True) -> None:
        self.widget = widget
        self.job = None
        self.goal = self.pos = self.last = 0.
        widget._pg_wheel = self
        if bind:
            for seq in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
                widget.bind(seq,self.push,add="+")
        widget.bind("<ButtonPress-1>",self.reset,add="+")
        widget.bind("<Unmap>",self.reset,add="+")

    def reset(self, event: Any = None) -> None:
        """Сбросить остаток движения перед сменой данных."""
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None

    def push(self, event: Any) -> str | None:
        """Объединять события тачпада и колеса."""
        if isinstance(event.state,int) and event.state & 5:
            return None
        start,end = self.widget.yview()
        span = end-start
        if span <= 0 or span >= 1:
            return None
        if event.num in (4,5):
            direction = -1. if event.num==4 else 1.
        else:
            delta = getattr(event,"delta",0)
            if not delta:
                return None
            direction = -delta/(1 if sys.platform=="darwin" or
                                (sys.platform.startswith("linux") and abs(delta)<10) else 120)
        if self.job is None:
            self.pos = self.goal = start
            self.last = monotonic()-.012
        change = direction*84*span/max(1,self.widget.winfo_height())
        if change*(self.goal-self.pos)<0:
            self.goal = self.pos
        self.goal = min(1-span,max(0.,self.goal+change))
        if self.job is None:
            self.step()
        return "break"

    def step(self) -> None:
        """Закончить движение при остатке меньше половины пикселя."""
        w = self.widget
        now = monotonic()
        self.pos = approach(self.pos,self.goal,now-self.last)
        self.last = now
        start,end = w.yview()
        resolution = (end-start)/max(1,w.winfo_height())
        if (abs(self.goal-self.pos)<=max(1e-8,resolution*.5)
                or not getattr(getattr(w.winfo_toplevel(),"cfg",None),"animations",False)):
            w.yview_moveto(self.goal)
            self.job = None
        else:
            w.yview_moveto(self.pos)
            self.job = w.after(15,self.step)


def route_wheel(root: Any, event: Any) -> str | None:
    """Выбрать ближайший видимый контейнер под мышью, включая его карточки."""
    target = event.widget
    try:
        if isinstance(event.x_root,int) and isinstance(event.y_root,int):
            target = root.winfo_containing(event.x_root,event.y_root) or target
    except (KeyError,TclError):
        target = event.widget
    while target is not None and target is not root and not isinstance(target,str):
        wheel = getattr(target,"_pg_wheel",None)
        if wheel is not None and wheel.widget.winfo_ismapped():
            return wheel.push(event)
        if isinstance(target,c.CTkSlider):
            break
        target = getattr(target,"master",None)
    return None


def install_wheel(root: Any) -> None:
    """Обрабатывать X11 и MouseWheel один раз до общих привязок Tk."""
    for seq in ("<Button-4>","<Button-5>","<MouseWheel>"):
        root.bind(seq,lambda event: route_wheel(root,event),add="+")


class SmoothFrame(c.CTkScrollableFrame):
    """Область с общей маршрутизацией колеса и независимой инерцией."""
    def __init__(self, parent: Any, **kwargs: Any) -> None:
        super().__init__(parent,**kwargs)
        self._parent_canvas.configure(yscrollincrement=1)
        self.wheel = Wheel(self._parent_canvas,bind=False)
        self._parent_frame._pg_wheel = self._pg_wheel = self.wheel
        self._scrollbar.bind("<Button-1>",self.wheel.reset,add="+")

    def bind_all(self, sequence: str | None = None, func: Any = None,
                 add: Any = None) -> Any:
        """Не дублировать глобальный обработчик колеса для каждой страницы."""
        if sequence in ("<Button-4>","<Button-5>","<MouseWheel>"):
            return None
        return super().bind_all(sequence,func,add)
