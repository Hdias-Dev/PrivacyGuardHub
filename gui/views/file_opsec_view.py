"""Контрольные суммы, подписи и метаданные."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
from core.task_runner import Token
from pathlib import Path
from tkinter import filedialog
import customtkinter as c
from gui.task_status import INFO_READY
from core import file_opsec as ops
from core.apps_hub import verify_installer
from gui.widgets import row,entry,button,label,output,show,confirm,check
from gui.theme import SOFT


class Files(c.CTkFrame):
    """Для перезаписи нужны две явные операции."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        bar = row(self)
        self.path = entry(bar,"Выберите файл или ISO")
        button(bar,"Выбрать файл",self.pick,True)
        self.tabs = c.CTkTabview(self)
        self.tabs.pack(fill="both",expand=True)
        self.tabs.add("Хеш-суммы")
        self.tabs.add("Метаданные")
        h = self.tabs.tab("Хеш-суммы")
        m = self.tabs.tab("Метаданные")
        self.expected = entry(row(h),"Ожидаемый SHA-256 (необязательно)")
        bar = row(h)
        button(bar,"SHA-256 / SHA-512",lambda:self.verify(None),True)
        pgp = button(bar,"Выбрать .asc и проверить",self.signature)
        if not app.tools["gpg"]:
            pgp.configure(state="disabled")
            label(h,"Для проверки подписи установите GnuPG и импортируйте проверенный ключ.",13,SOFT)
        self.digest = output(h)
        label(m,"Очистка базовых полей не удаляет водяные знаки, вложения и все скрытые данные. Проверьте копию через MAT2 или ExifTool. JPEG будет перекодирован.",13,SOFT,wraplength=795)
        bar = row(m)
        self.read = button(bar,"Прочитать",lambda:self.inspect(False))
        ext = button(bar,"ExifTool",lambda:self.inspect(True))
        if not app.tools["exiftool"]:
            ext.configure(state="disabled",text="ExifTool отсутствует")
        self.over = check(bar,"Перезапись",command=lambda:self.clean.configure(text="Заменить оригинал" if self.over.get() else "Создать очищенную копию"))
        self.clean = button(bar,"Создать очищенную копию",self.process,True)
        self.note = label(m,"",13,SOFT)
        self.meta = output(m)
        self.path.bind("<KeyRelease>",lambda e:self.file_changed())
        self.availability()

    def file_changed(self) -> None:
        """Новый путь всегда возвращает безопасный режим копирования."""
        self.over.deselect()
        self.clean.configure(text="Создать очищенную копию")
        self.availability()

    def availability(self) -> None:
        """Отключить недоступные действия для текущего формата."""
        ext = Path(self.path.get()).suffix.lower()
        pkg = {".pdf":"pypdf",".docx":"docx"}.get(ext)
        missing = pkg and not self.app.tools[pkg]
        for b in (self.clean,self.read):
            b.configure(state="disabled" if missing else "normal")
        self.note.configure(text=("Для этого формата требуется "+("python-docx" if pkg=="docx" else "pypdf")) if missing else "")

    def pick(self) -> None:
        """Выбрать файл и сбросить предыдущее сравнение."""
        name = filedialog.askopenfilename()
        if name:
            self.path.delete(0,"end")
            self.path.insert(0,name)
            self.file_changed()
            self.expected.delete(0,"end")
            self.availability()
            for box in (self.meta,self.digest):
                show(box,"")

    def verify(self,sig: Path | None) -> None:
        """Сопоставить хеши и проверить подпись при наличии."""
        path,expected = Path(self.path.get()),self.expected.get().strip()
        self.app.run("Проверка файла",lambda t:verify_installer(path,expected,sig,t.progress),
                     lambda r:show(self.digest,"\n\n".join(f"{k}\n{v}" for k,v in r.items())))

    def signature(self) -> None:
        """Указать отделённую подпись для проверки."""
        sig = filedialog.askopenfilename(filetypes=[("Подпись","*.asc *.sig"),("Все","*")])
        if sig:
            self.verify(Path(sig))

    def inspect(self,extended: bool) -> None:
        """Прочитать основные или расширенные метаданные."""
        path = Path(self.path.get())
        self.app.run("Метаданные",lambda t:ops.metadata(path,extended),lambda r:show(self.meta,r),completion=INFO_READY)

    def process(self) -> None:
        """Создать копию или подтвердить замену исходного файла."""
        path,over = Path(self.path.get()),bool(self.over.get())
        self.over.deselect()
        self.clean.configure(text='Создать очищенную копию')
        if over and not confirm(f"Заменить оригинал без резервной копии?\n{path}"):
            return
        def task(t: Token) -> Any:
            before = ops.metadata(path)
            t.check()
            dest = ops.clean(path,over)
            return f"Сохранено · {dest}\n\nДо\n{before}\n\nПосле\n{ops.metadata(dest)}"
        self.app.run("Очистка",task,lambda r:show(self.meta,r))
