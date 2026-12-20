"""Строгий импорт одного профиля и построение конфигурации в памяти."""
import base64
import ipaddress
import re
import secrets
import uuid
from typing import Any
from urllib.parse import parse_qs, urlsplit, unquote
from .tunnel_models import TunnelProfile
from .task_runner import UserError

KEYS = set("encryption flow type security sni fp alpn pbk sid spx pcs vcn path host serviceName authority mode allowInsecure".split())


def _check(condition: bool) -> None:
    if not condition:
        raise UserError("Некорректная ссылка или несовместимые параметры транспорта")


def parse_profile(uri: str, key: str = "") -> TunnelProfile:
    """Принимает только явно поддерживаемые схемы, порты и параметры."""
    _check(len(uri) <= 8192 and not re.search(r"[\s\\]|%(?![0-9A-Fa-f]{2})", uri))
    try:
        u = urlsplit(uri)
        port = u.port
        host = u.hostname or ""
        _check(bool(host and port and 1 <= port <= 65535))
        if ":" in host:
            ipaddress.IPv6Address(host)
        else:
            _check(len(host) <= 253 and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s)
                   for s in host.encode("idna").decode().split(".")))
        _check(u.path in ("", "/") and u.netloc.count("@") <= 1)
        _check(not re.search(r"[\x00-\x1f\x7f]", unquote(uri, errors="strict")))
        params: dict[str, str] = {}
        warnings = []
        if u.scheme == "vless":
            _check(u.password is None and str(uuid.UUID(u.username or "")) == (u.username or "").lower())
            q = parse_qs(u.query, keep_blank_values=True, strict_parsing=True, max_num_fields=24)
            _check(set(q) <= KEYS and all(len(v) == 1 for v in q.values()))
            params = {k: v[0] for k, v in q.items()}
            if params.pop("allowInsecure", None) is not None:
                warnings.append("allowInsecure проигнорирован. Проверка сертификата обязательна.")
            net, sec = params.get("type", "tcp"), params.get("security", "none")
            _check(net in ("tcp", "ws", "grpc", "xhttp") and sec in ("none", "tls", "reality"))
            _check(params.get("flow", "") in ("", "xtls-rprx-vision"))
            _check(not params.get("flow") or (net == "tcp" and sec != "none"))
            _check(params.get("mode", "auto") in ("auto", "packet-up", "stream-up", "stream-one"))
            _check(not ({"pcs", "vcn"} & params.keys()) or sec == "tls")
            _check(not ({"pbk", "sid", "spx"} & params.keys()) or sec == "reality")
            if sec == "none":
                warnings.append("Внешний транспорт без TLS/REALITY.")
            if sec == "reality":
                pbk = params.get("pbk", "")
                _check(net != "ws" and bool(params.get("sni")) and bool(re.fullmatch(r"[\w-]{43}", pbk, re.ASCII)))
                _check(len(base64.urlsafe_b64decode(pbk + "=")) == 32)
                _check(bool(re.fullmatch(r"(?:[a-fA-F0-9]{2}){0,8}", params.get("sid", ""))))
        else:
            _check(u.scheme in ("http", "https", "socks5", "socks5h") and not u.query)
            if u.scheme == "http":
                warnings.append("Соединение с HTTP-прокси не шифруется.")
            if u.scheme == "socks5":
                warnings.append("SOCKS5 без h допускает локальный DNS.")
        return TunnelProfile(key or secrets.token_hex(8), uri, u.scheme, host, int(port or 0), params, tuple(warnings))
    except UserError:
        raise
    except (ValueError, UnicodeError):
        raise UserError("Проверьте адрес, UUID и порт") from None


def build_xray_config(profile: TunnelProfile, listen_port: int) -> dict[str, Any]:
    """Только loopback, один outbound и никакого файла с секретами."""
    _check(profile.scheme == "vless" and 1 <= listen_port <= 65535)
    p = profile.params
    net, sec = p.get("type", "tcp"), p.get("security", "none")
    stream: dict[str, Any] = {"network": net, "security": sec}
    if sec != "none":
        settings: dict[str, Any] = {"serverName": p.get("sni") or profile.host}
        if "fp" in p or sec == "reality":
            settings["fingerprint"] = p.get("fp") or "chrome"
        if sec == "reality":
            settings.update(publicKey=p["pbk"], shortId=p.get("sid", ""), spiderX=p.get("spx", "/"))
        else:
            if p.get("alpn"):
                settings["alpn"] = p["alpn"].split(",")
            for key, name in (("pcs", "pinnedPeerCertSha256"), ("vcn", "verifyPeerCertByName")):
                if p.get(key):
                    settings[name] = p[key]
        stream[sec + "Settings"] = settings
    if net != "tcp":
        fields = {"ws": ("path", "host"), "grpc": ("serviceName", "authority"),
                  "xhttp": ("path", "host", "mode")}[net]
        stream[net + "Settings"] = {k: p[k] for k in fields if k in p}
    user = {"id": urlsplit(profile.uri).username, "encryption": p.get("encryption", "none"), "flow": p.get("flow", "")}
    server = {"address": profile.host, "port": profile.port, "users": [user]}
    return {"log": {"loglevel": "none"},
            "inbounds": [{"listen": "127.0.0.1", "port": listen_port, "protocol": "socks",
                          "settings": {"auth": "noauth", "udp": False}}],
            "outbounds": [{"protocol": "vless", "settings": {"vnext": [server]}, "streamSettings": stream}]}
