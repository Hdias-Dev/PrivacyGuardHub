"""Установка одного выбранного файла каталога после завершения загрузки."""
from __future__ import annotations

import hashlib
import os
import re
import stat
import subprocess
import tarfile
import tempfile
import threading
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable, TYPE_CHECKING

from .downloads import MAX_SIZE
from .models import AppEntry
from .network_guard import NetworkGuard
from .paths import STORAGE, executable
from .task_runner import Token, UserError

if TYPE_CHECKING:
    from .package_selection import Target

_LOCK = threading.Lock()
_NATIVE = {
    ".deb": ("deb","dpkg","--install"),
    ".rpm": ("rpm","rpm","--upgrade"),
    ".pkg.tar.zst": ("arch","pacman","-U","--needed","--noconfirm"),
    ".pkg.tar.xz": ("arch","pacman","-U","--needed","--noconfirm"),
}
_PORTABLE = {"tor":"start-tor-browser","thunderbird":"thunderbird","brave":"brave",
             "age":"age","dnscrypt":"dnscrypt-proxy","mullvad-browser":"start-mullvad-browser"}
_ARCHIVES = (".tar.gz",".tar.xz",".tar.bz2",".zip")


@dataclass(frozen=True)
class Installed:
    """Результат команды или запуска окна установщика."""
    message: str
    launcher: str = ""
    refresh: bool = True


def method(app: AppEntry, name: str, target: Target) -> str:
    """Разрешить только подходящий формат, платформу и архитектуру."""
    if app.kind not in ("desktop_app","cli_tool") or not re.fullmatch(r"[a-z0-9_-]+",app.id):
        raise UserError("Этот тип записи не поддерживает установку")
    lower = name.lower().replace("x86-64","x86_64")
    parts = set(re.split("[^a-z0-9]+",lower.replace("x86_64","amd64")))
    if ((parts & {"aarch64","arm64","winarm64"} and target.arch!="aarch64")
            or (parts & {"x64","amd64"} and target.arch!="x86_64")
            or parts & {"armhf","armv7","armv7l","riscv64","ppc64le","s390x"}):
        raise UserError(f"Файл не подходит для {target.arch}. Выберите сборку своей архитектуры")
    if target.os=="windows":
        if lower.endswith(".exe"):
            return "exe"
        raise UserError("Для запуска в Windows выберите установщик .exe")
    if target.os!="linux":
        raise UserError("Установка доступна в Windows и Linux")
    for suffix,(family,*_) in _NATIVE.items():
        if lower.endswith(suffix):
            if family!=target.family:
                raise UserError("Пакет для другого дистрибутива. Выберите совместимый пакет или AppImage")
            return suffix
    if lower.endswith(".appimage"):
        return "appimage"
    if (app.id in _PORTABLE and lower.endswith(_ARCHIVES) and not
            parts & {"win","win32","windows","win64","macos","darwin","freebsd","android"}):
        return "archive"
    raise UserError("Для этого формата нет автоматической установки. Файл можно установить вручную")


def compatible(app: AppEntry, name: str, target: Target) -> bool:
    """Предварительная фильтрация по имени в списке релизов."""
    try:
        method(app,name,target)
        return True
    except UserError:
        return False


def _tool(name: str) -> str:
    try:
        return executable("/usr/bin/"+name)
    except (ValueError,OSError):
        raise UserError(f"Для установки требуется системная программа {name}") from None


def _check_header(stream: BinaryIO, mode: str, target: Target) -> None:
    data = stream.read(64)
    stream.seek(0)
    if mode=="appimage":
        if not (data.startswith(b"\x7fELF") and data[8:11] in (b"AI\x01",b"AI\x02")):
            raise UserError("Неверный формат AppImage")
        if data[4:6]!=b"\x02\x01" or int.from_bytes(data[18:20],"little")!={"x86_64":62,"aarch64":183}.get(target.arch):
            raise UserError(f"Этот AppImage не подходит для {target.arch}")
    signatures = {".deb":b"!<arch>\n", ".rpm":b"\xed\xab\xee\xdb", "exe":b"MZ",
                  ".pkg.tar.zst":b"\x28\xb5\x2f\xfd",".pkg.tar.xz":b"\xfd7zXZ\x00"}
    if mode=="exe" and data.startswith(b"MZ"):
        offset = int.from_bytes(data[60:64],"little")
        stream.seek(offset)
        header = stream.read(24)
        stream.seek(0)
        if (offset<64 or len(header)!=24 or header[:4]!=b"PE\0\0" or
                int.from_bytes(header[22:24],"little") & 0x2000):
            raise UserError("Файл не является исполняемой программой Windows")
        if int.from_bytes(header[4:6],"little")==0xaa64 and target.arch!="aarch64":
            raise UserError("Для этого EXE требуется Windows ARM64")
    if mode in signatures and not data.startswith(signatures[mode]):
        raise UserError("Содержимое файла не соответствует формату установщика")


def _native(mode: str, path: Path, check: Callable[[],None], token: Token) -> Installed:
    _,manager,*args = _NATIVE[mode]
    command = [_tool("pkexec"),"--disable-internal-agent",_tool(manager),*args,str(path)]
    token.status("Установка · "+manager)
    check()
    # Начатую системную транзакцию нельзя прерывать при отмене загрузки.
    process = subprocess.Popen(command,shell=False,cwd="/",stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    code = process.wait()
    if code in (126,127):
        raise UserError("Система не разрешила установку. Проверьте подтверждение и агент polkit")
    if code:
        raise UserError(f"{manager} завершился с кодом {code}. Проверьте зависимости, подпись и архитектуру пакета")
    return Installed(f"{manager} завершил установку")


def _unpack(source: Path, folder: Path, name: str, check: Callable[[],None]) -> Path:
    """Извлекать обычные файлы в новую папку без ссылок и специальных прав."""
    total = count = 0
    launchers: list[Path] = []

    def store(member: str, size: int, mode: int, stream: BinaryIO) -> None:
        nonlocal total,count
        check()
        relative = Path(member)
        if relative.is_absolute() or ".." in relative.parts or "\\" in member:
            raise UserError("В архиве недопустимый путь")
        total += size
        count += 1
        if size<0 or count>30000 or total>4*1024**3:
            raise UserError("Слишком большой архив для автоматической установки")
        path = folder/relative
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as out:
            while block:=stream.read(1024**2):
                check()
                out.write(block)
        if path.name==name:
            launchers.append(path)
        path.chmod(0o700 if mode & 0o111 or path.name==name else 0o600)

    try:
        if source.suffix.lower()==".zip":
            with zipfile.ZipFile(source) as archive:
                for entry in archive.infolist():
                    if entry.is_dir():
                        continue
                    flags = entry.external_attr>>16
                    if stat.S_IFMT(flags) not in (0,stat.S_IFREG):
                        raise UserError("Архив содержит ссылки или специальные файлы")
                    with archive.open(entry) as zdata:
                        store(entry.filename,entry.file_size,flags,zdata)
        else:
            with tarfile.open(source,mode="r|*") as tar:
                for item in tar:
                    if item.isdir():
                        continue
                    if not item.isreg() or item.issparse():
                        raise UserError("Архив содержит ссылки или специальные файлы")
                    data = tar.extractfile(item)
                    if data is None:
                        raise UserError("Не удалось прочитать файл из архива")
                    with data:
                        store(item.name,item.size,item.mode,data)
    except (tarfile.TarError,zipfile.BadZipFile,EOFError):
        raise UserError("Архив повреждён или не поддерживается") from None
    if len(launchers)!=1:
        raise UserError("Не удалось определить программу в архиве. Установите её вручную")
    return launchers[0]


def _portable(app: AppEntry, mode: str, path: Path, digest: str, check: Callable[[],None]) -> Installed:
    base = STORAGE/"applications"/app.id
    base.mkdir(mode=0o700,parents=True,exist_ok=True)
    release = base/digest
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        folder = Path(tmp)/"build"
        folder.mkdir(mode=0o700)
        if mode=="appimage":
            launcher = folder/(app.id+".AppImage")
            command = [_tool("install"),"-m","700","--",str(path),str(launcher)]
            check()
            if subprocess.run(command,shell=False,timeout=180,check=False).returncode:
                raise UserError("Не удалось установить AppImage в папку пользователя")
        else:
            launcher = _unpack(path,folder,_PORTABLE[app.id],check)
        check()
        if release.exists():
            raise UserError("Эта сборка уже установлена в папке приложений Hub")
        relative = launcher.relative_to(folder)
        folder.rename(release)
    return Installed("Установлено для текущего пользователя",executable(str(release/relative),True))


def install(app: AppEntry, path: Path, digest: str, guard: NetworkGuard, epoch: int,
            token: Token) -> Installed:
    """Сверить файл перед передачей системе. На Linux использовать приватную копию."""
    from .package_selection import Target

    def check() -> None:
        guard.ensure_online(epoch)
        token.check()

    check()
    if not _LOCK.acquire(blocking=False):
        raise UserError("Дождитесь окончания текущей установки")
    try:
        target = Target.current()
        mode = method(app,path.name,target)
        if (not path.is_absolute() or str(path).startswith(("//","\\\\")) or path.is_symlink()
                or not path.is_file() or not 0<path.stat().st_size<=MAX_SIZE):
            raise UserError("Выберите локальный файл установщика")
        path = path.resolve(strict=True)
        if method(app,path.name,target)!=mode:
            raise UserError("Путь установщика изменился")
        token.status("Проверка установщика")
        with tempfile.TemporaryDirectory(prefix="pgh-install-") as directory:
            copy = Path(directory)/path.name
            sha = hashlib.sha256()
            with path.open("rb") as src, (copy.open("xb") if mode!="exe" else open(os.devnull,"wb")) as out:
                _check_header(src,mode,target)
                size = os.fstat(src.fileno()).st_size
                received = 0
                while block:=src.read(1024**2):
                    check()
                    received += len(block)
                    if received>size:
                        raise UserError("Размер файла изменился")
                    sha.update(block)
                    out.write(block)
                    token.progress(received/size)
                if received!=size or sha.hexdigest()!=digest.lower():
                    raise UserError("Файл изменился после проверки SHA-256. Установка остановлена")
                check()
                if mode=="exe":
                    from .windows_installer import launch_exe
                    token.status("Открытие установщика")
                    opened = launch_exe(Path(executable(str(path),True)),check)
                    return Installed("Открыто окно установки" if opened else
                                     "EXE запущен. Появление окна не подтверждено",refresh=False)
            if mode in _NATIVE:
                return _native(mode,copy,check,token)
            return _portable(app,mode,copy,digest.lower(),check)
    finally:
        _LOCK.release()
