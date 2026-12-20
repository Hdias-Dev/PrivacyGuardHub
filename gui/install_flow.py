"""Общий переход от готового файла к установке."""
from __future__ import annotations

from pathlib import Path
from tkinter import filedialog, messagebox
from typing import TYPE_CHECKING

from core.downloads import MAX_SIZE
from core.file_opsec import hashes
from core.installer import Installed, install, method
from core.models import AppEntry
from core.package_selection import Target
from core.paths import WINDOWS
from core.task_runner import Token, UserError

if TYPE_CHECKING:
    from gui.app import App

ACTION = "Открыть EXE" if WINDOWS else "Установить"


def complete(app: App, item: AppEntry, file: Path, digest: str, verified: bool,
             installing: bool, epoch: int, local: bool = False) -> None:
    """Начать выбранное действие, отозвать его при смене сетевого режима."""
    if not installing:
        note = ("SHA-256 совпал с эталоном" if verified else "Сверьте SHA-256 с эталоном издателя")
        messagebox.showinfo("Файл сохранён",f"{file}\n\n{note}\n{digest}",parent=app)
        return
    try:
        app.guard.ensure_online(epoch)
    except UserError:
        app.toast.notify("Установка отменена после перехода в Offline",True)
        return
    if not verified:
        note = "Вы выбрали локальный файл." if local else "Файл сохранён. У издателя не получен эталон SHA-256."
        if not messagebox.askyesno(item.name,f"{note}\n{file}\n\nSHA-256\n{digest}\n\n"
                                    f"Сверьте источник и контрольную сумму. {ACTION} этот файл?",
                                    parent=app,default="no"):
            return

    catalog = app.views[3]
    catalog.install_status.configure(text=f"{item.name} · Проверка файла перед запуском")
    def failed() -> None:
        catalog.install_status.configure(text=f"{item.name} · Установка не завершена. Файл сохранён по пути {file}")

    def done(result: Installed) -> None:
        catalog.install_status.configure(text=f"{item.name} · {result.message}")
        if result.launcher:
            app.cfg.paths[item.id] = result.launcher
            app.persist()
        if result.refresh:
            app.views[3].scan()
            messagebox.showinfo(item.name,result.message+("\n\n"+result.launcher if result.launcher else ""),
                                parent=app)
        else:
            app.toast.notify(item.name+" · "+result.message)

    app.run(ACTION+" · "+item.name,lambda t:install(item,file,digest,app.guard,epoch,t),
            done,action="download",failed=failed)


def from_file(app: App, item: AppEntry) -> None:
    """Проверить и показать выбранный файл из предыдущей загрузки."""
    if app.guard.offline:
        app.toast.notify("Для запуска установщика отключите Offline",True)
        return
    epoch = app.guard.epoch
    selected = filedialog.askopenfilename(parent=app,title=item.name+" · Выберите установщик")
    if not selected:
        return
    path = Path(selected)

    def prepare(token: Token) -> str:
        app.guard.ensure_online(epoch)
        method(item,path.name,Target.current())
        if (str(path).startswith(("//","\\\\")) or path.is_symlink() or not path.is_file()
                or not 0<path.stat().st_size<=MAX_SIZE):
            raise UserError("Выберите локальный файл установщика")
        return hashes(path,token.progress)["sha256"]

    app.run("Проверка файла",prepare,lambda digest:complete(app,item,path,digest,False,True,epoch,True))
