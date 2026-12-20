"""Проверка URL без загрузки страницы. Для TLS выполняется только handshake."""
import base64
import ipaddress
import re
import socket
import ssl
import time
import unicodedata
from urllib.parse import urlsplit, unquote
from typing import Any
from .network_guard import NetworkGuard
from .task_runner import UserError


def analyze(url: str) -> tuple[str, int, list[str]]:
    """Выделить индикаторы риска без DNS-запросов."""
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or re.search(r"[\s\\\x00-\x1f]", url) or u.port == 0:
        raise UserError("Введите полный URL с http:// или https://")
    host = u.hostname.encode("idna").decode()
    flags = []
    if u.scheme == "http":
        flags.append("HTTP без шифрования")
    if "@" in u.netloc:
        flags.append("Символ @ скрывает настоящий адрес назначения")
    if "xn--" in host:
        flags.append("IDN / Punycode. Проверьте написание домена")
    try:
        decoded = host.encode().decode("idna")
    except UnicodeError:
        decoded = u.hostname
    for label in decoded.split("."):
        if len({unicodedata.name(ch, "").split(" ")[0] for ch in label if ch.isalpha()}) > 1:
            flags.append("Смешанные алфавиты. Возможны гомоглифы")
            break
    try:
        ipaddress.ip_address(host)
        flags.append("IP вместо доменного имени")
    except ValueError:
        if host.count(".") >= 4:
            flags.append("Много уровней поддоменов")
        if not re.fullmatch(r"[a-z0-9._-]+", host):
            raise UserError("Неверное имя хоста")
    if re.search(r"verify|password|login|account|wallet|urgent|подтверд", unquote(url), re.I):
        flags.append("Есть слова, часто встречающиеся в фишинге")
    return host, u.port or 443, flags


def _via_https(sock: ssl.SSLSocket, proxy: Any, host: str, port: int, ctx: ssl.SSLContext) -> ssl.SSLObject:
    target = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    auth = ""
    if proxy.username is not None:
        creds = unquote(proxy.username) + ":" + unquote(proxy.password or "")
        auth = "Proxy-Authorization: Basic " + base64.b64encode(creds.encode()).decode() + "\r\n"
    sock.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n{auth}\r\n".encode("ascii"))
    deadline = time.monotonic()+12
    header = bytearray()
    while not header.endswith(b"\r\n\r\n"):
        if time.monotonic()>deadline:
            raise TimeoutError
        b = sock.recv(1)
        if not b or len(header) > 16384:
            raise UserError("Ошибка HTTPS-прокси")
        header.extend(b)
    if header.split()[1:2] != [b"200"]:
        raise UserError("Прокси отклонил CONNECT")
    inp, out = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = ctx.wrap_bio(inp, out, server_hostname=host)
    while True:
        try:
            if time.monotonic()>deadline:
                raise TimeoutError
            tls.do_handshake()
            sock.sendall(out.read())
            return tls
        except ssl.SSLWantReadError:
            sock.sendall(out.read())
            data = sock.recv(16384)
            if not data:
                raise UserError("TLS-соединение закрыто")
            inp.write(data)


def audit(url: str, guard: NetworkGuard, route: str = "") -> dict[str, str]:
    """TLS с проверкой доверия, имени и срока сертификата."""
    guard.ensure_online()
    host, port, _ = analyze(url)
    if not url.lower().startswith("https://") or "@" in urlsplit(url).netloc:
        raise UserError("Для TLS укажите HTTPS без логина")
    with guard.route("url_tls", route) as (epoch, proxy):
        p = urlsplit(proxy)
        ctx = ssl.create_default_context()
        raw = None
        try:
            guard.ensure_online(epoch)
            if proxy and p.scheme != "https":
                import socks
                raw = socks.socksocket(socket.AF_INET6 if ":" in (p.hostname or "") else socket.AF_INET)
                raw.set_proxy(socks.HTTP if p.scheme == "http" else socks.SOCKS5, p.hostname, p.port,
                              rdns=True, username=unquote(p.username or ""), password=unquote(p.password or ""))
                raw.settimeout(7)
                raw.connect((host, port))
            else:
                raw = socket.create_connection((p.hostname, p.port) if proxy else (host, port), timeout=7)
            guard.ensure_online(epoch)
            outer = ctx.wrap_socket(raw, server_hostname=p.hostname if p.scheme == "https" else host)
            with guard.track(outer, epoch):
                tls = _via_https(outer, p, host, port, ctx) if p.scheme == "https" else outer
                guard.ensure_online(epoch)
                cert = tls.getpeercert() or {}
                days = int((ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) // 86400)
                version = tls.version() or "?"
                return {"TLS": version, "Шифр": (tls.cipher() or ("?",))[0],
                        "Issuer": str(cert.get("issuer")), "Subject": str(cert.get("subject")),
                        "SAN": str(cert.get("subjectAltName")), "С": cert["notBefore"], "До": cert["notAfter"],
                        "Осталось дней": str(days), "Предупреждения": " ".join(
                            x for x in ("Скоро истекает" if days < 14 else "",
                                        "Слабый TLS" if version in ("TLSv1", "TLSv1.1") else "") if x) or "—"}
        except ssl.SSLCertVerificationError:
            raise UserError("Сертификат не прошёл проверку имени, доверия или срока") from None
        except OSError:
            raise UserError("Ошибка TLS, DNS или подключения к прокси") from None
        finally:
            if raw is not None:
                raw.close()
