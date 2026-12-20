"""Собственная строка управления окном PrivacyGuard Hub."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
import os
from contextlib import suppress
from tkinter import Canvas, Entry, Label, TclError, Text, Toplevel
from tkinter.ttk import Treeview
from typing import Any

import customtkinter as c
from core.paths import WINDOWS
from gui.theme import PANEL, EDGE, TEXT, SOFT


def setup_scaling() -> None:
    """Определить системный масштаб один раз до создания окон Tk."""
    if not WINDOWS:
        return
    user = ct.windll.user32
    # При смене DPI CTk временно меняет alpha и геометрию всех дочерних виджетов.
    # Масштабирование на соседнем мониторе выполняет композитор Windows.
    user.SetProcessDPIAware()
    dpi = user.GetDpiForSystem() if hasattr(user,"GetDpiForSystem") else 96
    scale = (dpi or 96)/96
    c.deactivate_automatic_dpi_awareness()
    c.set_widget_scaling(scale)
    c.set_window_scaling(scale)


def _native(app: Any) -> tuple[Any, int]:
    """Получить внешний HWND Tk без усечения указателя на x64."""
    user = ct.WinDLL("user32",use_last_error=True)
    user.GetAncestor.argtypes = [wt.HWND,wt.UINT]
    user.GetAncestor.restype = wt.HWND
    hwnd = user.GetAncestor(app.winfo_id(),2)  # GA_ROOT
    if not hwnd:
        raise OSError("Окно ещё не создано")
    return user,hwnd


def _redraw_visible(root: Any, *, recolor: bool = True) -> None:
    """Обновить цвета и поверхности текущей страницы после смены размеров в X11."""
    pending = [root]
    while pending:
        widget = pending.pop()
        if isinstance(widget,Toplevel) or not widget.winfo_ismapped():
            continue
        if recolor and isinstance(widget,c.CTkBaseClass):
            # При Configure библиотека может обновить только геометрию.
            widget._draw(no_color_updates=False)
        elif isinstance(widget,(Canvas,Label,Entry,Text,Treeview)):
            # Перерисовать всю поверхность, включая уже открытые участки.
            widget.event_generate("<Expose>",x=0,y=0,width=widget.winfo_width(),
                                  height=widget.winfo_height(),when="tail")
        # CTkFrame.winfo_children() скрывает служебный Canvas.
        children = widget.children.values()
        if isinstance(widget,c.CTkScrollableFrame):
            # У прокручиваемой страницы и невидимые карточки считаются mapped.
            canvas = widget._parent_canvas
            top = canvas.canvasy(0)
            bottom = top + canvas.winfo_height()
            for child in children:
                y = child.winfo_y()
                if y < bottom and y + child.winfo_height() > top:
                    pending.append(child)
        else:
            pending.extend(children)


def repaint(app: Any) -> None:
    """Перерисовать видимую часть окна после изменения нативной рамки."""
    if WINDOWS:
        with suppress(OSError,AttributeError,TclError):
            user,hwnd = _native(app)
            user.RedrawWindow.argtypes = [wt.HWND,ct.c_void_p,wt.HANDLE,wt.UINT]
            # RDW_INVALIDATE | RDW_ALLCHILDREN | RDW_UPDATENOW | RDW_FRAME
            user.RedrawWindow(hwnd,None,None,0x0581)
    elif app.tk.call("tk","windowingsystem") == "x11":
        _redraw_visible(app)


class LinuxRedraw:
    """Обновить поверхности в первом кадре и цвета после завершения разметки."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.size = (app.winfo_width(),app.winfo_height())
        self.pending: str | None = None
        self.resizing = False
        app.bind("<Configure>",self.resize,add="+")
        app.bind("<Map>",self.mapped,add="+")
        self.request()

    def resize(self,event: Any) -> None:
        """Пропустить дочерние события и перемещения без изменения размеров."""
        if event.widget is not self.app or event.width <= 1 or event.height <= 1:
            return
        size = (event.width,event.height)
        if size != self.size:
            self.size = size
            if not self.resizing and not self.app.closing:
                self.resizing = True
                self.app.after_idle(self._expose)
            self.request()

    def _expose(self) -> None:
        # Не ждать окончания анимации оконного менеджера с устаревшими пикселями.
        if self.resizing and not self.app.closing and self.app.winfo_viewable():
            _redraw_visible(self.app,recolor=False)

    def mapped(self,event: Any) -> None:
        """Обновить поверхности при восстановлении из свёрнутого состояния."""
        if event.widget is self.app:
            self.request()

    def request(self) -> None:
        """Дождаться последнего размера, в том числе при быстром повторном F11."""
        if self.app.closing:
            return
        if self.pending is not None:
            self.app.after_cancel(self.pending)
        self.pending = self.app.after(90,self._settled)

    def _settled(self) -> None:
        # Отложить за расчёт геометрии дочерних grid, pack и place.
        self.pending = self.app.after_idle(self._paint)

    def _paint(self) -> None:
        self.pending = None
        self.resizing = False
        if not self.app.closing and self.app.winfo_viewable():
            repaint(self.app)


def _move_windows(app: Any, x: int, y: int) -> None:
    """Одна системная операция перетаскивания за область заголовка."""
    user,hwnd = _native(app)
    user.SendMessageW.argtypes = [wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM]
    user.SendMessageW.restype = wt.LPARAM
    # WM_NCLBUTTONDOWN принимает экранные координаты с учётом левых мониторов.
    coords = (x & 0xffff) | ((y & 0xffff) << 16)
    user.ReleaseCapture()
    user.SendMessageW(hwnd,0x00A1,2,coords)  # HTCAPTION


def _hide_caption(app: Any) -> bool:
    """Изменить рамку только окна Hub, сохранив управление оконного менеджера."""
    if WINDOWS:
        u,hwnd = _native(app)
        u.GetWindowLongW.argtypes = [wt.HWND,ct.c_int]
        u.SetWindowLongW.argtypes = [wt.HWND,ct.c_int,wt.LONG]
        u.SetWindowPos.argtypes = [wt.HWND,wt.HWND,ct.c_int,ct.c_int,ct.c_int,ct.c_int,wt.UINT]
        style = u.GetWindowLongW(hwnd,-16)
        if not style:
            return False
        if not style & 0x00C00000:
            return True
        u.SetWindowLongW(hwnd,-16,style & ~0x00C00000)
        # SWP_FRAMECHANGED и SWP_NOCOPYBITS исключают копирование старой рамки.
        if not u.SetWindowPos(hwnd,None,0,0,0,0,0x0137):
            return False
        return not bool(u.GetWindowLongW(hwnd,-16) & 0x00C00000)
    if app.tk.call("tk","windowingsystem")!="x11" or not os.getenv("DISPLAY","").startswith((":","unix:")):
        return False
    # Снять декорации через подсказку оконному менеджеру X11/XWayland.
    x = ct.CDLL("libX11.so.6")
    x.XOpenDisplay.restype = ct.c_void_p
    display = ct.c_void_p(x.XOpenDisplay(None))
    if not display.value:
        return False
    try:
        root, parent = ct.c_ulong(), ct.c_ulong()
        children, count = ct.c_void_p(), ct.c_uint()
        if not x.XQueryTree(display,ct.c_ulong(app.winfo_id()),ct.byref(root),ct.byref(parent),
                            ct.byref(children),ct.byref(count)):
            return False
        if children.value:
            x.XFree(children)
        if parent.value in (0,root.value):
            return False
        x.XInternAtom.restype = ct.c_ulong
        atom = ct.c_ulong(x.XInternAtom(display,b"_MOTIF_WM_HINTS",0))
        data = (ct.c_ulong*5)(2,0,0,0,0)
        x.XChangeProperty(display,parent,atom,atom,32,0,data,5)
        x.XFlush(display)
        return True
    finally:
        x.XCloseDisplay(display)


class WindowBar(c.CTkFrame):
    """Перетаскивание, сворачивание, разворачивание и F11."""
    def __init__(self,app: Any) -> None:
        super().__init__(app,fg_color=PANEL,height=38,corner_radius=0)
        self.app = app
        self.redraw: LinuxRedraw | None = None
        self.fallback = False
        self.full = False
        self.offset = (0,0)
        self.drag_origin: tuple[int,int] | None = None
        self.pack_propagate(False)
        drag = c.CTkLabel(self,text="    PrivacyGuard Hub",anchor="w",text_color=SOFT,
                          font=c.CTkFont(size=13,weight="bold"))
        drag.pack(side="left",fill="both",expand=True)
        drag.bind("<ButtonPress-1>",self.begin)
        drag.bind("<B1-Motion>",self.move)
        drag.bind("<ButtonRelease-1>",self.end_drag)
        drag.bind("<Double-Button-1>",self.maximize)
        for symbol,cmd,color in (("×",app.close,"#BB3654"),("□",self.maximize,EDGE),("—",self.minimize,EDGE)):
            b = c.CTkButton(self,text=symbol,width=42,height=29,corner_radius=8,fg_color="transparent",
                            hover_color=color,text_color=TEXT,font=c.CTkFont(size=18),command=cmd)
            b.pack(side="right",padx=2,pady=4)
            if symbol=="□":
                self.max_button = b
        app.bind("<F11>",self.fullscreen,add="+")
        app.bind("<Escape>",self.escape,add="+")
        app.bind("<Alt-F4>",lambda e:app.close(),add="+")
        app.bind("<Map>",self.restore,add="+")

    def install(self) -> None:
        """Применить после создания нативного окна."""
        try:
            self.fallback = not _hide_caption(self.app)
        except (OSError,TclError,AttributeError):
            self.fallback = True
        if self.fallback and WINDOWS:
            # Сохранить системное управление при недоступном нативном API.
            self.fallback = False
        elif self.fallback:
            self.app.overrideredirect(True)

    def restore(self,event: Any) -> None:
        """Восстановить вид после сворачивания."""
        if event.widget is self.app and self.fallback and not self.app.closing:
            self.app.after_idle(lambda:self.app.overrideredirect(True))

    def begin(self,event: Any) -> None:
        """Запомнить смещение указателя."""
        self.drag_origin = (event.x_root,event.y_root)
        self.offset = event.x_root-self.app.winfo_x(),event.y_root-self.app.winfo_y()

    def end_drag(self,event: Any = None) -> None:
        """Завершить жест, включая короткий щелчок без движения."""
        self.drag_origin = None

    def move(self,event: Any) -> None:
        """Передать жест оконному менеджеру Windows после небольшого смещения."""
        if self.drag_origin is None or self.full or self.zoomed():
            return
        if WINDOWS:
            x,y = self.drag_origin
            if max(abs(event.x_root-x),abs(event.y_root-y))<3:
                return
            self.end_drag()
            try:
                _move_windows(self.app,event.x_root,event.y_root)
            except (OSError,AttributeError,TclError):
                self.app.toast.notify("Windows не удалось переместить окно",True)
            if not self.app.closing:
                self.app.after_idle(repaint,self.app)
            return
        x,y = event.x_root-self.offset[0],event.y_root-self.offset[1]
        self.app.tk.call("wm","geometry",self.app._w,f"+{x}+{y}")

    def zoomed(self) -> bool:
        """Считать фактическое состояние менеджера окон."""
        if WINDOWS:
            return self.app.state()=="zoomed"
        with suppress(TclError):
            return bool(self.app.tk.getboolean(self.app.attributes("-zoomed")))
        return False

    def minimize(self) -> None:
        """Временно вернуть системное управление при необходимости."""
        if self.fallback:
            self.app.overrideredirect(False)
        self.app.iconify()

    def maximize(self,event: Any = None) -> None:
        """Переключить размер, не закрывая приложение."""
        self.end_drag()
        if self.full or self.fallback:
            self.fullscreen()
            return
        zoom = not self.zoomed()
        try:
            if WINDOWS:
                self.app.state("zoomed" if zoom else "normal")
            else:
                self.app.attributes("-zoomed",zoom)
            self.max_button.configure(text="❐" if zoom else "□")
            if self.redraw:
                self.redraw.request()
        except TclError:
            self.fullscreen()

    def fullscreen(self,event: Any = None) -> str:
        """Полноэкранный режим по F11."""
        self.end_drag()
        if self.fallback:
            if self.full:
                self.app.geometry(self.saved)
            else:
                self.saved = self.app.geometry()
                self.app.geometry(f"{self.app.winfo_screenwidth()}x{self.app.winfo_screenheight()}+0+0")
        else:
            self.app.attributes("-fullscreen",not self.full)
        self.full = not self.full
        self.max_button.configure(text="❐" if self.full else "□")
        # Размер может остаться прежним при переходе из развёрнутого окна.
        if self.redraw:
            self.redraw.request()
        return "break"

    def escape(self,event: Any) -> None:
        """Esc возвращает оконный режим."""
        if self.full:
            self.fullscreen()
