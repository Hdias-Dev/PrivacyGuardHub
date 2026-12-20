"""Явное открытие HTTPS-ссылок из интерфейса Hub."""
import ipaddress
import re
import webbrowser
from urllib.parse import urlsplit, urlunsplit

from .network_guard import NetworkGuard
from .task_runner import UserError


def site_url(value: str) -> str:
    """Нормализовать имя до ASCII и отклонить учётные данные, флаги и локальные схемы."""
    try:
        if len(value)>4096 or re.search(r"[\s\\\x00-\x1f\x7f]",value):
            raise ValueError
        url = urlsplit(value)
        if url.scheme!="https" or not url.hostname or url.username is not None or url.port==0:
            raise ValueError
        host = url.hostname.encode("idna").decode("ascii")
        if ":" in host:
            host = f"[{ipaddress.IPv6Address(host)}]"
        elif not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",label) for label in host.split(".")):
            raise ValueError
        if url.port:
            host += f":{url.port}"
        return urlunsplit(("https",host,url.path,url.query,url.fragment))
    except (ValueError,UnicodeError):
        raise UserError("Нужна полная ссылка HTTPS без логина и пароля") from None


def open_default(value: str, guard: NetworkGuard) -> None:
    """Системный браузер разрешён только по выбору пользователя."""
    guard.ensure_online()
    if guard.hub_proxy:
        raise UserError("Для общего прокси Hub выберите изолированный браузер")
    if not webbrowser.open(site_url(value),new=2):
        raise UserError("Системный браузер не открыл сайт")
