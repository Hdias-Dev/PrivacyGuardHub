"""Единственное корневое окно. Обработчики событий выполняются в Tcl-потоке."""
from __future__ import annotations
from copy import deepcopy
from time import monotonic
import sys
from tkinter import TclError
from contextlib import suppress
from core.paths import WINDOWS
from queue import Empty
from tkinter import messagebox
from typing import Callable, Any
import customtkinter as c
from core import host_audit,leak_check
from core.browser import PROJECT_CHANNEL
from core.logger import LOG
from core.models import AuditSnapshot
from core.network_guard import NetworkGuard
from core.tunnel_manager import TunnelManager
from core.task_runner import TaskRunner, ProgressEvent, StatusEvent, ResultEvent, Token
from . import theme
from .task_status import Activity, ActivityBar, Completion, IDLE, INFO_READY
from .window import LinuxRedraw, WindowBar, repaint, setup_scaling
from .motion import install_wheel
from .site_dialog import request_site
from .widgets import ChannelLink,ToastBanner,label,AnimatedSwitch
from .views.dashboard_view import Dashboard
from .views.ports_view import Ports
from .views.leaks_view import Leaks
from .views.ip_check_view import IPCheckView
from .views.apps_hub_view import Apps
from .views.url_tls_view import URLView
from .views.file_opsec_view import Files
from .views.reports_view import Reports
from .views.settings_view import Settings
from .views.controls_view import Controls,Guide
from .views.browser_view import Browser
from .views.startup_view import StartupView
from .views.personas_view import Personas
from .views.mail_view import MailView

NAMES = ("Обзор","Утечки и сеть","Порты и процессы","Каталог приложений","Проверка URL / TLS","Файлы и OPSEC","Отчёты","Настройки","Браузер","Функции","Инструкция","Автозагрузка","Генератор профилей","Почта","Проверка IP")


class App(c.CTk):
    """Навигация, управление жизненным циклом и распределение результатов."""
    def __init__(self) -> None:
        setup_scaling()
        c.set_appearance_mode("dark")
        # У приложения свой заголовок. Смена цвета системного заголовка CTk
        # иначе повторно скрывает и показывает корневое окно.
        self._deactivate_windows_window_header_manipulation = WINDOWS
        theme.palette()
        super().__init__(fg_color=theme.BG)
        install_wheel(self)
        self.page = -1
        self.transition = None
        self.withdraw()
        if WINDOWS:
            self.attributes("-alpha",0.)
        self.title("PrivacyGuard Hub")
        self.minsize(1200,760)
        self.geometry("1250x800")
        self.smoke = False
        self.runner = TaskRunner()
        self.callbacks = {}
        self.activity = ActivityBar(self)
        self.splash = None
        self.closing = False
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.views,self.menus,self.buttons = [],[],[]
        self.icon_image = None
        self.profiles = {}
        self.history,self.port_findings,self.net_findings = [],[],[]
        self.snapshot = AuditSnapshot()
        self.ports_checked = self.audited = False
        self.saving = self.dirty = False
        self.save_future = None
        self.after(75,self.poll)

    def build(self,data: tuple[Any, ...]) -> None:
        """Собрать экраны по завершении фоновой загрузки."""
        self.cfg,self.entries,self.statuses,self.adapters,self.tools,self.store_exists,self.warnings = data
        self.guard = NetworkGuard(self.cfg)
        self.tm = TunnelManager(self.guard)
        theme.style()
        self.grid_columnconfigure(1,weight=1)
        self.grid_rowconfigure(1,weight=1)
        self.window_bar = WindowBar(self)
        self.window_bar.grid(row=0,column=0,columnspan=2,sticky='ew')
        side = c.CTkFrame(self,width=230,corner_radius=0,fg_color=theme.PANEL)
        side.grid(row=1,column=0,rowspan=2,sticky="nsew")
        side.grid_propagate(False)
        side.grid_columnconfigure(0,weight=1)
        side.grid_rowconfigure(len(NAMES)+4,weight=1)
        side.grid_rowconfigure(0,minsize=10)
        self.buttons = [None]*len(NAMES)
        position = 1
        for group,indices in (("ЗАЩИТА",(0,9,11,1,14,2)),("ИНСТРУМЕНТЫ",(8,3,12,13,4,5)),("УПРАВЛЕНИЕ",(6,7,10))):
            divider = c.CTkFrame(side,fg_color="transparent")
            divider.grid(row=position,sticky="ew",padx=20,pady=(7,2))
            c.CTkLabel(divider,text=group,text_color=theme.SOFT,height=20,
                       font=c.CTkFont(size=11,weight="bold")).pack(side="left")
            c.CTkFrame(divider,height=1,fg_color=theme.EDGE).pack(side="left",fill="x",expand=True,padx=(12,0))
            position += 1
            for i in indices:
                b = c.CTkButton(side,text=NAMES[i],anchor="w",height=29,border_spacing=4,corner_radius=10,
                    font=c.CTkFont(size=14),fg_color="transparent",text_color=theme.TEXT,
                    hover_color=theme.EDGE,command=lambda n=i:self.navigate(n))
                b.grid(row=position,column=0,sticky="ew",padx=10,pady=1)
                position += 1
                self.buttons[i] = b
        c.CTkFrame(side,height=1,fg_color=theme.EDGE).grid(row=position+1,sticky="ew",padx=19,pady=6)
        self.channel = ChannelLink(side, lambda: request_site(self, PROJECT_CHANNEL))
        self.channel.grid(row=position+2,sticky="ew",padx=16)
        self.off = AnimatedSwitch(side,text="Offline-режим",command=self.switch,progress_color="#0EAB8D")
        self.off.grid(row=position+3,pady=(5,0),sticky="w",padx=20)
        if self.guard.offline:
            self.off.select()
        credit = c.CTkLabel(side,text="create by PrivacyGuard Team",height=18,
                            font=c.CTkFont(size=12),text_color=theme.SOFT)
        credit.grid(row=position+4,sticky="w",padx=20,pady=(2,0))
        self.watch_label = c.CTkLabel(side,text="Сторож VPN   ·   выкл",text_color=theme.SOFT)
        self.watch_label.grid(row=position+5,pady=(2,8),sticky="w",padx=20)
        body = c.CTkFrame(self,fg_color="transparent")
        body.grid(row=1,column=1,sticky="nsew",padx=22,pady=12)
        header = c.CTkFrame(body,fg_color="transparent",height=50)
        header.pack(fill="x")
        header.pack_propagate(False)
        self.eagle_mark = c.CTkLabel(header,text="",image=self.brand)
        self.title_label = c.CTkLabel(header,text="",font=c.CTkFont(size=28,weight="bold"),text_color=theme.TEXT)
        self.title_label.pack(side="left")
        self.decorate_header()
        self.toast = ToastBanner(body,text="",corner_radius=7,wraplength=835)
        self.toast.pack(fill="x",pady=3)
        stack = c.CTkFrame(body,fg_color=theme.BG,corner_radius=0)
        stack.pack(fill="both",expand=True)
        stack.grid_rowconfigure(0,weight=1)
        stack.grid_columnconfigure(0,weight=1)
        bar = c.CTkFrame(self,corner_radius=0,fg_color=theme.PANEL)
        bar.grid(row=2,column=1,sticky="ew")
        self.status = c.CTkLabel(bar,text=IDLE,width=250,height=42)
        self.status.pack(side="left",padx=10,pady=5)
        self.progress = c.CTkProgressBar(bar,width=175,progress_color="#0FB594")
        self.progress.pack(side="left",padx=8)
        self.progress.set(0)
        self.cancel_button = c.CTkButton(bar,text="Отмена",width=83,state="disabled",
                                        command=lambda:self.runner.cancel(self.activity.current))
        self.cancel_button.pack(side="left",padx=10)
        self.chip = c.CTkLabel(bar,text="",width=165,fg_color=theme.EDGE,corner_radius=8)
        self.chip.pack(side="right",padx=16)
        self.route_label()
        constructors = iter((Dashboard,Leaks,Ports,Apps,URLView,Files,Reports,Settings,Browser,Controls,Guide,StartupView,Personas,MailView,IPCheckView))
        def next_view() -> None:
            if self.closing:
                return
            cls = next(constructors,None)
            if cls:
                self.views.append(cls(stack,self))
                self.after(1,next_view)
            else:
                self.navigate(0)
                self.after(15000,self.maintenance)
                if self.splash:
                    self.splash.target = 1.
                    self.splash.canvas.itemconfigure(self.splash.stage,text="Готово")
                else:
                    self.reveal()
        next_view()

    def reveal(self) -> None:
        """Показать готовое окно и предупредить о недоступных компонентах."""
        # Применить рамку и размеры до показа содержимого.
        self.update_idletasks()
        if self.closing:
            return
        if WINDOWS:
            with suppress(TclError):
                self.attributes("-alpha",0.)
        elif sys.platform.startswith("linux"):
            # На XWayland окно с нулевой непрозрачностью может не получить
            # первый кадр. Сразу задать пользовательскую непрозрачность.
            self.appearance()
        self.deiconify()
        self.update_idletasks()
        if self.closing:
            return
        self.window_bar.install()
        if WINDOWS or sys.platform.startswith("linux"):
            self.update_idletasks()
            self.after_idle(self.prepare_first_frame)
        else:
            self.after_idle(self.finish_reveal)

    def prepare_first_frame(self) -> None:
        """Обновить дочерние поверхности после установки оконной рамки."""
        if self.closing:
            return
        try:
            repaint(self)
        finally:
            self.after_idle(self.finish_reveal)

    def finish_reveal(self) -> None:
        """Показать готовый кадр с выбранной прозрачностью."""
        if self.closing:
            return
        if WINDOWS or not sys.platform.startswith("linux"):
            self.appearance()
        if WINDOWS:
            self.update_idletasks()
            repaint(self)
        if self.splash:
            self.splash.destroy()
            self.splash = None
        self.lift()
        self.focus_force()
        if not WINDOWS and sys.platform.startswith("linux"):
            self.window_bar.redraw = LinuxRedraw(self)
        if self.smoke:
            def visit(i: int) -> None:
                if i==4:
                    catalog = self.views[3]
                    canvas = catalog.list._parent_canvas
                    if len(catalog.cards) < len(self.entries):
                        self.after(150,visit,i)
                        return
                    card = next(iter(catalog.cards.values()))[0].description
                    canvas.yview_moveto(0.)
                    if WINDOWS:
                        card.event_generate("<MouseWheel>",delta=-120,x=4,y=4)
                    else:
                        card.event_generate("<Button-5>",x=4,y=4)
                    if canvas.yview()[0] == 0:
                        raise AssertionError("Прокрутка каталога недоступна")
                    catalog.list.wheel.reset()
                    canvas.yview_moveto(0.)
                if i < len(self.views):
                    self.navigate(i)
                    if i==9:
                        self.after(40,self.views[9].switches["local"].toggle)
                        self.after(230,self.views[9].switches["local"].toggle)
                    self.after(420,visit,i+1)
                else:
                    self.smoke_ok = len(self.views)==len(NAMES) and self.guard.offline
                    self.close()
            self.after(50,visit,0)
        if not self.smoke and self.cfg.startup_watch:
            self.after(500,self.views[11].scan)
        if self.warnings:
            self.toast.notify(" · ".join(self.warnings),True)

    def report_callback_exception(self,exc: type[BaseException],value: Any,tb: Any) -> None:
        """Не передавать сведения об исключениях в открытый лог."""
        LOG.error("TASK_ERROR")
        if getattr(self,"smoke",False):
            import traceback
            traceback.print_exception(exc,value,tb)
            self.smoke_ok = False
            self.close()
        elif len(self.views)<len(NAMES):
            messagebox.showerror("PrivacyGuard Hub","Не удалось подготовить интерфейс. Проверьте версии зависимостей.")
            self.close()
        else:
            self.toast.notify("Операция интерфейса не выполнена",True)

    def navigate(self,i: int) -> None:
        """Переключить видимый раздел."""
        old = self.page
        if self.transition:
            self.after_cancel(self.transition)
            self.transition = None
        self.page = i
        if old != i:
            if old>=0:
                self.buttons[old].configure(fg_color="transparent",text_color=theme.TEXT)
            self.buttons[i].configure(fg_color=("#D4F5EE","#163A35"),text_color=theme.ACCENT)
            self.decorate_header()
        if old >= 0 and old != i:
            self.views[old].place_forget()
        self.title_label.configure(text=NAMES[i])
        if i==11:
            self.buttons[i].configure(text=NAMES[i])
            if self.views[11].snapshot is None and self.cfg.startup_watch and not self.smoke:
                self.views[11].scan()
        view = self.views[i]
        if (i==3 and not view.rendered) or i in (0,6,9):
            view.refresh()
        previous = None
        def position(offset: int) -> None:
            nonlocal previous
            if previous!=offset:
                view.place(x=0,y=offset,relwidth=1,relheight=1)
                previous = offset
        if not self.cfg.animations or old in (-1,i):
            position(0)
            return
        start = monotonic()
        def step() -> None:
            t = min(1.,(monotonic()-start)/.22)
            ease = (1-t)**3
            position(round(24*ease))
            if t<1:
                self.transition = self.after(16,step)
            else:
                self.transition = None
        step()

    def appearance(self) -> None:
        """Прозрачность окна зависит от композитора системы."""
        with suppress(TclError):
            self.attributes("-alpha",self.cfg.opacity/100 if self.cfg.transparency else 1.)
        self.decorate_header()
        if self.views:
            self.views[0].decorate()

    def decorate_header(self) -> None:
        """На обзоре фоновый знак уже находится в карточке."""
        if self.cfg.watermark and self.page>0:
            self.eagle_mark.place(relx=1,rely=.5,anchor="e")
        else:
            self.eagle_mark.place_forget()

    def protection(self) -> tuple[int,int]:
        """Число выбранных мер и количество применимых переключателей."""
        if len(self.views)<9:
            return 0,0
        flags = [self.cfg.startup_watch,self.guard.offline,self.cfg.offline_mode,self.views[4].local.get(),
                 self.views[1].watchdog is not None,self.cfg.isolate_cache]
        if not WINDOWS:
            flags.append(self.cfg.browser_utc)
        return sum(map(bool,flags)),len(flags)

    def protection_text(self) -> str:
        """Доля настроек без утверждения о вероятности безопасности."""
        enabled,total = self.protection()
        return f"{round(100*enabled/max(total,1))}%   ·   включено {enabled} из {total} мер защиты"

    def route_label(self,action: str="default",route: str="") -> None:
        """Показать маршрут текущего действия."""
        key = self.guard.route_id(action,route)
        self.chip.configure(text="OFFLINE" if self.guard.offline else "ONLINE   ·   "+(
            "Прокси недоступен" if self.guard.hub_unavailable else
            "Direct" if key=="direct" else self.profiles.get(key,"Недоступен")))
        self.off.configure(text="Offline-режим")

    def switch(self) -> None:
        """Синхронно отозвать сетевые разрешения при переходе в Offline."""
        offline = bool(self.off.get())
        self.guard.switch(offline)
        LOG.info("OFFLINE" if offline else "ONLINE")
        self.route_label()
        if len(self.views)==len(NAMES):
            self.views[0].refresh()
            self.views[7].tunnels.sync_watch()
            self.views[9].refresh()
        if offline:
            self.runner.cancel(self.activity.current)
            self.run("Закрытие сети",lambda t:self.guard.cleanup(),quiet=True)

    def persist(self) -> None:
        """Объединить изменения настроек в последовательные записи."""
        if self.saving:
            self.dirty = True
            return
        cfg = deepcopy(self.cfg)
        self.saving = True
        def done(ok: bool) -> None:
            self.saving = False
            if self.dirty:
                self.dirty = False
                self.persist()
            elif ok:
                self.toast.notify("Настройки сохранены")
        key = self.run("Настройки",lambda t:cfg.save(),lambda _:done(True),quiet=True,failed=lambda:done(False))
        self.save_future = self.runner.futures.get(key)

    def sync(self) -> None:
        """Обновить список рисков и метрики."""
        self.snapshot.findings = self.net_findings+self.port_findings+self.history
        self.views[0].refresh()

    def audit(self,full: bool,route: str="") -> None:
        """Запустить сетевую проверку или полный аудит."""
        def task(t: Token) -> Any:
            t.status("Адаптеры и DNS")
            t.progress(.1)
            net = leak_check.audit(self.guard,route)
            t.progress(.6)
            ports = host_audit.audit() if full else None
            t.progress(1)
            return net,ports
        def done(result: Any) -> None:
            net,ports = result
            self.adapters,summary,self.net_findings = net
            self.views[1].refresh(self.adapters,summary)
            if full:
                self.snapshot = AuditSnapshot()
                self.audited = True
            else:
                for k in ("IPv4","IPv6","ASN","ASN / организация / страна","Маршрут"):
                    self.snapshot.summary.pop(k,None)
            self.snapshot.summary.update(summary)
            if ports:
                self.views[2].apply(ports)
            self.sync()
        self.run("Аудит",task,done,action="leak_check",route=route,completion=INFO_READY)

    def maintenance(self) -> None:
        """Проверять время простоя процессов вне GUI."""
        if not self.closing:
            self.run("Пул Xray",lambda t:self.tm.reap(),quiet=True)
            self.after(15000,self.maintenance)

    def run(self,title:str,work:Callable[[Token],Any],done: Callable[[Any], None] | None=None,
            quiet: bool=False,action: str="default",route: str="",failed: Callable[[], None] | None=None,
            completion: Completion="") -> str:
        """Зарегистрировать callbacks только на стороне GUI."""
        if self.closing:
            return ""
        key = self.runner.submit(work)
        self.callbacks[key] = (done,failed)
        if not quiet:
            self.activity.start(key,Activity(title,action,route,completion))
        return key

    def poll(self) -> None:
        """Обработать ограниченную порцию событий рабочего пула."""
        self.after(75,self.poll)
        pending = None
        for _ in range(120):
            try:
                event = self.runner.events.get_nowait()
            except Empty:
                break
            key = event.task_id
            if isinstance(event,(ProgressEvent,StatusEvent)):
                if self.splash:
                    if isinstance(event,ProgressEvent):
                        self.splash.target = event.value
                    else:
                        self.splash.canvas.itemconfigure(self.splash.stage,text=event.message)
                elif key in self.activity.jobs:
                    task = self.activity.jobs[key]
                    if isinstance(event,ProgressEvent):
                        task.progress = event.value
                    else:
                        task.title = event.message
                    if key == self.activity.current:
                        pending = key
                continue
            self.runner.active.pop(key,None)
            self.runner.futures.pop(key,None)
            done,fail = self.callbacks.pop(key,(None,None))
            self.activity.finish(key,isinstance(event,ResultEvent),
                                 event.value if isinstance(event,ResultEvent) else None)
            if isinstance(event,ResultEvent):
                if done:
                    done(event.value)
            else:
                if hasattr(self,"toast"):
                    self.toast.notify(event.message,True)
                else:
                    if not self.smoke:
                        messagebox.showerror("Ошибка запуска",event.message)
                    self.close()
                if fail:
                    fail()

        if pending and pending==self.activity.current:
            self.activity.draw()

    def close(self) -> None:
        """Отменить задачи и дождаться очистки без блокировки главного цикла."""
        if self.closing:
            return
        self.closing = True
        if len(self.views)>13:
            self.views[13].lock()
        self.withdraw()
        if self.splash:
            self.splash.withdraw()
        for key in list(self.runner.active):
            self.runner.cancel(key)
        if hasattr(self,"guard"):
            self.guard.switch(True)
            if len(self.views)>1 and self.views[1].watchdog:
                self.views[1].watchdog.stop()
        for timer in self.tk.call("after","info"):
            self.after_cancel(timer)
        def cleanup() -> None:
            try:
                if hasattr(self,"tm"):
                    try:
                        self.guard.cleanup()
                    finally:
                        self.tm.lock(True)
                if self.dirty or self.saving:
                    if self.save_future:
                        self.save_future.result()
                    self.cfg.save()
            finally:
                LOG.info("STOP")
        future = self.runner.pool.submit(cleanup)
        def finish() -> None:
            if not future.done():
                self.after(60,finish)
                return
            if future.exception():
                messagebox.showerror("PrivacyGuard Hub","Не все операции завершены. Проверьте процессы Xray и настройки.")
            self.runner.close()
            self.destroy()
        finish()
