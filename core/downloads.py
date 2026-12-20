"""Явное сохранение дистрибутивов без установки и выполнения."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote

from .models import AppEntry
from .network_guard import NetworkGuard
from .task_runner import Token, UserError

REPOSITORIES = {
    "keepassxc":"keepassxreboot/keepassxc", "cryptomator":"cryptomator/cryptomator",
    "age":"FiloSottile/age", "dnscrypt":"DNSCrypt/dnscrypt-proxy", "simplewall":"henrypp/simplewall",
    "exifcleaner":"szTheory/exifcleaner", "mullvad":"mullvad/mullvadvpn-app",
    "bitwarden":"bitwarden/clients",
    "session":"session-foundation/session-desktop", "ivpn":"ivpn/desktop-app",
    "onionshare":"onionshare/onionshare",
    "simplex":"simplex-chat/simplex-chat", "brave":"brave/brave-browser",
}
EXTENSIONS = (".exe",".msi",".zip",".7z",".deb",".rpm",".appimage",".tar.gz",".tar.xz",".tar.bz2",
              ".pkg.tar.zst",".tar.zst",".iso",".img",".ova",".flatpak",".flatpakref",".msix")
MAX_SIZE = 12 * 1024**3


@dataclass(frozen=True)
class Package:
    """Выбранный архив или установщик из карточки каталога."""
    name: str
    url: str
    size: int = 0
    sha256: str = ""


def validate_url(app: AppEntry, url: str, redirect: bool = False) -> None:
    """Проверить также каждый переход к CDN. Не разрешать чужие репозитории."""
    try:
        p = urlsplit(url)
        if (p.scheme!="https" or not p.hostname or p.port not in (443,None) or p.username is not None
                or p.fragment or re.search(r"[\s\\\x00-\x1f\x7f]",url)):
            raise ValueError
        path = unquote(p.path)
        if "\\" in path or ".." in path.split("/") or "%" in path:
            raise ValueError
        repo = REPOSITORIES.get(app.id)
        if p.hostname=="github.com":
            if not repo or not path.startswith("/"+repo+"/releases/download/"):
                raise ValueError
        elif p.hostname in ("release-assets.githubusercontent.com","objects.githubusercontent.com"):
            if not redirect or not repo:
                raise ValueError
        elif app.id=="tor" and p.hostname=="dist.torproject.org":
            if not path.startswith("/torbrowser/"):
                raise ValueError
        elif app.id=="thunderbird" and p.hostname=="archive.mozilla.org":
            if not path.startswith("/pub/thunderbird/releases/"):
                raise ValueError
        elif p.hostname not in app.allowed_domains:
            raise ValueError
    except ValueError:
        raise UserError("Адрес загрузки не принадлежит разрешённому источнику приложения") from None


def manual(app: AppEntry,url: str,checksum: str = "") -> Package:
    """Получить безопасное имя из прямой ссылки."""
    validate_url(app,url)
    name = unquote(urlsplit(url).path.split("/")[-1])
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+ ()._~-]{1,190}",name) or not name.lower().endswith(EXTENSIONS):
        raise UserError("Требуется прямая ссылка на архив, образ или установщик")
    if re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:[ .].*)?",name,re.I):
        raise UserError("Недопустимое имя файла")
    if checksum and not re.fullmatch("[0-9a-fA-F]{64}",checksum):
        raise UserError("SHA-256 должен содержать 64 шестнадцатеричные цифры")
    return Package(name,url,sha256=checksum.lower())


def releases(app: AppEntry,guard: NetworkGuard,route: str) -> list[Package]:
    """Показать опубликованные файлы последнего стабильного релиза."""
    guard.ensure_online()
    repo = REPOSITORIES.get(app.id)
    if not repo:
        raise UserError("Используйте прямую ссылку с официального сайта")
    base = "https://api.github.com/repos/"+repo+"/releases"
    if app.id=="bitwarden":
        recent = json.loads(guard.get(base+"?per_page=20","download",route))
        result = next((release for release in recent if not release.get("draft")
                       and not release.get("prerelease") and
                       re.fullmatch(r"desktop-v\d+\.\d+\.\d+",release.get("tag_name",""))),None)
        if not result:
            raise UserError("В последних релизах нет стабильной настольной версии")
    else:
        result = json.loads(guard.get(base+"/latest","download",route))
    if result.get("draft") or result.get("prerelease"):
        raise UserError("Нет стабильного релиза")
    packages = []
    for asset in result["assets"]:
        if asset.get("state")!="uploaded" or not 0<asset["size"]<=MAX_SIZE:
            continue
        checksum = (asset.get("digest") or "").removeprefix("sha256:")
        try:
            item = manual(app,asset["browser_download_url"],checksum)
        except UserError:
            continue
        if item.name!=asset["name"] or urlsplit(item.url).hostname!="github.com":
            continue
        if re.search(r"(?:macos|darwin|osx|android|ios[-_]|\.symbols\.|\.pdb\.|\.blockmap)",item.name,re.I):
            continue
        packages.append(Package(item.name,item.url,asset["size"],item.sha256))
    if not packages:
        raise UserError("Подходящие файлы релиза не найдены. Проверьте сайт проекта")
    return packages


def save_package(app: AppEntry, package: Package, destination: Path, guard: NetworkGuard,
                 route: str, token: Token) -> str:
    """Ограниченная загрузка с отменой и публикацией без перезаписи."""
    guard.ensure_online()
    expected = manual(app,package.url,package.sha256)
    if (expected.name!=package.name or destination.name!=package.name or not destination.is_absolute()
            or package.size<0 or package.size>MAX_SIZE):
        raise UserError("Проверьте имя и размер файла")
    if destination.exists():
        raise FileExistsError
    token.check()
    url = package.url
    sha = hashlib.sha256()
    received = 0
    deadline = time.monotonic()+3600
    with guard.transport("download",route,timeout=25) as (epoch,client):
        for hop in range(5):
            token.check()
            guard.ensure_online(epoch)
            validate_url(app,url,redirect=hop>0)
            client.cookies.clear()
            with client.stream("GET",url,headers={"Accept-Encoding":"identity"}) as res:
                if res.status_code in (301,302,303,307,308):
                    url = urljoin(url,res.headers.get("location",""))
                    continue
                if res.status_code!=200:
                    raise UserError(f"Сервер загрузки ответил HTTP {res.status_code}")
                mime = res.headers.get("content-type","").split(";")[0].strip().lower()
                if mime.startswith("text/") or mime in ("application/json","application/xhtml+xml"):
                    raise UserError("Вместо установщика получен текст или страница")
                length = int(res.headers.get("content-length","0"))
                if length<0 or length>MAX_SIZE or (length and package.size and length!=package.size):
                    raise UserError("Размер не соответствует данным релиза")
                total = package.size or length
                fd,name = tempfile.mkstemp(dir=destination.parent,prefix=".pgh-",suffix=".part")
                try:
                    with os.fdopen(fd,"wb") as stream:
                        for chunk in res.iter_raw(chunk_size=256*1024):
                            guard.ensure_online(epoch)
                            token.check()
                            if time.monotonic()>deadline:
                                raise TimeoutError
                            if not received and chunk.lstrip().lower().startswith((b"<!doctype html",b"<html")):
                                raise UserError("Сервер вернул HTML вместо пакета")
                            received += len(chunk)
                            if received>(total or MAX_SIZE):
                                raise UserError("Превышен допустимый размер файла")
                            sha.update(chunk)
                            stream.write(chunk)
                            if total:
                                token.progress(received/total)
                        stream.flush()
                        os.fsync(stream.fileno())
                    if not received or (total and received!=total):
                        raise UserError("Загрузка прервана или получен пустой файл")
                    if expected.sha256 and sha.hexdigest()!=expected.sha256:
                        raise UserError("SHA-256 не совпадает. Файл отклонён")
                    if os.name=="nt" and destination.suffix.lower()==".exe":
                        # Сохранить метку интернет-зоны для Windows Shell.
                        with open(name+":Zone.Identifier","w",encoding="ascii",newline="") as zone:
                            zone.write("[ZoneTransfer]\r\nZoneId=3\r\n")
                    token.check()
                    with guard.lock:
                        guard.ensure_online(epoch)
                        os.link(name,destination)
                    return sha.hexdigest()
                finally:
                    Path(name).unlink(missing_ok=True)
    raise UserError("Слишком много перенаправлений")
