"""Фоновое наблюдение за автозагрузкой и просмотр изменений."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any
import customtkinter as c

from core.models import Finding
from core.startup_monitor import StartupMonitor, Snapshot, Change
from core.startup_sources import Entry, LINUX_RULES, WINDOWS_RULES, notify
from core.paths import WINDOWS
from gui.theme import ACCENT, SOFT
from gui.widgets import Table, button, row, label, check, confirm, output, show

if TYPE_CHECKING:
    from gui.app import App


class StartupView(c.CTkFrame):
    """Инвентаризация только для чтения с отдельным периодическим таймером."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        self.monitor = StartupMonitor()
        self.snapshot: Snapshot | None = None
        self.timer: str | None = None
        self.busy = False
        self.visible: dict[str,tuple[Entry,Change | None]] = {}
        self.mode = "Записи"
        bar = row(self)
        self.active = check(bar,"Наблюдать",app.cfg.startup_watch,self.settings)
        self.popular = check(bar,"Типовые исключения",app.cfg.startup_known,self.settings)
        self.alert = check(bar,"Уведомления ОС",app.cfg.startup_notify,self.settings)
        self.scan_button = button(bar,"Проверить",self.scan,True)
        self.status = label(self,"Первый снимок станет точкой отсчёта. Проверка каждые 60 секунд, пока открыт Hub.",13,SOFT)
        self.latest = label(self,"История ещё не загружена",14,ACCENT,wraplength=850)
        self.last_run = label(self,"",13,SOFT,wraplength=840)
        bar = row(self)
        for title in ("Записи","Неизвестные","История","Исключения"):
            button(bar,title,lambda mode=title:self.render(mode))
        self.allow = button(bar,"Исключить запись",self.toggle_trust,state="disabled")
        button(bar,"Сбросить свои",self.reset_trust)
        self.table = Table(self,("№","Название","Источник","Путь программы","Статус"))
        self.table.tree.column("№",width=40,minwidth=30,stretch=False)
        self.table.tree.column("Путь программы",width=250)
        self.table.tree.bind("<<TreeviewSelect>>",self.details)
        self.table.tree.tag_configure("Неизвестно",foreground="#D68A35")
        self.table.tree.tag_configure("Изменено",foreground="#DB556C")
        self.detail = output(self,122,False)
        show(self.detail,"Выберите строку для просмотра места регистрации и времени запуска, если ОС его сообщает. Неизвестный статус сам по себе не означает заражение.")

    def settings(self) -> None:
        """Сохранить переключатели и пересчитать отображение без запуска программ."""
        cfg = self.app.cfg
        cfg.startup_watch = bool(self.active.get())
        cfg.startup_known = bool(self.popular.get())
        cfg.startup_notify = bool(self.alert.get())
        self.app.persist()
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        if cfg.startup_watch and not self.app.smoke:
            self.scan()
        else:
            self.status.configure(text="Автопроверка отключена · доступна ручная проверка")
        self.render(self.mode)

    def scan(self) -> None:
        """Запускать не более одной проверки за раз."""
        if self.app.closing or self.busy:
            return
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        self.busy = True
        self.status.configure(text="Проверяем локальные источники…")
        self.scan_button.configure(state="disabled")
        known = self.app.cfg.startup_known
        self.app.run("Автозагрузка",lambda t:self.monitor.scan(known),self.apply,
                     quiet=True,failed=lambda:self.finish(True))

    def finish(self,error: bool = False) -> None:
        """Назначить следующую проверку после завершения текущей."""
        self.busy = False
        self.scan_button.configure(state="normal")
        if error:
            self.status.configure(text="Проверка не завершена. Проверьте права на чтение и запись снимка.")
        if self.app.cfg.startup_watch and not self.app.closing:
            self.timer = self.after(60000,self.scan)

    def apply(self,snap: Snapshot) -> None:
        """Доставить одно сводное предупреждение на группу новых изменений."""
        before = self.snapshot
        self.snapshot = snap
        note = ("Создан начальный снимок" if snap.first else "Проверено") + f" · {snap.at[11:19]} · {len(snap.entries)} записей"
        if snap.failures:
            note += " · неполные данные: "+", ".join(snap.failures)
        elif not self.app.cfg.startup_watch:
            note += " · вручную"
        self.status.configure(text=note,wraplength=825)
        latest = next((h for h in snap.history if h.event!="Удалено"),None)
        self.latest.configure(text=(f"Последнее обнаружение  ·  {latest.at[:19].replace('T',' ')}  ·  {latest.event}  ·  "
                                    f"{latest.item.name[:55]}  ·  {latest.item.source}  ·  {latest.item.target[:80]}") if latest else
                                    "Новых регистраций с первой проверки нет")
        latest_run = max((e for e in snap.entries if e.last_run.endswith("Z")),key=lambda e:e.last_run,default=None)
        self.last_run.configure(text=(f"Последний известный запуск  ·  {latest_run.last_run}  ·  {latest_run.name[:48]}  ·  {latest_run.target[:80]}"
                                      if latest_run else "Время запуска ОС не предоставила. Монитор отслеживает изменения регистраций."))
        if not before or before.entries!=snap.entries or before.trusted!=snap.trusted or before.history!=snap.history:
            self.render(self.mode)
        if snap.alerts:
            count = len(snap.alerts)
            text = f"Изменения автозагрузки · {count} записей требуют внимания"
            self.app.toast.notify(text,True)
            self.app.buttons[11].configure(text="Автозагрузка  •")
            self.app.history.append(Finding("Warning",text,11))
            self.app.sync()
            if self.app.cfg.startup_notify:
                self.app.run("Оповещение",lambda t:notify(count),quiet=True)
        if snap.failures and (not before or snap.failures!=before.failures):
            self.app.toast.notify("Часть источников автозагрузки недоступна. Откройте раздел «Автозагрузка».",True)
        self.finish()

    def status_for(self,item: Entry) -> str:
        """Применять персональное исключение только к точному отпечатку."""
        if self.snapshot and self.snapshot.trusted.get(item.key)==item.fingerprint:
            return "Подтверждено"
        if self.app.cfg.startup_known and item.known:
            return "Типовое"
        return "Неизвестно"

    def render(self,mode: str) -> None:
        """Фильтровать без потери записей истории."""
        self.mode = mode
        self.visible.clear()
        self.allow.configure(state="disabled")
        rows = []
        snap = self.snapshot
        pairs = ([(e.item,e) for e in snap.history] if mode=="История" else
                 [(r,None) for r in snap.entries]) if snap else []
        for item,change in pairs:
            status = change.event if change else self.status_for(item)
            if (mode=="Неизвестные" and status!="Неизвестно") or (mode=="Исключения" and status=="Неизвестно"):
                continue
            idx = str(len(rows)+1)
            self.visible[idx] = item,change
            rows.append((idx,item.name,item.source,item.target,status))
        self.table.update_rows(rows)
        if mode=="История" and snap and snap.history:
            change = snap.history[0]
            show(self.detail,f"{change.event}  ·  {change.at}\n{change.item.name}\n"
                             f"Регистрация  ·  {change.item.location}\nПрограмма  ·  {change.item.target}")
            return
        if mode=="Исключения":
            rules = WINDOWS_RULES if WINDOWS else LINUX_RULES
            show(self.detail,"Типовые пути"+(" в Program Files" if WINDOWS else "")+
                 " · учитываются также аргументы. Изменения всегда проверяются.\n"+
                 "\n".join(f"{title}  ·  {path}" for path,(title,_) in rules.items()))
        else:
            show(self.detail,f"{mode} · {len(rows)}. Выберите строку для подробностей. Время обнаружения и время запуска могут отличаться.")

    def selected(self) -> tuple[Entry,Change | None] | None:
        """Восстановить запись по номеру, независимо от сортировки."""
        tree = self.table.tree
        if not tree.selection():
            return None
        return self.visible.get(str(tree.item(tree.selection()[0],"values")[0]))

    def details(self,event: Any) -> None:
        """Показывать путь без потенциально секретных аргументов."""
        selected = self.selected()
        self.allow.configure(state="disabled")
        if not selected:
            return
        item,change = selected
        trusted = self.status_for(item)=="Подтверждено"
        if not change:
            self.allow.configure(state="normal",text="Убрать исключение" if trusted else "Исключить запись")
        text = [f"{item.name}  ·  {item.source}",f"Регистрация  ·  {item.location}",
                f"Программа  ·  {item.target}",f"Последний запуск по данным ОС  ·  {item.last_run or 'нет данных'}"]
        if change:
            text.insert(1, f"{change.event}  ·  обнаружено {change.at}")
            if change.previous:
                text.append("Предыдущий путь  ·  "+change.previous)
        text.append("SHA-256 регистрации  ·  "+item.fingerprint)
        show(self.detail,"\n".join(text))

    def reset_trust(self) -> None:
        """Подтвердить очистку всех ручных исключений."""
        if not self.busy and confirm("Убрать все ручные исключения автозагрузки, включая удалённые записи?"):
            self.app.run("Сброс исключений",lambda t:self.monitor.clear_trusted(),lambda _:self.scan())

    def toggle_trust(self) -> None:
        """Подтвердить только конкретную версию текущей записи."""
        selected = self.selected()
        if not selected or selected[1] or self.busy:
            return
        item = selected[0]
        enable = self.status_for(item)!="Подтверждено"
        if not confirm(("Пометить эту версию как проверенную?" if enable else "Снять подтверждение?")+
                       f"\n{item.location}\n{item.target}\nИзменение команды вызовет новое предупреждение."):
            return
        def done(_: Any) -> None:
            self.scan()
        self.app.run("Исключения",lambda t:self.monitor.trust(item,enable),done)
