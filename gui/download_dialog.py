"""Выбор сборки и действия после загрузки."""
from __future__ import annotations
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import customtkinter as c

from core.downloads import Package, REPOSITORIES, manual, releases, save_package
from core.models import AppEntry
from core.package_selection import automatic, SOURCES, Selection, Target
from core.installer import compatible, method
from gui.install_flow import ACTION, complete
from gui.task_status import FILE_READY, INFO_READY
from gui.site_dialog import request_site
from core.task_runner import Token, UserError
from gui.theme import PANEL, SOFT
from gui.widgets import button,entry,label,menu,row,check

if TYPE_CHECKING:
    from gui.app import App


def download(app: App, item: AppEntry, installing: bool = False) -> None:
    """Скачать по нажатию на карточку, оставить ручной выбор при сомнениях."""
    if item.id not in SOURCES:
        DownloadDialog(app,item,installing=installing)
        return
    epoch = app.guard.epoch
    route = app.guard.route_id("download")
    def done(result: Selection) -> None:
        if result.file is None:
            DownloadDialog(app,item,result.items,installing)
            return
        complete(app,item,result.file,result.sha256,result.verified,installing,epoch)
    def failed() -> None:
        if token is not None and not token.stop.is_set() and not app.guard.offline and not app.closing:
            DownloadDialog(app,item,installing=installing)
    job = app.run("Поиск сборки · "+item.name,lambda t:automatic(item,app.guard,route,t,installing=installing),
                  done,action="download",route=route,failed=failed,
                  completion=lambda result:FILE_READY if result.downloaded else INFO_READY)
    token: Token | None = app.runner.active.get(job)


class DownloadDialog(c.CTkToplevel):
    """Отображать источник, размер и результат проверки файла."""
    def __init__(self, app: App, item: AppEntry, items: list[Package] | None = None, installing: bool = True) -> None:
        super().__init__(app,fg_color=PANEL)
        self.withdraw()
        self.title("Загрузка · "+item.name)
        self.transient(app)
        self.resizable(False,False)
        self.app,self.item = app,item
        self.packages = {}
        self.route = app.guard.route_id("download")
        self.via = "Direct" if self.route=="direct" else app.profiles.get(self.route,"Недоступный туннель")
        box = c.CTkFrame(self,fg_color="transparent")
        box.pack(padx=22,pady=18)
        label(box,item.name,21)
        label(box,"Маршрут загрузки  ·  "+self.via,13,SOFT)
        self.install_switch = (check(row(box),ACTION+" после скачивания",installing)
                               if item.kind in ("desktop_app","cli_tool") else None)
        label(box,"Если сборку выбрать автоматически не удалось, используйте страницу проекта или прямую ссылку.",14,SOFT,wraplength=485)
        button(row(box),"Официальный сайт · "+item.allowed_domains[0],self.website,True)
        repo = REPOSITORIES.get(item.id)
        if repo:
            label(box,"GitHub Releases  ·  "+repo,15)
            self.find = button(row(box),"Получить список релиза",self.fetch,True)
            self.selection = menu(row(box),list(self.packages) or ["Выберите установщик для своей ОС"],width=490)
            self.selection.set("Выберите сборку вручную")
            button(row(box),"Скачать выбранный файл",self.selected,True)
        label(box,"Прямая ссылка на файл  ·  "+", ".join(item.allowed_domains),14,SOFT,wraplength=485)
        self.url = entry(row(box),"https://…",width=480)
        self.hash = entry(row(box),"Эталон SHA-256 для прямой ссылки (если известен)",width=480)
        button(row(box),"Скачать по ссылке",self.direct)
        self.note = label(box,"Проверьте ОС и архитектуру. Перед запуском сверьте хеш или подпись с данными издателя.",13,SOFT,wraplength=485)
        if items and repo:
            self.order(items)
        self.update_idletasks()
        self.geometry(f"+{max(0,app.winfo_rootx()+(app.winfo_width()-self.winfo_reqwidth())//2)}+"
                      f"{max(0,app.winfo_rooty()+(app.winfo_height()-self.winfo_reqheight())//2)}")
        self.bind("<Escape>",lambda e:self.destroy())
        self.deiconify()
        self.focus_set()

    def website(self) -> None:
        """Передать проверенный адрес стандартному диалогу Hub."""
        from core.apps_hub import allowed
        if allowed(self.item):
            self.destroy()
            request_site(self.app,self.item.official_url)

    def order(self, items: list[Package]) -> None:
        """Сначала показать совместимые сборки, прочие оставить для сохранения."""
        def apply(target: Target) -> None:
            if not self.winfo_exists():
                return
            ranked = sorted(items,key=lambda pkg:not compatible(self.item,pkg.name,target))
            self.packages = {x.name:x for x in ranked}
            self.selection.configure(values=list(self.packages))
            self.selection.set("Выберите файл")
            self.note.configure(text=f"{target.os} · {target.arch} · {target.family or 'универсальные сборки'}. "
                                "Совместимые по имени файлы идут первыми. Для других форматов отключите установку.")
        self.app.run("Платформа",lambda t:Target.current(),apply,quiet=True)

    def fetch(self) -> None:
        """Получить метаданные только по кнопке."""
        self.find.configure(state="disabled")
        def reset() -> None:
            if self.winfo_exists():
                self.find.configure(state="normal")
                self.note.configure(text="Не удалось загрузить список. Проверьте сеть и доступность GitHub.")
        def done(items: list[Package]) -> None:
            if not self.winfo_exists():
                return
            self.find.configure(state="normal")
            self.order(items)
        app,item,route = self.app,self.item,self.route
        app.run("Список релиза",lambda t:releases(item,app.guard,route),done,
                action="download",route=route,failed=reset,completion=INFO_READY)

    def selected(self) -> None:
        """Не выбирать пакет автоматически."""
        pkg = self.packages.get(self.selection.get())
        if pkg:
            self.save(pkg)
        else:
            self.note.configure(text="Сначала получите список и выберите нужный файл.")

    def direct(self) -> None:
        """Проверить ссылку до выбора папки."""
        try:
            self.save(manual(self.item,self.url.get().strip(),self.hash.get().strip()))
        except UserError as exc:
            self.note.configure(text=str(exc))

    def save(self,pkg: Package) -> None:
        """Подтвердить скачивание с указанием маршрута и наличия эталона."""
        app,item,route = self.app,self.item,self.route
        if app.guard.offline:
            self.note.configure(text="Загрузка заблокирована режимом Offline")
            return
        epoch = app.guard.epoch
        installing = bool(self.install_switch and self.install_switch.get())
        if installing:
            def compatible_file(target: Target) -> None:
                if not self.winfo_exists():
                    return
                try:
                    method(item,pkg.name,target)
                except UserError as exc:
                    self.note.configure(text=str(exc)+". Для сохранения отключите установку.")
                    return
                self.transfer(pkg,True,epoch)
            app.run("Платформа",lambda t:Target.current(),compatible_file,quiet=True)
        else:
            self.transfer(pkg,False,epoch)

    def transfer(self,pkg: Package,installing: bool,epoch: int) -> None:
        """Связать выбранную загрузку и запуск с одним разрешением на сеть."""
        app,item,route = self.app,self.item,self.route
        folder = filedialog.askdirectory(parent=self,mustexist=True,title="Куда сохранить установщик?")
        if not folder:
            return
        dest = Path(folder)/pkg.name
        checksum = ("Будет проверен SHA-256\n"+pkg.sha256 if pkg.sha256 else
                    "Эталон SHA-256 не указан. Подлинность файла не подтверждена.")
        size = f"{pkg.size/1048576:.1f} МиБ" if pkg.size else "размер неизвестен"
        action = ACTION+" после скачивания" if installing else "Только сохранить файл"
        if not messagebox.askyesno("Скачать файл?",f"{urlsplit(pkg.url).hostname}  ·  {self.via}  ·  {size}\n"
                                    f"{dest}\n\n{checksum}\n\n{action}",default="no",parent=self):
            return
        if app.guard.offline or epoch!=app.guard.epoch:
            self.note.configure(text="Сетевой режим изменился. Повторите загрузку.")
            return
        self.destroy()
        def done(actual: str) -> None:
            complete(app,item,dest,actual,bool(pkg.sha256),installing,epoch)
        app.run("Загрузка "+item.name,lambda t:save_package(item,pkg,dest,app.guard,route,t),
                done,action="download",route=route,completion=FILE_READY)
