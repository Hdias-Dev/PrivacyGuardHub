"""Локальное управление профилями без вывода секретов."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
from concurrent.futures import CancelledError
from core.task_runner import Token, UserError
from core.free_proxy import FreeProxy, Health, INTERVAL_MS, MAX_DELAY
from tkinter import filedialog
from urllib.parse import quote
import customtkinter as c
from gui.motion import SmoothFrame
from gui.task_status import INFO_READY
from gui.widgets import row,entry,menu,button,label,confirm
from gui.theme import SOFT,ACCENT
from core.config import ACTIONS
from core.geonode import FreeResult, LIMIT, SessionSummary, VERIFY_SECONDS, SEARCH_SECONDS
from core.paths import executable


class Tunnels(SmoothFrame):
    """Матрица сохраняет только идентификаторы профилей."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.pack(fill="both",expand=True)
        self.app,self.tm = app,app.tm
        label(self,"Xray-core",17)
        label(self,"Используйте только проверенную официальную сборку. Не запускайте отозванные версии. SOCKS без пароля доступен всем локальным пользователям.",13,SOFT,wraplength=790)
        bar = row(self)
        self.path = c.CTkLabel(bar,text=app.cfg.xray or ("Обнаружен" if app.tools["xray"] else "Xray не найден"),wraplength=325)
        self.path.pack(side="left",padx=6)
        button(bar,"Выбрать Xray",self.choose)
        version = button(bar,"Версия",lambda:app.run("Версия",lambda t:self.tm.version(),lambda s:app.toast.notify(s)))
        test = button(bar,"Конфиг -test",lambda:self.act("check"))
        self.xrbuttons = [version,test]
        self.store = label(self,"Заблокировано" if app.store_exists else "Хранилище не создано",17,ACCENT)
        bar = row(self)
        self.pw = entry(bar,"Мастер-пароль",secret=True)
        button(bar,"Открыть / создать",self.unlock,True)
        button(bar,"Заблокировать сейчас",self.lock)
        self.free_busy = False
        self.session = FreeProxy(self.tm)
        self.watch_timer = ""
        self.watch_job = ""
        self.watch_warning = False
        self.free_status = label(self,"Бесплатные IP · GeoNode",16)
        label(self,"Публичные прокси могут записывать соединения и раскрывать ваш IP. "
              "Используйте их только для несекретных проверок.",13,SOFT,wraplength=770)
        bar = row(self)
        self.free_add = button(bar,"Использовать бесплатный IP",lambda:self.free_ips(True),True)
        self.free_clean = button(bar,"Перепроверить и очистить",lambda:self.free_ips(False))
        bar = row(self)
        self.free_choice = menu(bar,["Нет проверенных IP"],width=240)
        self.free_toggle = button(bar,"Подключить для Hub",self.toggle_proxy,True)
        self.free_note = label(self,"",13,SOFT,wraplength=770)
        self.health_label = label(self,"",13,ACCENT,wraplength=770)
        label(self,"API аккаунта GeoNode",16)
        label(self,"Для бесплатных IP аккаунт не нужен. Для просмотра сеансов введите данные прокси из кабинета "
              "GeoNode. Hub отправит их один раз на app-api.geonode.com по HTTPS и не сохранит.",13,SOFT,wraplength=770)
        bar = row(self)
        self.api_login = entry(bar,"Логин прокси GeoNode",secret=True)
        self.api_password = entry(bar,"Пароль прокси GeoNode",secret=True)
        self.api_check = button(bar,"Проверить сеансы",self.check_account)
        self.api_info = label(self,"Запросов к аккаунту ещё не было",13,SOFT,wraplength=770)
        self.api_job = ""
        label(self,"Личные профили и управление",16)
        bar = row(self)
        self.uri = entry(bar,"URI прокси или VLESS",secret=True)
        button(bar,"Добавить",lambda:self.change("new"))
        button(bar,"Заменить",lambda:self.change("edit"))
        button(bar,"Удалить",lambda:self.change("delete"))
        bar = row(self)
        self.scheme = menu(bar,["socks5h","socks5","http","https","vless"],width=105)
        self.server = entry(bar,"Сервер:порт",secret=True,width=120)
        self.login = entry(bar,"Логин / UUID",secret=True,width=105)
        self.extra = entry(bar,"Пароль / VLESS query",secret=True,width=145)
        button(bar,"Собрать URI",self.compose)
        bar = row(self)
        self.profile = menu(bar,["Нет профилей"],width=195)
        self.xrbuttons.append(button(bar,"Запуск",lambda:self.act("start")))
        button(bar,"Стоп",lambda:self.act("stop"))
        button(bar,"Тест IP",lambda:self.act("test"))
        button(bar,"Остановить все",lambda:app.run("Остановка",lambda t:self.tm.stop_all(),lambda _:self.refresh()))
        label(self,"Маршрутизация по действиям",17)
        self.routing = {}
        for act in ACTIONS:
            bar = row(self)
            c.CTkLabel(bar,text="Загрузки (download)" if act=="download" else act,width=175,anchor="w").pack(side="left")
            self.routing[act] = menu(bar,["Direct"],width=245)
        self.save_routes = button(row(self),"Сохранить маршруты",self.save,True)
        self.refresh()

    def choose(self) -> None:
        """Выбрать локальный бинарник Xray."""
        name = filedialog.askopenfilename()
        if name and confirm("Доверять этому исполняемому файлу Xray?\n"+name):
            def done(path: str) -> None:
                self.app.cfg.xray = path
                self.app.tools["xray"] = True
                self.path.configure(text=path)
                self.app.persist()
                self.refresh()
            self.app.run("Путь Xray",lambda t:executable(name,True),done)

    def compose(self) -> None:
        """Составить URI из маскируемых полей."""
        scheme,server,user,extra = self.scheme.get(),self.server.get(),self.login.get(),self.extra.get()
        auth = quote(user,safe="") if scheme=="vless" else quote(user,safe="")+":"+quote(extra,safe="")
        addr = scheme+"://"+(auth+"@" if user else "")+server+("?"+extra.lstrip("?") if scheme=="vless" else "")
        self.uri.delete(0,"end")
        self.uri.insert(0,addr)
        for field in (self.server,self.login,self.extra):
            field.delete(0,"end")

    def unlock(self) -> None:
        """Открыть или создать зашифрованное хранилище."""
        pw = self.pw.get()
        self.pw.delete(0,"end")
        self.app.run("Открытие хранилища",lambda t:self.tm.unlock(pw),lambda _:self.refresh())

    def lock(self) -> None:
        """Очистить поля и закрыть хранилище."""
        for field in (self.uri,self.pw,self.server,self.login,self.extra,self.api_login,self.api_password):
            field.delete(0,"end")
        if self.api_job:
            self.app.runner.cancel(self.api_job)
            self.api_job = ""
            self.api_check.configure(state="normal")
        self.api_info.configure(text="Данные аккаунта очищены")
        self.stop_watch()
        self.session = FreeProxy(self.tm)
        self.app.run("Блокировка",lambda t:self.tm.lock(),lambda _:self.refresh())

    def check_account(self) -> None:
        """Показать статистику без записи данных аккаунта в хранилище."""
        if self.api_job:
            return
        guard = self.app.guard
        if guard.offline:
            self.app.toast.notify("Выключите Offline для обращения к GeoNode",True)
            return
        login,password = self.api_login.get().strip(),self.api_password.get()
        if not login or not password:
            self.app.toast.notify("Заполните оба поля данными прокси GeoNode",True)
            return
        for field in (self.api_login,self.api_password):
            field.delete(0,"end")
        self.api_check.configure(state="disabled")
        self.api_info.configure(text="Запрашиваем активные сеансы…")
        epoch = guard.epoch

        def query(token: Token) -> SessionSummary:
            guard.ensure_online(epoch)
            return guard.geonode_sessions(login,password)

        def finish(summary: SessionSummary | None = None) -> None:
            if self.api_job != job:
                return
            self.api_job = ""
            self.api_check.configure(state="normal")
            if summary is None or guard.epoch != epoch:
                self.api_info.configure(text="Данные сеансов не получены")
                return
            text = f"Активных сеансов в аккаунте · {summary.total}"
            if summary.countries:
                text += "    Страны первых сеансов · " + ", ".join(summary.countries)
            self.api_info.configure(text=text)

        job = self.app.run("API GeoNode",query,finish,failed=finish,completion=INFO_READY)
        self.api_job = job

    def free_ips(self, replenish: bool) -> None:
        """Подтвердить передачу данных и выполнить проверку вне главного потока."""
        if self.free_busy or self.app.guard.hub_proxy:
            return
        if self.app.guard.offline:
            self.app.toast.notify("Для проверки GeoNode выключите Offline",True)
            return
        if not self.unlocked:
            self.app.toast.notify("Сначала откройте или создайте хранилище",True)
            return
        action = ("Подключить первый рабочий IP для всего Hub? Через каждые 5 с Hub проверяет IPv4 "
                  "по HTTPS через ipify. При задержке от 2 с, сбое или смене выхода Hub автоматически "
                  "выберет другой проверенный IP и уведомит вас. Переключение завершит текущие запросы "
                  "и изолированный сеанс. Системные настройки не меняются."
                  if replenish else "Перепроверить сохранённые IP GeoNode? После двух неудачных проверок "
                  "профиль удаляется. Изменение хранилища завершает изолированный сеанс.")
        if not confirm(action+"\n\nПроверка использует основной маршрут и публичные прокси. "
                       "Владельцы прокси видят IP подключения и могут вести журнал. "
                       "Не вводите пароли и платёжные данные. Автоперехода на Direct нет."):
            return
        epoch = self.app.guard.epoch
        self.free_busy = True
        self.free_toggle.configure(state="disabled")
        self.free_add.configure(state="disabled")
        self.free_clean.configure(state="disabled")
        self.free_note.configure(text=f"Проверяем прокси до {SEARCH_SECONDS:g} с. Для остановки нажмите «Отмена».")

        def finish(result: FreeResult | Health | None = None) -> None:
            self.free_busy = False
            self.refresh()
            if isinstance(result, Health):
                self.show_health(result, initial=True)
            elif result:
                text = (f"Доступно {result.total} из {LIMIT} · добавлено {result.added} · "
                        f"удалено {result.removed} · запросов через прокси {result.checked}")
                self.app.toast.notify(text,not result.total)

        if replenish:
            session = self.session = FreeProxy(self.tm)
            self.app.run("Подключение GeoNode",lambda t:session.connect(epoch),finish,
                         failed=finish,completion="Прокси подключён")
        else:
            self.app.run("Проверка GeoNode",lambda t:self.tm.refresh_free(False),finish,failed=finish)

    def stop_watch(self) -> None:
        """Отменить таймер и текущую проверку. Старый callback не меняет интерфейс."""
        if self.watch_timer:
            self.after_cancel(self.watch_timer)
            self.watch_timer = ""
        if self.watch_job:
            self.app.runner.cancel(self.watch_job)
            self.watch_job = ""
        self.watch_warning = False
        self.health_label.configure(text="")

    def sync_watch(self) -> None:
        """Запускать таймер только для активного сеанса в Online."""
        guard = self.app.guard
        if not guard.hub_proxy or not self.unlocked or guard.offline or self.free_busy:
            self.stop_watch()
        elif not self.watch_timer:
            self.watch_timer = self.after(INTERVAL_MS, self.watch_tick)
            self.health_label.configure(text="Контроль IP включён · ожидание проверки…")
            if not self.session.reload_at and not self.watch_job:
                self.prepare_reserves()

    def prepare_reserves(self) -> None:
        """Заранее получить варианты замены при ручном выборе или разблокировке."""
        session, epoch = self.session, self.app.guard.epoch

        def load(token: Token) -> None:
            try:
                session.prepare(epoch)
            except (UserError, CancelledError):
                return

        def finish(_: None = None) -> None:
            if self.watch_job == job:
                self.watch_job = ""

        job = self.app.run("Резерв GeoNode", load, finish, quiet=True, failed=finish)
        self.watch_job = job

    def watch_tick(self) -> None:
        """Запустить не более одной проверки за такт без индикатора загрузок."""
        self.watch_timer = ""
        guard = self.app.guard
        if self.app.closing or guard.offline or not guard.hub_proxy or not self.unlocked or self.free_busy:
            self.stop_watch()
            return
        self.watch_timer = self.after(INTERVAL_MS, self.watch_tick)
        if self.watch_job:
            return
        session, epoch = self.session, guard.epoch

        def probe(token: Token) -> Health | None:
            try:
                return session.check(epoch)
            except (UserError, CancelledError):
                return None

        def finish(result: Health | None = None) -> None:
            if self.watch_job != job:
                return
            self.watch_job = ""
            if result:
                self.show_health(result)
            elif not guard.offline and guard.hub_proxy:
                self.health_label.configure(text="Проверка прервана · повтор через 5 с")

        job = self.app.run("Контроль IP",probe,finish,quiet=True,failed=finish)
        self.watch_job = job

    def show_health(self, result: Health, initial: bool = False) -> None:
        """Показать причину смены IP и подавить одинаковые сообщения о недоступности."""
        guard = self.app.guard
        if guard.offline or guard.epoch != result.epoch or not guard.hub_proxy or not self.unlocked:
            return
        if not result.ip or self.watch_warning:
            self.app.route_label()
        if not result.ip:
            msg = "Пока нет замены. Новые запросы Hub приостановлены из-за " + result.reason
            self.health_label.configure(text=msg + " · повтор через 5 с")
            if not self.watch_warning:
                self.app.toast.notify(msg, True)
            self.watch_warning = True
            return
        if result.previous:
            self.refresh()
            self.app.toast.notify(f"IP изменён из-за {result.reason} · {result.previous} → {result.ip}", True)
        elif initial:
            self.app.toast.notify("Прокси подключён для Hub · " + result.ip)
        elif self.watch_warning:
            self.app.toast.notify("Связь с прокси восстановлена · " + result.ip)
        self.watch_warning = False
        self.health_label.configure(text=f"IPv4 · {result.ip}    HTTPS · {result.ms} мс    Проверка каждые 5 с")

    def toggle_proxy(self) -> None:
        """Запрашивать согласие как на общий маршрут, так и на возврат к Direct."""
        if self.free_busy:
            return
        guard = self.app.guard
        epoch = guard.epoch
        if guard.hub_proxy:
            key = ""
            question = ("Отключить общий прокси и вернуть сохранённые маршруты? "
                        "Среди них может быть Direct. Текущие запросы и изолированный сеанс завершатся.")
        else:
            name = self.free_choice.get()
            key = self.free_options.get(name,"")
            if not key or guard.offline:
                self.app.toast.notify("Нужны Online и проверенный IP GeoNode",True)
                return
            question = (f"Подключить {name} для всего сеанса Hub?\n\n"
                        "Проверки сети и TLS, сторож VPN, загрузки и изолированный браузер будут использовать "
                        "этот прокси. Текущие запросы и изолированный сеанс завершатся. "
                        "При сбое перехода на Direct не будет.\n\n"
                        "Системный трафик и сторонние программы не перехватываются. "
                        "SOCKS5 не шифрует трафик. Владелец прокси может вести журнал. "
                        "Не вводите пароли и платёжные данные.\n\n"
                        "Можно отказаться и выбрать другой IP в списке.")
            question += (f"\n\nПроверка через ipify каждые 5 с. При задержке от {MAX_DELAY:g} с, "
                         "ошибке или смене выхода Hub автоматически сменит IP с уведомлением.")
        if not confirm(question):
            return
        self.stop_watch()
        if key:
            self.session = FreeProxy(self.tm)
        else:
            epoch = guard.epoch
        self.free_busy = True
        self.refresh()
        self.free_note.configure(text=f"Сверяем IP выхода до {VERIFY_SECONDS:g} с. Можно нажать «Отмена»." if key else "Возвращаем маршруты…")

        def finish(success: bool) -> None:
            if success and not key:
                self.session = FreeProxy(self.tm)
            self.free_busy = False
            self.refresh()
            if success:
                self.app.toast.notify("Прокси подключён для Hub" if key else "Восстановлены сохранённые маршруты")

        self.app.run("Подключение GeoNode" if key else "Отключение GeoNode",
                     lambda t:guard.set_hub_proxy(key,epoch),lambda _:finish(True),
                     route=key,failed=lambda:finish(False),
                     completion="Прокси подключён" if key else "Прокси отключён")

    def change(self,cmd: str) -> None:
        """Изменить зашифрованную запись."""
        key = "" if cmd=="new" else self.selected()
        if cmd!="new" and (not key or not confirm("Изменить выбранный профиль? Назначенные маршруты останутся привязаны к его ID.")):
            return
        uri = None if cmd=="delete" else self.uri.get().strip()
        self.uri.delete(0,"end")
        def done(warnings: tuple[str, ...]) -> None:
            self.refresh()
            self.app.toast.notify(" ".join(warnings) or "Хранилище обновлено",bool(warnings))
        self.app.run("Запись профиля",lambda t:self.tm.change(uri,key),done)

    def selected(self) -> str:
        """Получить ID активного профиля."""
        return self.options.get(self.profile.get(),"")

    def act(self,cmd: str) -> None:
        """Выполнить операцию выбранного профиля."""
        key = self.selected()
        if not key:
            return self.app.toast.notify("Выберите профиль",True)
        if cmd=="test" and key in self.free_keys and not self.app.guard.hub_proxy:
            self.free_ips(False)
            return
        def task(t: Token) -> Any:
            if cmd=="test":
                return f"Выход доступен · {self.app.guard.test(key).elapsed_ms} мс"
            if cmd=="check":
                self.tm.check(key)
                return "Конфигурация принята"
            if cmd=="start":
                self.tm.start(key)
                return "Xray запущен"
            self.tm.stop(key)
            return "Остановлен"
        def done(msg: str) -> None:
            self.refresh()
            self.app.toast.notify(msg)
        self.app.run("Проверка туннеля",task,done,route=key,failed=self.refresh)

    def refresh(self) -> None:
        """Синхронизировать отображение с текущим состоянием."""
        old_key = self.selected() if hasattr(self,'options') else ''
        if not self.tm.mutex.acquire(False):
            self.after(120,self.refresh)
            return
        try:
            unlocked,profiles = self.tm.snapshot()
            self.app.store_exists |= unlocked
            self.unlocked = unlocked
            self.free_keys = self.tm.free_ids()
            self.app.profiles = {k:(f"{v} · GeoNode · {k[:6]}" if k in self.free_keys else f"{v} · {k[:8]}")
                                 for k,v in profiles.items()}
            self.store.configure(text=f"Разблокировано   {len(profiles)} / 10" if unlocked else ("Заблокировано" if self.app.store_exists else "Новое хранилище · пароль от 12 символов"))
            self.options = {v+(" · "+self.tm.states[k].value if k in self.tm.states else ""):k for k,v in self.app.profiles.items()}
        finally:
            self.tm.mutex.release()
        count = len(self.free_keys)
        active = self.app.guard.hub_proxy
        self.sync_watch()
        self.free_options = {v:k for k,v in self.app.profiles.items() if k in self.free_keys}
        old = self.free_choice.get()
        names = list(self.free_options) or ["Нет проверенных IP"]
        self.free_choice.configure(values=names,state="disabled" if active or not count or self.free_busy else "normal")
        self.free_choice.set(self.app.profiles.get(active,"Профиль заблокирован") if active
                             else old if old in names else names[0])
        self.free_toggle.configure(text="Отключить прокси Hub" if active else "Подключить для Hub",
                                   state="normal" if (active or count) and not self.free_busy else "disabled")
        self.free_status.configure(text="Бесплатные IP · GeoNode"+(f"   {count} / {LIMIT}" if unlocked else ""))
        self.free_add.configure(state="disabled" if self.free_busy or active else "normal")
        self.free_clean.configure(state="normal" if count and not self.free_busy and not active else "disabled")
        if not self.free_busy:
            note = "Откройте хранилище, чтобы добавить до четырёх проверенных IP."
            if unlocked:
                note = ("Выберите GeoNode в маршрутах ниже или в «Браузере». IPv4 выхода уже сохранён."
                        if count else "Включите Online и нажмите «Использовать бесплатный IP» для автоподключения.")
            if active:
                note = ("Автосмена IP при задержке от 2 с или сбое. Без перехода на Direct."
                        if active in self.free_keys else "Хранилище закрыто. Запросы Hub заблокированы до разблокировки или отключения прокси.")
            self.free_note.configure(text=note)
        for b in self.xrbuttons:
            b.configure(state="normal" if self.app.tools["xray"] else "disabled")
        choices = list(self.options) or ["Нет профилей"]
        self.profile.configure(values=choices)
        self.profile.set(next((name for name,key in self.options.items() if key==(active or old_key)),choices[0]))
        self.app.route_label()
        for item in self.app.menus:
            item.refresh(self.app.profiles)
        self.lookup = {"Direct":"direct",**{v:k for k,v in self.app.profiles.items()}}
        self.save_routes.configure(state="disabled" if active else "normal")
        for act,w in self.routing.items():
            key = self.app.cfg.action_routing.get(act,"direct" if act=="default" else "")
            options = (["Наследовать"] if act!="default" else [])+list(self.lookup)
            if key and key!="direct" and key not in self.app.profiles:
                name = "Недоступен · "+key[:8]
                self.lookup[name] = key
                options.append(name)
            w.configure(values=options,state="disabled" if active else "normal")
            w.set(next((n for n,k in self.lookup.items() if k==key),"Наследовать"))

    def save(self) -> None:
        """Проверить и сохранить выбранные параметры."""
        self.app.cfg.action_routing = {act:self.lookup[w.get()] for act,w in self.routing.items() if w.get() in self.lookup}
        self.app.persist()
        self.app.route_label()
