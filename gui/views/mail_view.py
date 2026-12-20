"""Личный список ящиков, официальные порталы и журнал ожидания писем."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from time import time
from tkinter import filedialog
from typing import Any, TYPE_CHECKING

import customtkinter as c
from core.mail import Book, CUSTOM, Mailbox, PROVIDERS, Request, portal
from core.task_runner import UserError
from gui.motion import SmoothFrame
from gui.site_dialog import request_site
from gui.theme import ACCENT, PANEL, SOFT
from gui.widgets import button, confirm, entry, label, menu, row

if TYPE_CHECKING:
    from gui.app import App


class MailView(SmoothFrame):
    """Пароль списка живёт в памяти до блокировки. Пароли почты вводятся на сайте."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        self.book: Book | None = None
        self.secret = ""
        self.busy = False
        self.requests: list[Request] = []
        self.timer: str | None = None
        self.session = 0
        self.folders: dict[Request,Path] = {}
        self.found: set[Request] = set()
        self.scan_job = ""
        self.next_scan = 0.
        label(self,"Почтовый сервис",19)
        bar = row(self)
        self.service = menu(bar,[*PROVIDERS,CUSTOM],self.provider_changed)
        self.custom = entry(bar,"Для своего домена · https://mail.example.org")
        self.custom.configure(state="disabled")
        button(bar,"Регистрация у провайдера",self.signup,True)
        label(self,"Ящик создаёт провайдер или администратор домена. После регистрации добавьте адрес в свой список.",14,SOFT,wraplength=790)
        self.status = label(self,"Список ящиков заблокирован",17,ACCENT)
        self.gate = c.CTkFrame(self,fg_color=PANEL)
        self.gate.pack(fill="x",pady=8)
        label(self.gate,"   Отдельный пароль списка · минимум 10 символов. Сохраните его, восстановление невозможно.",13,SOFT)
        bar = row(self.gate)
        self.password = entry(bar,"Пароль списка",secret=True)
        button(bar,"Разблокировать",lambda:self.unlock(False),True)
        self.repeat = entry(bar,"Повтор для нового списка",secret=True)
        button(bar,"Создать список",lambda:self.unlock(True))
        self.private = c.CTkFrame(self,fg_color="transparent")
        bar = row(self.private)
        self.address = entry(bar,"Адрес существующего ящика")
        button(bar,"Добавить адрес",self.add,True)
        button(bar,"Заблокировать",self.lock)
        bar = row(self.private)
        self.box = menu(bar,["Нет адресов"],self.select,300)
        button(bar,"Входящие",lambda:self.open(False))
        button(bar,"Сменить пароль",lambda:self.open(True))
        button(bar,"Убрать из списка",self.remove)
        self.source = label(self.private,"",13,SOFT,wraplength=800)
        label(self.private,"Ожидание кодов",18)
        label(self.private,"Укажите домен отправителя и время ожидания. Отметьте получение вручную или выберите письмо либо локальную папку с .eml для сверки заголовков. Таймер не определяет срок действия кода. Записи очищаются при блокировке.",13,SOFT,wraplength=810)
        bar = row(self.private)
        self.sender = entry(bar,"Домен отправителя · example.org")
        self.minutes = menu(bar,["5 мин","10 мин","15 мин","30 мин","60 мин"],width=105)
        button(bar,"Жду код",self.track,True)
        self.journal = c.CTkFrame(self.private,fg_color="transparent")
        self.journal.pack(fill="x")

    def provider_changed(self, value: str) -> None:
        """Разрешить ввод только для пользовательского портала."""
        self.custom.configure(state="normal" if value==CUSTOM else "disabled")

    def signup(self) -> None:
        """Открыть регистрацию без передачи адреса и данных профиля."""
        service = self.service.get()
        try:
            url = portal(self.custom.get()) if service==CUSTOM else PROVIDERS[service].signup
            if not url:
                raise UserError("Укажите официальный портал своего провайдера")
            request_site(self.app,url)
        except UserError as exc:
            self.app.toast.notify(str(exc),True)

    def unlock(self, create: bool) -> None:
        """Открыть существующий файл или создать новый без перезаписи."""
        if self.busy:
            return
        key = self.password.get()
        if not key or (create and (key!=self.repeat.get() or len(key)<10)):
            self.app.toast.notify("Введите пароль списка. Для создания повторите пароль длиной от 10 символов",True)
            return
        self.password.delete(0,"end")
        self.repeat.delete(0,"end")
        self.commit(Book() if create else None,key)

    def commit(self, candidate: Book | None, key: str) -> None:
        """Изменять список в GUI только после успешной операции с файлом."""
        if self.busy:
            self.app.toast.notify("Дождитесь завершения записи списка",True)
            return
        self.busy = True
        session = self.session
        def finish() -> None:
            self.busy = False
        def done(book: Book) -> None:
            finish()
            if session!=self.session:
                return
            self.book,self.secret = book,key
            self.status.configure(text=f"Зашифрованный список   ·   {len(book.boxes)}")
            self.gate.pack_forget()
            self.private.pack(fill="x")
            self.address.delete(0,"end")
            names = [b.address for b in book.boxes]
            self.requests = [r for r in self.requests if r.address in names]
            self.box.configure(values=names or ["Нет адресов"])
            self.box.set(names[-1] if names else "Нет адресов")
            self.select(self.box.get())
        self.app.run("Почтовый список",lambda t:Book.load(key) if candidate is None else candidate.save(key),
                     done,failed=finish)

    def lock(self) -> None:
        """Скрыть и очистить поля, отозвать ожидающие обновления экрана."""
        self.session += 1
        self.book,self.secret = None,""
        if self.scan_job:
            self.app.runner.cancel(self.scan_job)
        self.requests.clear()
        self.folders.clear()
        self.found.clear()
        self.private.pack_forget()
        self.gate.pack(fill="x",pady=8)
        self.box.configure(values=["Нет адресов"])
        self.box.set("Нет адресов")
        self.source.configure(text="")
        for field in (self.address,self.sender,self.password,self.repeat):
            field.delete(0,"end")
        self.custom.configure(state="normal")
        self.custom.delete(0,"end")
        self.provider_changed(self.service.get())
        self.status.configure(text="Список ящиков заблокирован")
        self.render()

    def add(self) -> None:
        """Добавить адрес с сервисом, выбранным сверху."""
        if self.book is None:
            return
        try:
            box = Mailbox(self.address.get(),self.service.get(),self.custom.get())
            self.commit(self.book.add(box),self.secret)
        except UserError as exc:
            self.app.toast.notify(str(exc),True)

    def current(self) -> Mailbox | None:
        """Найти адрес текущего выбора."""
        if self.book:
            return next((b for b in self.book.boxes if b.address==self.box.get()),None)
        return None

    def select(self, value: str) -> None:
        """Показать провайдера и запросы выбранного адреса."""
        box = self.current()
        self.source.configure(text=(f"{box.provider} · {box.links().inbox or 'портал не указан'}   "
                                    "Проверьте выбранный аккаунт в браузере перед сменой пароля."
                                    if box else "Выберите сервис сверху и добавьте свой адрес."))
        self.render()

    def remove(self) -> None:
        """Не затрагивать аккаунт у провайдера."""
        box = self.current()
        if box and self.book and confirm("Удалить из локального списка "+box.address+"? Почтовый ящик останется."):
            self.commit(self.book.remove(box),self.secret)

    def open(self, password: bool) -> None:
        """Перейти к выбранному порталу с предупреждением о сети."""
        box = self.current()
        if box:
            links = box.links()
            url = links.password if password else links.inbox
            if url:
                request_site(self.app,url)
                return
        self.app.toast.notify("Добавьте ящик с адресом портала провайдера",True)

    def track(self) -> None:
        """Создать таймер для выбранного получателя."""
        box = self.current()
        if not box:
            self.app.toast.notify("Сначала добавьте адрес",True)
            return
        try:
            req = Request.create(box.address,self.sender.get(),int(self.minutes.get().split()[0]))
        except UserError as exc:
            self.app.toast.notify(str(exc),True)
            return
        self.requests.insert(0,req)
        self.sender.delete(0,"end")
        self.render()

    def update_request(self, req: Request, received: bool) -> None:
        """Отметить письмо либо убрать строку."""
        if req in self.requests:
            if received:
                self.requests[self.requests.index(req)] = replace(req,received=time())
            else:
                self.requests.remove(req)
            self.render()

    def verify(self, req: Request) -> None:
        """Сравнить локальные заголовки, не извлекая код и не загружая ресурсы."""
        file = filedialog.askopenfilename(filetypes=[("Письмо","*.eml")])
        if not file:
            return
        def done(match: bool) -> None:
            if req not in self.requests:
                return
            if not match:
                self.app.toast.notify("Получатель, домен или дата письма не совпадают",True)
            elif confirm("Заголовки совпадают, но их можно подделать. Отметить письмо полученным?"):
                self.update_request(req,True)
        self.app.run("Заголовки письма",lambda t:req.matches(Path(file)),done)

    def watch(self, req: Request) -> None:
        """Наблюдать только за выбранной папкой отдельных писем до конца таймера."""
        if req in self.folders:
            self.folders.pop(req)
        else:
            folder = filedialog.askdirectory(title="Локальная папка .eml · сверка заголовков каждые 10 секунд",mustexist=True)
            if not folder or req not in self.requests:
                return
            self.folders[req] = Path(folder)
            self.next_scan = 0.
        self.render()

    def scan(self, now: float) -> None:
        """Сверить новые письма в фоне, удалить завершённые подписки."""
        active = {r:p for r,p in self.folders.items() if r.start+r.minutes*60>now}
        self.folders = active.copy()
        if not active and self.scan_job:
            self.app.runner.cancel(self.scan_job)
        if self.scan_job or not active or self.next_scan>now:
            return
        self.next_scan = now+10
        session = self.session
        def failed() -> None:
            self.scan_job = ""
            if session!=self.session:
                return
            for r,folder in active.items():
                if self.folders.get(r)==folder:
                    del self.folders[r]
            self.render()
        def done(result: list[Request]) -> None:
            self.scan_job = ""
            if session!=self.session:
                return
            for req in result:
                if req in self.requests and self.folders.get(req)==active[req]:
                    self.found.add(req)
                    del self.folders[req]
                    self.app.toast.notify("Найдено письмо с подходящими заголовками. Проверьте отправителя и содержимое.")
            if result:
                self.render()
        jobs = tuple(active.items())
        self.scan_job = self.app.run("Проверка .eml",lambda t:[r for r,p in jobs if r.has_mail(p)],
                                     done,quiet=True,failed=failed)

    def render(self) -> None:
        """Обновлять только подписи времени одним таймером."""
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        for child in self.journal.winfo_children():
            child.destroy()
        self.folders = {r:p for r,p in self.folders.items() if r in self.requests}
        self.found.intersection_update(self.requests)
        clocks = []
        for req in self.requests:
            if req.address!=self.box.get():
                continue
            bar = row(self.journal)
            moment = datetime.fromtimestamp(req.received or req.start).strftime("%H:%M:%S")
            c.CTkLabel(bar,text=f"{moment}  ·  {req.sender_domain}",width=255,wraplength=250,anchor="w").pack(side="left")
            clock = c.CTkLabel(bar,width=155,text_color=ACCENT,text=req.status(time()))
            clock.pack(side="left")
            if req.received is None:
                if req in self.found:
                    clock.configure(text="Есть совпадение")
                else:
                    watcher = button(bar,"Стоп" if req in self.folders else "Папка .eml",lambda r=req:self.watch(r))
                    clocks.append((clock,req,watcher))
                button(bar,"Получено",lambda r=req:self.update_request(r,True))
                button(bar,"Сверить .eml",lambda r=req:self.verify(r))
            button(bar,"Убрать",lambda r=req:self.update_request(r,False))
        def tick() -> None:
            self.timer = None
            now = time()
            for field,request,watcher in clocks:
                field.configure(text=request.status(now))
                if request.start+request.minutes*60<=now:
                    watcher.configure(text="Папка .eml",state="disabled")
            self.scan(now)
            if self.folders or any(r.start+r.minutes*60>now for _,r,_button in clocks):
                self.timer = self.after(1000,tick)
        tick()
