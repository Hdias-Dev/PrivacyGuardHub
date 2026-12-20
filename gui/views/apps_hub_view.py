"""Двухколоночный каталог с отложенным выводом."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
from core.models import AppEntry, AppStatus
from tkinter import filedialog, messagebox
import customtkinter as c
from gui.motion import SmoothFrame
from gui.task_status import INFO_READY
from core import apps_hub as hub
from core.paths import executable
from gui.site_dialog import request_site
from gui.download_dialog import DownloadDialog, download
from gui.install_flow import from_file
from core.paths import WINDOWS
from core.package_selection import SOURCES
from gui.theme import PANEL, ACCENT, SOFT
from gui.widgets import row,label,button,menu,check,SearchBar,confirm


class Apps(c.CTkFrame):
    """Карточки содержат только действия для соответствующего типа записи."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        self.generation = 0
        bar = row(self)
        self.search = SearchBar(bar,self.refresh)
        self.category = menu(bar,["Все категории"]+sorted({a.category for a in app.entries}),lambda _:self.refresh())
        self.filter = menu(bar,["Все","Установленные","Запущенные","Не найдены","Образ ОС"],lambda _:self.refresh())
        bar = row(self)
        button(bar,"Пересканировать",lambda:self.scan(True),True)
        button(bar,"Проверить установщик (SHA-256 / PGP)",self.installer)
        self.proxy = check(bar,"Прокси при запуске")
        self.install_status = label(self,"Папка загрузок · ~/Downloads/PrivacyGuard Hub. Установщик может использовать собственное соединение.",13,SOFT,wraplength=830)
        self.list = SmoothFrame(self,fg_color="transparent")
        self._pg_wheel = self.list.wheel
        self.list.pack(fill="both",expand=True)
        self.list.grid_columnconfigure((0,1),weight=1,uniform="app")
        self.list.bind("<Configure>",self.resize,add="+")
        self.width = 0
        self.rendered = False
        self.cards = {}
        self.empty = c.CTkLabel(self.list,text="Ничего не найдено. Измените фильтры.")

    def resize(self,event: Any) -> None:
        """Адаптировать ширину описаний карточек."""
        if abs(self.width-event.width)>40:
            self.width = event.width
            for card in self.list.winfo_children():
                if hasattr(card,"description"):
                    card.description.configure(wraplength=max(270,self.width//2-56))

    def installer(self) -> None:
        """Перейти к проверке установщика."""
        self.app.navigate(5)
        self.app.views[5].tabs.set("Хеш-суммы")
        self.app.views[5].pick()

    def scan(self,deep: bool=False) -> None:
        """Обновить локальные статусы приложений."""
        paths = self.app.cfg.paths.copy()
        def done(data: Any) -> None:
            self.app.statuses = data
            self.refresh()
            self.app.views[0].refresh()
        self.app.run("Поиск приложений",lambda t:hub.scan(self.app.entries,paths,deep),done,completion=INFO_READY)

    def set_path(self,a: AppEntry) -> None:
        """Выбрать и подтвердить portable-версию."""
        path = filedialog.askopenfilename()
        if path and confirm(f"Использовать этот файл для {a.name}?\n{path}"):
            def done(value: Any) -> None:
                self.app.cfg.paths[a.id] = value
                self.app.persist()
                self.scan()
            self.app.run("Проверка пути",lambda t:executable(path,True),done)

    def launch(self,a: AppEntry,s: AppStatus) -> None:
        """Подтвердить запуск найденного приложения."""
        proxy = bool(self.proxy.get()) and a.id!="tor"
        if self.app.guard.hub_proxy and not proxy:
            self.app.toast.notify("Для Tor отключите общий прокси Hub" if a.id=="tor" else
                                  "Включите «Прокси при запуске» или отключите общий прокси Hub",True)
            return
        warning = "\nПрограмма может проигнорировать настройки прокси." if proxy else ""
        if confirm(f"Запустить {a.name}?\n{s.path} {s.flatpak}\nВнешнее приложение имеет собственный доступ к сети."+warning):
            self.app.run("Запуск",lambda t:hub.launch(a,s,self.app.guard,proxy),action="app_launch",route="" if proxy else "direct")

    def download(self,a: AppEntry,installing: bool = False) -> None:
        """Отдельное действие только в Online."""
        if self.app.guard.offline:
            self.app.toast.notify("Для скачивания отключите Offline",True)
            return
        download(self.app,a,installing)

    def site(self,a: AppEntry) -> None:
        """Показать URL до открытия в браузере."""
        if not hub.allowed(a):
            self.app.toast.notify("Домен не разрешён каталогом",True)
            return
        request_site(self.app,a.official_url)

    def details(self,a: AppEntry) -> None:
        """Показать ограничения и назначение приложения."""
        if messagebox.askyesno(a.name,f"{a.summary}\n\n{a.caveats}\n\n{', '.join(a.threat_model_tags)}\n"
                               f"Платформы · {', '.join(a.platforms)}\nУровень · {a.recommended_for}\n{a.official_url}"
                               +("\n\nСбросить ручной путь?" if a.id in self.app.cfg.paths else "\n\nПерейти к проверке установщика?")):
            if a.id in self.app.cfg.paths:
                self.app.cfg.paths.pop(a.id)
                self.app.persist()
                self.scan()
            else:
                self.installer()

    def refresh(self) -> None:
        """Синхронизировать отображение с текущим состоянием."""
        self.rendered = True
        self.list.wheel.reset()
        self.list._parent_canvas.yview_moveto(0)
        self.generation += 1
        gen = self.generation
        self.empty.grid_remove()
        for card,status in self.cards.values():
            card.grid_remove()
        rows = []
        for a in self.app.entries:
            s = self.app.statuses.get(a.id,hub.AppStatus())
            match = {"Все":True,"Установленные":bool(s.path),"Запущенные":s.running,
                     "Не найдены":not s.path and a.kind in ("desktop_app","cli_tool"),"Образ ОС":a.kind=="os_image"}
            if (self.category.get() in ("Все категории",a.category) and match[self.filter.get()]
                and self.search.get().casefold() in f"{a.name} {a.summary} {a.threat_model_tags}".casefold()):
                rows.append((a,s))
        def batch(i: int) -> None:
            if gen != self.generation:
                return
            n = i
            while n < len(rows):
                a,s = rows[n]
                cached = self.cards.get(a.id)
                if cached and cached[1]==s:
                    cached[0].grid(row=n//2,column=n%2)
                    n += 1
                    continue
                if cached:
                    cached[0].destroy()
                card = c.CTkFrame(self.list,fg_color=PANEL,corner_radius=13)
                self.cards[a.id] = (card,s)
                card.grid(row=n//2,column=n%2,padx=5,pady=5,sticky="nsew")
                content = c.CTkFrame(card,fg_color="transparent")
                content.pack(fill="both",expand=True,padx=13,pady=9)
                label(content,a.name,18)
                status = "Запущено" if s.running else "Установлено" if s.path else {
                    "os_image":"Образ ОС","web_service":"Веб-сервис","mobile_ref":"Мобильное"}.get(a.kind,"Не найдено")
                label(content,a.category+"    /    "+status,13,ACCENT)
                card.description = label(content,a.summary,13,SOFT,wraplength=max(270,self.width//2-56))
                bar = row(content)
                button(bar,"Подробнее",lambda x=a:self.details(x))
                button(bar,"Офиц. сайт",lambda x=a:self.site(x))
                if a.kind in ("desktop_app","cli_tool","os_image"):
                    button(bar,"Вручную",lambda x=a:DownloadDialog(self.app,x))
                    if a.id in SOURCES:
                        bar = row(content)
                        action = "Скачать и открыть EXE" if WINDOWS else "Скачать и установить"
                        button(bar,action,lambda x=a:self.download(x,True),True)
                        button(bar,"Только скачать",lambda x=a:self.download(x))
                if a.kind in ("desktop_app","cli_tool"):
                    bar = row(content)
                    button(bar,"Запустить",lambda x=a,y=s:self.launch(x,y),True,state="normal" if s.path else "disabled")
                    button(bar,"Указать путь",lambda x=a:self.set_path(x))
                    button(bar,"Открыть EXE" if WINDOWS else "Установить из файла",lambda x=a:from_file(self.app,x))
                n += 1
                break
            if n<len(rows):
                self.after(6,batch,n)
            else:
                self.list.after_idle(self.reset_scroll)
        if not rows:
            self.empty.grid(row=0,column=0,columnspan=2,pady=40)
        batch(0)

    def reset_scroll(self) -> None:
        """Синхронизировать границы после последней порции карточек."""
        canvas = self.list._parent_canvas
        canvas.configure(scrollregion=canvas.bbox("all"))
