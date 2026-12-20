"""Read-only аудит локальных сокетов."""
import ipaddress
import socket
import subprocess
from .models import Finding
from .task_runner import checkpoint
from .paths import WINDOWS, locate

RISK = {21: "FTP", 23: "Telnet", 137: "NetBIOS", 138: "NetBIOS", 139: "NetBIOS",
        445: "SMB", 3389: "RDP", 5900: "VNC", 6379: "Redis"}


def severity(host: str, port: int) -> str:
    """Оценивает привязку, а не доступность извне."""
    addr = ipaddress.ip_address(host.split("%")[0])
    if addr.is_loopback:
        return "OK"
    if port in RISK:
        return "Critical" if addr.is_unspecified else "Warning"
    return "Info"


def firewall() -> str:
    """Статус доступной системной утилиты без повышения прав."""
    commands = [("netsh", "advfirewall", "show", "allprofiles", "state")] if WINDOWS else [
        ("ufw", "status"), ("firewall-cmd", "--state"), ("systemctl", "is-active", "nftables")]
    for name, *args in commands:
        exe = locate(name)
        if exe:
            try:
                res = subprocess.run([exe, *args], shell=False, timeout=4, capture_output=True,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if not res.returncode and res.stdout:
                    return name + " · " + " ".join(res.stdout.decode("oem" if WINDOWS else "utf-8", "replace").split())[:230]
            except (OSError, subprocess.TimeoutExpired):
                continue
    return "Unknown — нужны права или поддерживаемая утилита"


def audit() -> tuple[list[tuple], list[tuple], str, list[Finding]]:
    """Разделить TCP LISTEN, привязанные UDP и активные соединения."""
    import psutil
    active, listeners, findings = [], [], []
    names = {}
    try:
        connections = psutil.net_connections(kind="inet")
    except (psutil.AccessDenied, PermissionError):
        return [], [], firewall(), [Finding("Warning", "Нет доступа к таблице соединений", 2)]
    for c in connections:
        checkpoint()
        if not c.laddr:
            continue
        if c.pid not in names:
            try:
                names[c.pid] = psutil.Process(c.pid).name() if c.pid else "?"
            except psutil.Error:
                names[c.pid] = "Нет доступа"
        proto = "TCP" if c.type == socket.SOCK_STREAM else "UDP"
        listening = c.status == psutil.CONN_LISTEN or (proto == "UDP" and not c.raddr)
        ip, port = c.laddr[:2]
        risk = severity(ip, port) if listening else "Info"
        row = (proto, ip, port, f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else "—",
               c.status, c.pid or "—", names[c.pid], risk)
        (listeners if listening else active).append(row)
        if risk in ("Critical", "Warning"):
            findings.append(Finding(risk, f"Проверьте доступ к {RISK[port]} на {proto}/{port} и правила firewall", 2))
    return active, listeners, firewall(), list(dict.fromkeys(findings))
