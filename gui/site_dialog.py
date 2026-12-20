"""Выбор перед передачей URL во внешний браузер."""
from __future__ import annotations
from typing import TYPE_CHECKING
from urllib.parse import urlsplit
import customtkinter as c

from core.browser import PROJECT_CHANNEL, open_channel
from core.navigation import site_url, open_default
from core.task_runner import UserError
from gui.theme import PANEL, ACCENT, SOFT
from gui.widgets import button, row, label

if TYPE_CHECKING:
    from gui.app import App


def request_site(app: App,value: str) -> None:
    """Дождаться явного выбора, не делая предварительных сетевых запросов."""
    try:
        app.guard.ensure_online()
        url = site_url(value)
    except UserError as exc:
        app.toast.notify(str(exc),True)
        return
    channel = url == PROJECT_CHANNEL
    browser, binary = app.tools.get("channel_browser", ("", "")) if channel else ("", "")
    dialog = c.CTkToplevel(app,fg_color=PANEL)
    dialog.withdraw()
    dialog.transient(app)
    dialog.title("Открытие сайта")
    dialog.resizable(False,False)
    box = c.CTkFrame(dialog,fg_color="transparent")
    box.pack(padx=25,pady=20)
    label(box,"Сайт может увидеть ваш реальный IP",20)
    label(box,url if channel else urlsplit(url).netloc,17,ACCENT,wraplength=486)
    label(box,"Даже при включённом VPN часть трафика может идти напрямую. Hub не проверял наличие утечки на этом сайте.",14,SOFT,wraplength=486)
    label(box,"В изолированном режиме Hub сверит IPv4 выбранного туннеля перед запуском. Откроется отдельный приватный профиль. Это не гарантирует анонимность.",14,SOFT,wraplength=486)
    if urlsplit(url).query or urlsplit(url).fragment:
        label(box,"Параметры адреса могут быть видны в списке процессов. Не открывайте ссылки с секретами.",13,"#D68A35",wraplength=486)

    def choose(isolated: bool) -> None:
        dialog.destroy()
        if app.guard.offline:
            app.toast.notify("Сеть заблокирована режимом Offline",True)
            return
        if isolated:
            app.navigate(8)
            app.views[8].prepare_site(url)
        elif binary:
            epoch = app.guard.epoch
            app.run("Канал проекта", lambda t:open_channel(binary,app.guard,epoch), route="direct")
        else:
            app.run("Открытие сайта",lambda t:open_default(url,app.guard),route="direct")

    bar = row(box)
    button(bar,"Изолированный режим",lambda:choose(True),True)
    direct = f"Открыть в {browser}" if browser else "Обычный браузер"
    button(bar,direct,lambda:choose(False),state="disabled" if app.guard.hub_proxy else "normal")
    button(bar,"Отмена",dialog.destroy)
    dialog.bind("<Escape>",lambda e:dialog.destroy())
    dialog.update_idletasks()
    left = app.winfo_rootx()+(app.winfo_width()-dialog.winfo_reqwidth())//2
    top = app.winfo_rooty()+(app.winfo_height()-dialog.winfo_reqheight())//2
    dialog.geometry(f"+{max(0,left)}+{max(0,top)}")
    dialog.deiconify()
    dialog.after(100,dialog.grab_set)
