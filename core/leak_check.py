"""Локальная инвентаризация и проверка выхода выбранного маршрута."""
import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from .models import Finding
from .network_guard import NetworkGuard, OfflineModeError


VPN = re.compile("tun|tap|^wg|wireguard|mullvad|proton|openvpn|tailscale|happ|xray", re.I)


@dataclass(frozen=True)
class Adapter:
    """Адреса интерфейса и эвристическая VPN-метка."""
    name: str
    up: bool
    vpn: bool
    addresses: tuple[str, ...]


def interfaces() -> list[Adapter]:
    """Прочитать только локальное состояние."""
    import psutil
    stats = psutil.net_if_stats()
    return [Adapter(name, bool(name in stats and stats[name].isup), bool(VPN.search(name)),
                    tuple(a.address for a in records if a.family in (socket.AF_INET, socket.AF_INET6)))
            for name, records in psutil.net_if_addrs().items()]


def resolvers() -> list[str]:
    """Чтение resolv.conf или конфигурации Windows без отправки DNS-запросов."""
    import dns.resolver
    try:
        result = []
        for n in dns.resolver.Resolver().nameservers:
            try:
                result.append(str(ipaddress.ip_address(str(n))))
            except ValueError:
                continue
        return result
    except (OSError, dns.resolver.NoResolverConfiguration):
        return []


def audit(guard: NetworkGuard, route: str = "") -> tuple[list[Adapter], dict[str, str], list[Finding]]:
    """Проверка доступности семейств IP и признаков расхождения с VPN."""
    adapters, dns = interfaces(), resolvers()
    vpn = [a for a in adapters if a.up and a.vpn]
    info = {"VPN": ", ".join(a.name for a in vpn) or "Не распознан", "DNS ОС": ", ".join(dns) or "Неизвестно"}
    findings = []
    if not vpn:
        findings.append(Finding("Info", "Нет активного распознанного VPN. Проверьте используемый маршрут."))
    if vpn and any(ipaddress.ip_address(s).is_global for s in dns if ":" in s or "." in s):
        findings.append(Finding("Warning", "В ОС задан публичный DNS. Проверьте, проходит ли трафик через VPN."))
    info["DNS"] = "Настройки ОС не подтверждают фактический путь DNS-запросов"
    if guard.offline:
        info["Маршрут"] = "Offline · внешний IP не проверялся"
        return adapters, info, findings
    key = guard.route_id("leak_check", route)
    info["Маршрут"] = "Direct" if key == "direct" else "Профиль " + key[:6]
    for version, endpoint in ((4, guard.config.ipv4), (6, guard.config.ipv6)):
        label = f"IPv{version}"
        try:
            ip = ipaddress.ip_address(guard.get(endpoint, "leak_check", key))
            if ip.version != version:
                raise ValueError
            info[label] = str(ip)
            if version == 6 and vpn and key == "direct" and not any(":" in s and not s.startswith("fe80:") for a in vpn for s in a.addresses):
                findings.append(Finding("Warning", "IPv6 доступен без видимого IPv6 на VPN. Проверьте маршрутизацию."))
        except OfflineModeError:
            raise
        except (ValueError, OSError):
            info[label] = "Недоступно"
            findings.append(Finding("Info", f"{label} не удалось проверить через выбранный маршрут"))
    try:
        meta = json.loads(guard.ip_metadata(key,info.get("IPv4","")))
        if isinstance(meta, dict):
            info["ASN / организация / страна"] = f"{meta.get('org', '?')} · {meta.get('country', '?')}"[:160]
    except OfflineModeError:
        raise
    except (ValueError, OSError):
        info["ASN"] = "Недоступно"
    return adapters, info, findings
