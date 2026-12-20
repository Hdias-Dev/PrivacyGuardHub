"""Подбор стабильного пакета для текущей системы без выполнения кода издателя."""
from __future__ import annotations

import json
import platform
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from .downloads import Package, REPOSITORIES, manual, releases, save_package
from .models import AppEntry
from .network_guard import NetworkGuard
from .task_runner import Token, UserError

SOURCES = {**REPOSITORIES, "tor":"Tor Project", "thunderbird":"Mozilla"}
DESTINATION = Path.home() / "Downloads" / "PrivacyGuard Hub"


@dataclass(frozen=True)
class Target:
    """Система, архитектура и семейство пакетов Linux."""
    os: str
    arch: str
    family: str = ""

    @classmethod
    def current(cls) -> Target:
        """Уточнить дистрибутив по локальному os-release."""
        system = platform.system().lower()
        family = ""
        if system == "linux":
            try:
                info = platform.freedesktop_os_release()
                ids = {info.get("ID",""), *info.get("ID_LIKE","").split()}
                if ids & {"debian","ubuntu"}:
                    family = "deb"
                elif ids & {"arch","manjaro","endeavouros"}:
                    family = "arch"
                elif ids & {"fedora","rhel","centos"}:
                    family = "rpm"
            except OSError:
                family = ""
        machine = platform.machine().lower()
        return cls(system,{"amd64":"x86_64","arm64":"aarch64"}.get(machine,machine),family)


@dataclass(frozen=True)
class Selection:
    """Если совпадение неоднозначно, сохранить список для ручного выбора."""
    items: list[Package]
    file: Path | None = None
    sha256: str = ""
    verified: bool = False
    downloaded: bool = False


def choose(items: list[Package], target: Target) -> Package | None:
    """Выбрать единственный лучший вариант с явной архитектурой."""
    if target.arch not in ("x86_64","aarch64") or target.os not in ("windows","linux"):
        return None
    native = [".pkg.tar.zst",".pkg.tar.xz"] if target.family=="arch" else (
        ["."+target.family] if target.family else [])
    formats = ([".msi",".exe",".zip"] if target.os == "windows" else
               native +
               [".appimage",".tar.xz",".tar.gz",".tar.bz2",".zip"])
    matches: list[tuple[int,Package]] = []
    for item in items:
        name = item.name.lower().replace("x86_64","x64").replace("x86-64","x64")
        parts = set(re.split("[^a-z0-9]+",name))
        if re.search(r"(?:^|[^a-z0-9])(?:alpha|beta|rc|nightly|preview)\d*(?:[^a-z0-9]|$)",name):
            continue
        if parts & {"beta","nightly","alpha","debug","test","symbols","sdk","src","source",
                    "mac","darwin","android","osx","macos","bsd","freebsd","openbsd","i386",
                    "i686","ia32","x86","armv7","armhf","portableapps","cli","pdb","delta",
                    "web","stub","webinstaller","standalone32","musl","unsigned","server"}:
            continue
        win = name.endswith((".exe",".msi")) or bool(parts & {"win","win64","windows"})
        linux = name.endswith((".appimage",".deb",".rpm",".pkg.tar.zst",".pkg.tar.xz")) or "linux" in parts
        if win == linux or (target.os=="windows") != win:
            continue
        arm = bool(parts & {"arm64","aarch64","winarm64"})
        x64 = bool(parts & {"amd64","x64","win64"})
        if arm == x64 or (target.arch=="aarch64") != arm:
            continue
        for rank,ext in enumerate(formats):
            if name.endswith(ext):
                matches.append((rank,item))
                break
    if not matches:
        return None
    best = min(r for r,_ in matches)
    winners = [p for r,p in matches if r==best]
    return winners[0] if len(winners)==1 else None


def lookup(app: AppEntry, target: Target, guard: NetworkGuard, route: str) -> list[Package]:
    """Принять только известную структуру манифеста и адрес издателя."""
    guard.ensure_online()
    if app.id in REPOSITORIES:
        return releases(app,guard,route)
    if target.os not in ("linux","windows") or target.arch not in ("x86_64","aarch64"):
        return []
    if app.id == "tor":
        key = target.os+"-"+target.arch
        if key == "windows-aarch64":
            return []
        manifest = "https://aus1.torproject.org/torbrowser/update_3/release/download-"+key+".json"
        data = json.loads(guard.get(manifest,"download",route))
        version = data["version"]
        if not re.fullmatch(r"\d+(?:\.\d+){1,3}",version):
            return []
        suffix = "-portable-"+version+".exe" if target.os=="windows" else "-"+version+".tar.xz"
        url = f"https://dist.torproject.org/torbrowser/{version}/tor-browser-{key}{suffix}"
        return [manual(app,url)] if data["binary"] == url else []
    if app.id == "thunderbird":
        index = "https://product-details.mozilla.org/1.0/thunderbird_versions.json"
        version = json.loads(guard.get(index,"download",route))["LATEST_THUNDERBIRD_VERSION"]
        if not re.fullmatch(r"\d+(?:\.\d+){1,3}",version):
            return []
        base = f"https://archive.mozilla.org/pub/thunderbird/releases/{version}/"
        checksums = guard.get(base+"SHA256SUMS","download",route)
        folder = ("win64" if target.arch=="x86_64" else "win64-aarch64") if target.os=="windows" else "linux-"+target.arch
        filename = f"Thunderbird Setup {version}.exe" if target.os=="windows" else f"thunderbird-{version}.tar.xz"
        path = f"{folder}/ru/{filename}"
        for line in checksums.splitlines():
            if line[64:]== "  "+path:
                return [manual(app,base+quote(path),line[:64])]
    return []


def automatic(app: AppEntry, guard: NetworkGuard, route: str, token: Token,
              directory: Path = DESTINATION, *, installing: bool = False) -> Selection:
    """Найти и скачать по явному запросу на одной сетевой сессии Hub."""
    guard.ensure_online()
    epoch = guard.epoch
    token.check()
    target = Target.current()
    token.status("Проверка релиза · "+app.name)
    items = lookup(app,target,guard,route)
    guard.ensure_online(epoch)
    token.check()
    eligible = items
    if installing:
        from .installer import compatible
        eligible = [pkg for pkg in items if compatible(app,pkg.name,target)]
    selected = (eligible[0] if app.id in {"tor","thunderbird"} and len(eligible)==1
                else choose(eligible,target))
    if not selected:
        return Selection(items)
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    file = directory/selected.name
    if file.exists():
        if installing and selected.sha256 and file.is_file() and not file.is_symlink():
            # install() сверяет содержимое с хешем релиза до передачи системе.
            return Selection(items,file,selected.sha256,True)
        raise UserError("Файл уже существует. Выберите его на карточке приложения или укажите другую папку")
    guard.ensure_online(epoch)
    token.check()
    token.status("Скачивание · "+app.name)
    digest = save_package(app,selected,file,guard,route,token)
    return Selection(items,file,digest,bool(selected.sha256),downloaded=True)
