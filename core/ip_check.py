"""Справка 2IP.ua об одном публичном адресе, без соединения с самим адресом."""
from __future__ import annotations

import ipaddress
import json
import math
import re
from dataclasses import dataclass
from typing import Any

from .network_guard import NetworkGuard, OfflineModeError
from .task_runner import UserError, Token

GEO_URL = "https://api.2ip.ua/geo.json?ip="
PROVIDER_URL = "https://api.2ip.ua/provider.json?ip="
INVALID = "Введите один публичный IPv4 или IPv6 без порта, маски и имени зоны"
BAD_REPLY = "2IP не вернул данные для этого адреса. Проверьте адрес и суточный лимит."


@dataclass(frozen=True)
class IPInfo:
    """Проверенные поля ответа для карточки и копирования по запросу."""
    ip: str
    country: str = ""
    region: str = ""
    city: str = ""
    coordinates: str = ""
    provider: str = ""
    asn: str = ""
    note: str = ""

    def fields(self) -> tuple[tuple[str, str], ...]:
        """Вернуть подписи и значения в порядке отображения."""
        return (("Страна", self.country), ("Провайдер", self.provider),
                ("Регион", self.region), ("Автономная система", self.asn),
                ("Город", self.city), ("Примерные координаты", self.coordinates))

    def summary(self) -> str:
        """Сформировать текст для буфера обмена без параметров подключения."""
        lines = [f"2IP.ua · {self.ip}", *(f"{key} — {value or '—'}" for key, value in self.fields())]
        if self.note:
            lines.append(self.note)
        return "\n".join(lines)


def public_ip(value: str) -> str:
    """Канонизировать одиночный адрес до формирования запроса."""
    if not isinstance(value, str) or "%" in value or len(value) > 45:
        raise UserError(INVALID)
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise UserError(INVALID) from None
    if (not address.is_global or address.is_multicast or address.is_reserved or
            (address.version == 6 and address.is_site_local)):
        raise UserError(INVALID)
    return str(address)


def _read(raw: str, expected: str) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise UserError(BAD_REPLY) from None
    if not isinstance(data, dict) or data.get("error"):
        raise UserError(BAD_REPLY)
    try:
        actual = public_ip(data.get("ip", ""))
    except UserError:
        raise UserError(BAD_REPLY) from None
    if expected and actual != expected:
        raise UserError("2IP вернул другой IP. Данные для него отброшены.")
    data["ip"] = actual
    return data


def _text(data: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str):
            text = value.strip()
            if text and text != "-" and len(text) <= 120 and text.isprintable():
                return text
    return ""


def _coordinates(data: dict[str, Any]) -> str:
    numbers = []
    for key, limit in (("latitude", 90), ("longitude", 180)):
        value = data.get(key)
        if type(value) not in (int, float, str):
            return ""
        try:
            number = float(value)
        except (ValueError, OverflowError):
            return ""
        if not math.isfinite(number) or abs(number) > limit:
            return ""
        numbers.append(f"{number:.4f}")
    return ", ".join(numbers)


def check_ip(guard: NetworkGuard, value: str, route: str, token: Token, epoch: int) -> IPInfo:
    """Получить географию и, для IPv4, провайдера по тому же адресу и маршруту."""
    guard.ensure_online(epoch)
    token.check()
    address = public_ip(value.strip()) if value.strip() else ""
    token.status("Геолокация · 2IP")
    raw = guard.get(GEO_URL + address, "leak_check", route)
    guard.ensure_online(epoch)
    token.check()
    geo = _read(raw, address)
    ip = geo["ip"]
    country = _text(geo, "country_rus", "country", "country_code")
    region = _text(geo, "region_rus", "region")
    city = _text(geo, "city_rus", "city")
    coords = _coordinates(geo)
    provider = asn = note = ""
    if ":" in ip:
        note = "Для IPv6 доступна только геолокация."
    else:
        token.progress(.5)
        token.status("Провайдер · 2IP")
        try:
            raw = guard.get(PROVIDER_URL + ip, "leak_check", route)
            network = _read(raw, ip)
            provider = _text(network, "name_rus", "name_ripe")
            number = str(network.get("as", "")).strip().upper().removeprefix("AS")
            if re.fullmatch(r"[0-9]{1,10}", number) and 0 < int(number) < 2**32:
                asn = f"AS{int(number)}"
        except OfflineModeError:
            raise
        except UserError:
            note = "Сведения о провайдере недоступны. Проверьте лимит 2IP."
        if not (provider or asn or note):
            note = "2IP не указал провайдера для этого адреса."
    guard.ensure_online(epoch)
    token.check()
    if not any((country, region, city, coords, provider, asn)):
        raise UserError(BAD_REPLY)
    token.progress(1.)
    return IPInfo(ip, country, region, city, coords, provider, asn, note)
