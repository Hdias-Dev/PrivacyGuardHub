"""Запуск отдельного Chromium с привязкой к профилю."""
from __future__ import annotations
from typing import TYPE_CHECKING, Any
from tkinter import filedialog
import customtkinter as c
from core.browser import BrowserSession
from core.navigation import site_url
from core.task_runner import UserError
from urllib.parse import urlsplit
from core.paths import executable, WINDOWS
from gui.motion import SmoothFrame
from gui.theme import PANEL, ACCENT, SOFT
from gui.widgets import button, check, confirm, entry, label, menu, row

if TYPE_CHECKING:
    from gui.app import App


class Browser(SmoothFrame):
    """Предварительная проверка и управление одним сеансом."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        self.session = BrowserSession(app.guard)
        self.job = ""
        self.previous_profile: str | None = None
        self.binary = app.cfg.browser_path or app.tools.get("chromium","")
        card = c.CTkFrame(self,fg_color=PANEL,corner_radius=16)
        card.pack(fill="x",pady=6)
        inner = c.CTkFrame(card,fg_color="transparent")
        inner.pack(fill="x",padx=22,pady=16)
        label(inner,"Изолированный сеанс",20)
        label(inner,"Chromium, Chrome, Edge или Brave откроется с временным профилем без расширений и синхронизации.",13,SOFT,wraplength=790)
        bar = row(inner)
        button(bar,"Выбрать браузер",self.pick)
        self.path = label(bar,self.binary or "Исполняемый файл не найден",13,SOFT,wraplength=570)
        bar = row(inner)
        self.profile = menu(bar,["Выберите профиль"],self.profile_changed,width=245)
        button(bar,"Туннели и хранилище",self.tunnels)
        self.profile_help = label(inner,"",13,SOFT,wraplength=790)
        bar = row(inner)
        self.ip = entry(bar,"Ожидаемый IPv4 выхода",secret=True)
        self.save_ip = button(bar,"Сохранить в профиле",self.pin)
        self.destination = entry(row(inner),"Адрес HTTPS или оставьте пустым для новой вкладки")
        self.utc = check(row(inner),"Часовой пояс UTC в процессе браузера",app.cfg.browser_utc and not WINDOWS,self.save)
        if WINDOWS:
            self.utc.configure(state="disabled",text="UTC через TZ доступен только на Linux")
        self.private = check(row(inner),"Приватное окно",app.cfg.isolate_cache,self.save)
        bar = row(inner)
        self.start = button(bar,"Проверить IP и открыть",self.launch,True)
        self.stop = button(bar,"Завершить сеанс",self.end,state="disabled")
        self.state = label(inner,"Нет активного сеанса",15,ACCENT)
        label(self,"Hub сверяет IPv4 перед запуском. IP может измениться после проверки. Кеш создаётся в отдельном временном каталоге и удаляется при штатном завершении. Ограничения WebRTC и UTC зависят от браузера. Сохраните работу перед включением Offline или блокировкой хранилища.",13,SOFT,wraplength=835)
        app.menus.append(self)
        self.refresh(app.profiles)

    def tunnels(self) -> None:
        """Перейти к настройке профилей."""
        self.app.navigate(7)
        self.app.views[7].tabs.set("Туннели и маршруты")

    def refresh(self,profiles: dict[str,str]) -> None:
        """Сохранять выбор только для доступных маршрутов."""
        self.options = {v:k for k,v in profiles.items() if v.startswith(("socks5h ","vless "))}
        old = self.profile.get()
        active = self.app.guard.hub_proxy
        self.profile.configure(values=["Выберите профиль",*self.options],state="disabled" if active else "normal")
        if active:
            if self.previous_profile is None:
                self.previous_profile = old
            self.profile.set(profiles.get(active,"Заблокировано"))
        else:
            restored = self.previous_profile or old
            self.previous_profile = None
            self.profile.set(restored if restored in self.options else "Выберите профиль")
            if restored not in self.options:
                self.ip.delete(0,"end")
        self.profile_changed(self.profile.get())

    def profile_changed(self, name: str) -> None:
        """У проверенного публичного прокси адрес выхода уже привязан."""
        free = "· GeoNode ·" in name
        if free:
            self.ip.delete(0,"end")
        state = "disabled" if free else "normal"
        self.ip.configure(state=state)
        self.save_ip.configure(state=state)
        self.profile_help.configure(text=(
            "GeoNode · IPv4 уже сохранён. Прокси может вести журнал. Не входите в личные аккаунты."
            if free else "Используйте VLESS или SOCKS5h по IP без авторизации. Укажите публичный IPv4 выхода, который сообщил провайдер."))

    def save(self) -> None:
        """Сохранить параметры следующего запуска."""
        self.app.cfg.browser_utc = bool(self.utc.get())
        self.app.cfg.isolate_cache = bool(self.private.get())
        self.app.persist()

    def pick(self) -> None:
        """Подтвердить вручную выбранный браузер."""
        path = filedialog.askopenfilename()
        if path and confirm("Использовать эту сборку Chromium или совместимого браузера?\n"+path):
            def done(value: str) -> None:
                self.app.cfg.browser_path = self.binary = value
                self.path.configure(text=value)
                self.app.persist()
            self.app.run("Проверка браузера",lambda t:executable(path,True),done)

    def pin(self) -> None:
        """Не сохранять адрес открытым текстом."""
        key = self.options.get(self.profile.get(),"")
        address = self.ip.get().strip()
        if key and address and confirm("Заменить ожидаемый IPv4 выбранного профиля? Активный сеанс завершится."):
            self.ip.delete(0,"end")
            self.app.run("Сохранение IP",lambda t:self.app.tm.pin(key,address),
                         lambda _:self.app.toast.notify("Адрес сохранён в зашифрованном хранилище"))
        elif not key or not address:
            self.app.toast.notify("Выберите профиль и введите IPv4",True)

    def prepare_site(self,url: str) -> None:
        """Предложить выбранный адрес без запуска незаполненного профиля."""
        if self.job:
            self.app.toast.notify("Завершите предыдущий сеанс перед открытием нового",True)
            return
        self.destination.delete(0,"end")
        self.destination.insert(0,url)
        self.private.select()
        if not WINDOWS:
            self.utc.select()
        if self.profile.get() in self.options and self.binary:
            self.launch()
        else:
            self.state.configure(text="Выберите профиль и нажмите «Проверить IP и открыть»")

    def launch(self) -> None:
        """Снять настройки в главном потоке до запуска."""
        key = self.options.get(self.profile.get(),"")
        binary,utc,private = self.binary,bool(self.utc.get()),bool(self.private.get())
        if self.app.guard.offline or not key or not binary:
            self.app.toast.notify("Нужны Online, браузер и разблокированный профиль",True)
            return
        raw = self.destination.get().strip()
        try:
            url = site_url(raw) if raw else ""
        except UserError as exc:
            self.app.toast.notify(str(exc),True)
            return
        warning = ("Даже при VPN сайт может увидеть реальный IP. Адрес будет передан процессу браузера.\n"
                   +urlsplit(url).netloc+"\n") if url else ""
        if "· GeoNode ·" in self.profile.get():
            warning += "Публичный прокси GeoNode может записывать соединения. Не вводите личные данные.\n"
        if not confirm(warning+"Проверить IPv4 и открыть изолированный сеанс?\n"+binary):
            return
        self.destination.delete(0,"end")
        self.state.configure(text="Сверяем адрес выхода…")
        self.start.configure(state="disabled")
        self.stop.configure(state="normal")
        self.job = self.app.run("Браузер",lambda t:self.session.launch(t,key,binary,utc,private,url),
                                lambda _:self.finished(),quiet=True,failed=self.finished)
        self.monitor()

    def monitor(self) -> None:
        """Обновлять состояние в GUI-потоке."""
        if self.job:
            if self.session.running.is_set():
                self.state.configure(text="Сеанс активен  ·  IPv4 совпал при запуске")
            self.after(350,self.monitor)

    def end(self) -> None:
        """Запросить остановку текущего процесса."""
        self.app.runner.cancel(self.job)

    def finished(self) -> None:
        """Вернуть элементы управления в исходное состояние."""
        self.job = ""
        self.state.configure(text="Нет активного сеанса")
        self.start.configure(state="normal")
        self.stop.configure(state="disabled")
