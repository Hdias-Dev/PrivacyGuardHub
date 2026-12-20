"""Адреса API и разбор ответов без сохранения идентификаторов сеансов."""
from dataclasses import dataclass, replace
from ipaddress import IPv4Address
import json
import re

from .task_runner import UserError
from .tunnel_models import TunnelProfile
from .vless_parser import parse_profile

LIMIT = 4
VERIFY_SECONDS = 8.0
PROBE_SECONDS = 4.0
SEARCH_SECONDS = 35.0
LIST_URL = ("https://proxylist.geonode.com/api/proxy-list?limit=20&page=1"
            "&sort_by=lastChecked&sort_type=desc&protocols=socks5")
IP_ECHO = "https://api.ipify.org?format=json"
SESSIONS_URL = "https://app-api.geonode.com/api/sessions/proxies?page=1&pageSize=4"


@dataclass(frozen=True)
class SessionSummary:
    """Общее число сеансов и коды стран первых четырёх записей аккаунта."""
    total: int
    countries: tuple[str, ...]


def sessions(payload: str) -> SessionSummary:
    """Не передавать имена пользователей, домены, порты и ID в интерфейс."""
    try:
        data = json.loads(payload)
        rows, total = data["sessions"], data["total"]
    except (KeyError, ValueError, TypeError, RecursionError):
        raise UserError("GeoNode вернул неверный формат данных аккаунта") from None
    if (not isinstance(rows, list) or type(total) is not int or
            not 0 <= len(rows) <= min(total, 4) or not all(isinstance(row, dict) for row in rows)):
        raise UserError("Некорректная статистика сеансов GeoNode")
    codes = []
    for row in rows:
        country = row.get("country")
        if isinstance(country, str) and re.fullmatch("[a-zA-Z]{2}", country):
            codes.append(country.upper())
    return SessionSummary(total, tuple(codes))


def check_status(status: int) -> None:
    """Выводить только безопасные сообщения, без содержимого ответа API."""
    if status == 200:
        return
    messages = {
        401: "Проверьте логин и пароль прокси GeoNode",
        403: "GeoNode отказал в доступе. Проверьте права и параметры тарифа",
        407: "Прокси отклонил авторизацию. Проверьте выбранный маршрут",
        411: "Аккаунт GeoNode заблокирован",
        429: "Слишком много запросов к GeoNode. Повторите позже",
        466: "Исчерпан лимит трафика GeoNode",
    }
    raise UserError(messages.get(status, f"API GeoNode недоступен (HTTP {status})"))


@dataclass(frozen=True)
class FreeResult:
    """Статистика для интерфейса без адресов и портов."""
    total: int
    added: int
    removed: int
    checked: int


def public_ipv4(value: object) -> str:
    """Разрешить только каноническую запись публичного одноадресного IPv4."""
    if not isinstance(value, str):
        raise ValueError("Ожидается строка IPv4")
    ip = IPv4Address(value)
    if not ip.is_global or ip.is_multicast or ip.is_reserved or str(ip) != value:
        raise ValueError("Недопустимый IPv4")
    return str(ip)


def exit_ip(payload: str) -> str:
    """Принять только JSON-объект ipify с публичным IPv4."""
    try:
        return public_ipv4(json.loads(payload)["ip"])
    except (KeyError, TypeError, ValueError, RecursionError):
        raise ValueError("Неверный ответ API ipify") from None


def proxy_uri(host: str, port: int) -> str:
    """Исключить локальные сети, имена, учётные данные и дополнительные поля URI."""
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Недопустимый порт")
    return f"socks5h://{public_ipv4(host)}:{port}"


def candidates(payload: str) -> list[TunnelProfile]:
    """Принять только SOCKS5 из ограниченной выборки, один сервер на IP."""
    try:
        obj = json.loads(payload)
    except (ValueError, RecursionError):
        raise UserError("GeoNode вернул некорректный JSON") from None
    if not isinstance(obj, dict) or not isinstance(obj.get("data"), list):
        raise UserError("Неверный формат списка GeoNode")
    profiles: dict[str, TunnelProfile] = {}
    for item in obj["data"][:20]:
        if not isinstance(item, dict):
            continue
        protocols = item.get("protocols")
        if not isinstance(protocols, list) or "socks5" not in protocols:
            continue
        port = item.get("port")
        if isinstance(port, str) and re.fullmatch("[0-9]{1,5}", port):
            port = int(port)
        try:
            uri = proxy_uri(item.get("ip"), port)
        except ValueError:
            continue
        host = item["ip"]
        if host not in profiles:
            profiles[host] = replace(parse_profile(uri), geonode=True)
    if not profiles:
        raise UserError("GeoNode не вернул подходящих SOCKS5. Повторите позже")
    return list(profiles.values())
