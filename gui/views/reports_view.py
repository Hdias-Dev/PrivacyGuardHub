"""Экспорт и расшифровка локальных отчётов."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
from copy import deepcopy
from tkinter import filedialog
from pathlib import Path
import customtkinter as c
from gui.task_status import INFO_READY
from core import report
from gui.widgets import row,entry,button,output,show,confirm,label
from gui.theme import SOFT


class Reports(c.CTkFrame):
    """Открытый текст расшифровки остаётся в превью."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        bar = row(self)
        button(bar,"Текущий отчёт",self.refresh)
        for fmt in ("json","md"):
            button(bar,"Экспорт "+fmt.upper(),lambda f=fmt:self.save(f))
        button(bar,"Зашифровать",lambda:self.save("pghub.enc"),True)
        button(bar,"Расшифровать",self.open)
        self.password = entry(row(self),"Пароль отчёта, минимум 12 символов",secret=True)
        label(self,"Экспортируется текущий аудит. Открытый отчёт может содержать IP, DNS и имена интерфейсов.",13,SOFT)
        self.box = output(self)

    def refresh(self) -> None:
        """Синхронизировать отображение с текущим состоянием."""
        show(self.box,report.render(self.app.snapshot) if self.app.audited else "Сначала выполните полный аудит")

    def save(self,fmt: str) -> None:
        """Проверить и сохранить выбранные параметры."""
        if not self.app.audited:
            return self.app.toast.notify("Сначала выполните полный аудит",True)
        pw = self.password.get() if fmt=="pghub.enc" else None
        if pw is not None and len(pw)<12:
            return self.app.toast.notify("Пароль должен содержать минимум 12 символов",True)
        if pw is None and not confirm("Сохранить отчёт без шифрования?"):
            return
        path = filedialog.asksaveasfilename(initialdir=self.app.cfg.reports,initialfile="audit."+fmt,defaultextension="."+fmt)
        if path:
            self.password.delete(0,"end")
            snapshot = deepcopy(self.app.snapshot)
            dest = Path(path if path.endswith("."+fmt) else path+"."+fmt)
            self.app.run("Экспорт",lambda t:report.export(dest,snapshot,pw),lambda _:self.app.toast.notify("Отчёт сохранён"))

    def open(self) -> None:
        """Открыть зашифрованный отчёт в памяти."""
        name = filedialog.askopenfilename(filetypes=[("PrivacyGuard","*.pghub.enc")])
        if name:
            pw = self.password.get()
            self.password.delete(0,"end")
            self.app.run("Расшифровка",lambda t:report.read_encrypted(Path(name),pw),lambda text:show(self.box,text),completion=INFO_READY)
