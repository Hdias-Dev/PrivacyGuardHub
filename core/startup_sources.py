"""Локальная инвентаризация автозагрузки. Обнаруженные команды никогда не выполняются."""
from __future__ import annotations

import configparser
import hashlib
import json
import ntpath
import os
import re
import shlex
import stat
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator

from .paths import HOME, WINDOWS, executable
from .task_runner import checkpoint

LIMIT = 2 * 1024 * 1024
LINUX_RULES = {
    "/usr/bin/nextcloud": ("Nextcloud", ("", "--background")),
    "/usr/bin/keepassxc": ("KeePassXC", ("", "--minimized")),
    "/usr/bin/telegram-desktop": ("Telegram Desktop", ("", "-startintray")),
    "/usr/bin/steam": ("Steam", ("", "-silent")),
    "/usr/bin/discord": ("Discord", ("", "--start-minimized")),
    "/usr/bin/signal-desktop": ("Signal", ("", "--start-in-tray")),
    "/usr/bin/nm-applet": ("NetworkManager", ("", "--indicator")),
    "/usr/bin/blueman-applet": ("Blueman", ("",)),
    "/usr/bin/flameshot": ("Flameshot", ("",)),
}
WINDOWS_RULES = {
    r"Microsoft OneDrive\OneDrive.exe": ("OneDrive", ("", "/background")),
    r"Steam\steam.exe": ("Steam", ("", "-silent")),
    r"Nextcloud\nextcloud.exe": ("Nextcloud", ("", "--background")),
    r"KeePassXC\KeePassXC.exe": ("KeePassXC", ("", "--minimized")),
    r"Dropbox\Client\Dropbox.exe": ("Dropbox", ("", "/systemstartup")),
}


def digest(text: str) -> str:
    """Отпечаток регистрации без записи аргументов в журнал."""
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def clean(text: str) -> str:
    """Убрать управляющие символы при отображении внешних данных."""
    return "".join(ch if ch.isprintable() else " " for ch in text)[:1024]


@dataclass(frozen=True)
class Entry:
    """Описание зарегистрированной команды без её аргументов."""
    source: str
    name: str
    location: str
    target: str
    fingerprint: str
    known: str = ""
    last_run: str = ""

    @property
    def key(self) -> str:
        """Постоянный идентификатор места регистрации."""
        return digest(self.source + "\0" + self.location)


@dataclass
class Inventory:
    """При неполной проверке сохраняются старые данные недоступного источника."""
    rows: dict[str, Entry] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)

    def collect(self, name: str, reader: Callable[[], Iterable[Entry]]) -> None:
        """Изолировать ошибки доступа отдельных механизмов."""
        checkpoint()
        try:
            for entry in reader():
                checkpoint()
                self.rows[entry.key] = entry
            self.checked.append(name)
        except (OSError, ValueError, KeyError, TypeError, configparser.Error, subprocess.SubprocessError):
            self.failures.append(name)


def read_file(path: Path) -> bytes:
    """Ограниченное чтение обычного файла, без чтения устройств и FIFO."""
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("Необычный тип файла")
    with path.open("rb") as file:
        data = file.read(LIMIT+1)
    if len(data)>LIMIT:
        raise ValueError("Слишком большой файл")
    return data


def files(folder: Path) -> list[Path]:
    """Отсутствующая папка является пустым источником."""
    try:
        return sorted(folder.iterdir())
    except FileNotFoundError:
        return []


def linux_known(path: str, args: str) -> str:
    """Только точные системные пути, ожидаемые аргументы и защищённый файл."""
    rule = LINUX_RULES.get(path)
    if not rule or args not in rule[1]:
        return ""
    try:
        file = Path(path)
        st = file.lstat()
        if (file.resolve() == file and stat.S_ISREG(st.st_mode) and st.st_uid==0
                and not st.st_mode & 0o022 and os.access(file,os.X_OK)):
            return rule[0]
    except OSError:
        return ""
    return ""


def linux_entry(source: str, name: str, location: str, cmd: str, content: str,
                allow: bool = False, last_run: str = "") -> Entry:
    """Показывать путь первого токена. Не раскрывать параметры скриптов."""
    try:
        parts = shlex.split(cmd)
    except ValueError:
        parts = []
    first = parts[0] if parts else ""
    target = first if re.fullmatch(r"[/\w .+@%-]+", first) and not first.startswith("-") else "Не определено"
    if "/" not in target and target!="Не определено":
        target += " (имя команды)"
    tail = cmd[len(first):].strip()
    known = linux_known(first,tail) if allow and cmd.startswith(first) else ""
    return Entry(source,clean(name),clean(location),clean(target),digest(content),known,last_run)


def desktops(folders: list[Path]) -> Iterator[Entry]:
    """XDG с учётом приоритета пользовательской записи и Hidden."""
    seen: set[str] = set()
    partial = False
    for folder in folders:
        try:
            candidates = files(folder)
        except OSError:
            partial = True
            continue
        for path in candidates:
            if path.suffix!=".desktop" or path.name in seen:
                continue
            seen.add(path.name)
            try:
                text = read_file(path).decode("utf-8-sig", "replace")
                parser = configparser.ConfigParser(interpolation=None,strict=False,delimiters=("=",))
                parser.read_string(text)
                section = parser["Desktop Entry"]
                if section.get("Hidden","").lower()=="true" or section.get("X-GNOME-Autostart-enabled","").lower()=="false":
                    continue
                if section.get("Type","Application")!="Application":
                    continue
                cmd = section.get("Exec","")
                safe = ("Path" not in section and section.get("DBusActivatable","false").lower()=="false"
                        and section.get("Terminal","false").lower()=="false")
                yield linux_entry("XDG",section.get("Name") or path.stem,str(path),cmd,text,safe)
            except (OSError,ValueError,KeyError,configparser.Error):
                partial = True
    if partial:
        raise OSError("XDG")


def lines(source: str, path: str, text: str, system_cron: bool = False) -> Iterator[Entry]:
    """Разобрать прямые exec-once и @reboot без подстановки переменных."""
    number = 0
    for line in text.splitlines():
        if source=="Hyprland":
            match = re.match(r"^\s*exec-once\s*=\s*(.+)",line)
        else:
            match = re.match(r"^\s*@reboot\s+" + (r"\S+\s+" if system_cron else "") + r"(.+)",line)
        if match:
            number += 1
            yield linux_entry(source,source+" · "+str(number),f"{path} · {number}",match[1],line)


def cron() -> Iterator[Entry]:
    """Проверить системный cron и доступный пользователю crontab."""
    for p in [Path("/etc/crontab"),*files(Path("/etc/cron.d"))]:
        if p.is_file() and not p.name.startswith("."):
            yield from lines("cron",str(p),read_file(p).decode(errors="replace"),True)
    if Path("/usr/bin/crontab").is_file():
        res = subprocess.run([executable("/usr/bin/crontab"),"-l"], shell=False,capture_output=True,
                             env={**os.environ,"LC_ALL":"C"},timeout=5)
        if res.returncode and b"no crontab" not in res.stderr.lower():
            raise OSError("crontab")
        yield from lines("cron","crontab пользователя",res.stdout.decode(errors="replace"))


def units(source: str, roots: list[Path], user: bool) -> Iterator[Entry]:
    """Ссылки .wants/.requires, доступные определения служб и таймеров."""
    links = {}
    for root in roots:
        for folder in files(root):
            if folder.suffix not in (".wants",".requires") or not folder.is_dir():
                continue
            for link in files(folder):
                if link.suffix in (".service",".timer") and link.is_symlink():
                    links.setdefault((folder.name,link.name),link)
    stamps = {}
    names = sorted({p.name for p in links.values() if p.suffix==".service" and
                    re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@:-]*",p.name)})
    if names and len(names)<512 and Path("/usr/bin/systemctl").is_file():
        try:
            result = subprocess.run([executable("/usr/bin/systemctl"),*(["--user"] if user else []),
                      "--no-pager","show","--property=Id,ExecMainStartTimestamp","--",*names],
                      shell=False,capture_output=True,timeout=4,env={**os.environ,"LC_ALL":"C","TZ":"UTC"})
            for block in result.stdout.decode(errors="replace").split("\n\n"):
                values = dict(l.split("=",1) for l in block.splitlines() if "=" in l)
                if values.get("Id"):
                    stamp = values.get("ExecMainStartTimestamp","")
                    parsed = re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC",stamp)
                    stamps[values["Id"]] = parsed[1]+"Z" if parsed else stamp
        except (OSError,subprocess.TimeoutExpired):
            stamps.clear()
    partial = False
    for (_,name), link in links.items():
        checkpoint()
        try:
            path = next((base/name for base in roots if (base/name).exists()),link)
            if path.resolve()==Path("/dev/null"):
                continue
            chunks = [str(link.readlink()),str(path.resolve())]
            if path.exists():
                chunks.append(read_file(path).decode(errors="replace"))
            for base in reversed(roots):
                for extra in files(base/(name+".d")):
                    if extra.suffix==".conf" and extra.resolve()!=Path("/dev/null"):
                        chunks.append(read_file(extra).decode(errors="replace"))
            content = "\n".join(chunks)
            commands = re.findall(r"(?m)^\s*ExecStart\s*=\s*([^\n]*)",content)
            cmd = commands[-1].lstrip("-+!:@") if commands else ""
            entry = linux_entry(source,name,str(link),cmd,content,last_run=clean(stamps.get(name,"")))
            if not cmd:
                entry = Entry(source,name,str(link),str(path.resolve()),entry.fingerprint)
            yield entry
        except (OSError,RuntimeError,ValueError):
            partial = True
    if partial:
        raise OSError("systemd")


def linux_inventory() -> Inventory:
    """Собрать локальные регистрации стандартных подсистем Linux."""
    inv = Inventory()
    cfg = Path(os.environ.get("XDG_CONFIG_HOME") or HOME/".config")
    roots = [cfg,*[Path(d) for d in (os.getenv("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if d.startswith("/")]]
    inv.collect("XDG",lambda:desktops([r/"autostart" for r in roots]))
    def hypr() -> Iterator[Entry]:
        for p in files(cfg/"hypr"):
            if p.suffix==".conf":
                yield from lines("Hyprland",str(p),read_file(p).decode(errors="replace"))
    inv.collect("Hyprland",hypr)
    inv.collect("cron",cron)
    for name,user,dirs in [
        ("systemd · система",False,[Path("/etc/systemd/system"),Path("/run/systemd/system"),Path("/usr/lib/systemd/system")]),
        ("systemd · пользователь",True,[cfg/"systemd/user",Path("/etc/systemd/user"),HOME/".local/share/systemd/user",
                                       Path("/usr/lib/systemd/user")])]:
        inv.collect(name,lambda:units(name,dirs,user))
    return inv


def windows_entry(source: str, name: str, location: str, command: str, content: str,
                  last: str = "", allow: bool = False) -> Entry:
    """Сравнивать только буквальные пути программ и известные варианты аргументов."""
    match = re.fullmatch(r'\s*(?:"([^"]+)"|([^\s"]+))(?:\s+(.*))?\s*',command,re.S)
    path, known = "Не определено", ""
    if match:
        candidate = ntpath.expandvars(match[1] or match[2])
        if re.fullmatch(r'(?i)(?:[a-z]:\\[^"\r\n]*|[\w.-]+)\.(?:exe|com|bat|cmd|ps1|vbs|js|lnk)',candidate):
            path = candidate
        if allow and WINDOWS:
            for var in ("ProgramFiles","ProgramFiles(x86)"):
                base = os.getenv(var)
                if not base or not re.match(r"^[A-Za-z]:\\",base):
                    continue
                for rel,(title,arguments) in WINDOWS_RULES.items():
                    if path.casefold()==ntpath.join(base,rel).casefold() and (match[3] or "").strip() in arguments:
                        file = Path(path)
                        if file.is_file() and file.resolve()==file:
                            known = title
    return Entry(source,clean(name),clean(location),clean(path),digest(content),known,clean(last))


def registry() -> Iterator[Entry]:
    """Прочитать Run и RunOnce в доступных представлениях локального реестра."""
    import winreg
    incomplete = False
    for root,label in ((winreg.HKEY_CURRENT_USER,"HKCU"),(winreg.HKEY_LOCAL_MACHINE,"HKLM")):
        for folder in ("Run","RunOnce"):
            for view in (winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
                if label=="HKCU" and view==winreg.KEY_WOW64_32KEY:
                    continue
                suffix = " (32)" if view==winreg.KEY_WOW64_32KEY else ""
                branch = "Software\\Microsoft\\Windows\\CurrentVersion\\"+folder
                try:
                    with winreg.OpenKey(root,branch,0,winreg.KEY_READ|view) as key:
                        for i in range(winreg.QueryInfoKey(key)[1]):
                            name,command,kind = winreg.EnumValue(key,i)
                            if kind in (winreg.REG_SZ,winreg.REG_EXPAND_SZ):
                                location = label+suffix+"\\"+branch+"\\"+name
                                yield windows_entry("Реестр",name,location,command,str(kind)+command,allow=True)
                except FileNotFoundError:
                    continue
                except OSError:
                    incomplete = True
    if incomplete:
        raise PermissionError


TASK_QUERY = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$svc=New-Object -ComObject 'Schedule.Service'
$svc.Connect()
$script:partial=$false
function Read-TaskFolder($folder) {
    try {
        foreach ($task in $folder.GetTasks(1)) {
            try {
                if (-not $task.Enabled) {continue}
                $def=$task.Definition
                $boot=$false
                foreach ($trigger in $def.Triggers) {
                    if ($trigger.Enabled -and $trigger.Type -in 8,9) {$boot=$true}
                }
                if (-not $boot) {continue}
                $when=''
                if ($task.LastRunTime.Year -gt 2000) {$when=$task.LastRunTime.ToUniversalTime().ToString('yyyy-MM-dd HH:mm:ssZ')}
                $hash=[Security.Cryptography.SHA256]::Create()
                try {$fp=[BitConverter]::ToString($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($task.Xml)))}
                finally {$hash.Dispose()}
                $i=0
                foreach ($act in $def.Actions) {
                    $i++
                    $exe=if ($act.Type -eq 0) {[string]$act.Path} else {''}
                    [pscustomobject]@{task=$task.Path;name=$task.Name;index=$i;exe=$exe;fp=$fp;last=$when} | ConvertTo-Json -Compress
                }
            } catch {$script:partial=$true}
        }
        foreach ($child in $folder.GetFolders(0)) {Read-TaskFolder $child}
    } catch {$script:partial=$true}
}
Read-TaskFolder ($svc.GetFolder('\'))
if ($script:partial) {exit 2}
"""


def powershell(script: str, timeout: int) -> subprocess.CompletedProcess:
    """Запуск только встроенных сценариев без профиля и пользовательских параметров."""
    path = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    return subprocess.run([executable(str(path)),"-NoLogo","-NoProfile","-NonInteractive","-Command",script],
                          shell=False,timeout=timeout,capture_output=True,stdin=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))


def tasks() -> Iterator[Entry]:
    """Разобрать локальный вывод планировщика без запуска его действий."""
    res = powershell(TASK_QUERY,20)
    for line in res.stdout.decode("utf-8-sig").splitlines():
        if line.strip():
            obj = json.loads(line)
            yield windows_entry("Планировщик",obj["name"],obj["task"]+" · "+str(obj["index"]),
                                '"'+obj["exe"].strip('"')+'"',obj["fp"],obj["last"])
    if res.returncode:
        raise PermissionError


def shortcut_path(data: bytes) -> str:
    """Локальный путь из LinkInfo без разрешения сетевых ссылок средствами Shell."""
    if len(data)<80 or data[:4]!=b"L\0\0\0":
        return ""
    def number(offset: int, length: int = 4) -> int:
        return int.from_bytes(data[offset:offset+length],"little")
    flags = number(20)
    if not flags & 2:
        return ""
    link = 76 + (2+number(76,2) if flags & 1 else 0)
    if not number(link+8) & 1:
        return ""
    wide = number(link+4)>=36 and number(link+28)>0
    start = link+number(link+(28 if wide else 16))
    raw = data[start:min(start+4096,link+number(link))]
    if wide:
        return raw.decode("utf-16-le","replace").split("\0",1)[0]
    return raw.split(b"\0",1)[0].decode("mbcs" if WINDOWS else "cp1252","replace")


def startup_folders() -> Iterator[Entry]:
    """Личные и общие папки автозагрузки Windows."""
    partial = False
    for var in ("APPDATA","ProgramData"):
        root = os.environ[var]
        if not re.match(r"^[A-Za-z]:\\",root):
            raise PermissionError
        for p in files(Path(root)/"Microsoft/Windows/Start Menu/Programs/Startup"):
            if p.name.lower()=="desktop.ini" or p.is_symlink() or not p.is_file():
                continue
            if p.suffix.lower()==".lnk":
                try:
                    data = read_file(p)
                except (OSError,ValueError):
                    partial = True
                    continue
                target = shortcut_path(data)
                fp = hashlib.sha256(data).hexdigest()
            else:
                target = str(p)
                st = p.stat()
                fp = f"{st.st_size}:{st.st_mtime_ns}"
            yield windows_entry("Папка Startup",p.name,str(p),'"'+target+'"',fp)


    if partial:
        raise OSError("Startup")


def inventory() -> Inventory:
    """Проверить источники текущей ОС."""
    if not WINDOWS:
        return linux_inventory()
    inv = Inventory()
    for name,reader in (("Планировщик",tasks),("Реестр",registry),("Папка Startup",startup_folders)):
        inv.collect(name,reader)
    return inv


def notify(count: int) -> None:
    """Системное уведомление без имён, путей и аргументов."""
    try:
        if WINDOWS:
            powershell("""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$n=New-Object System.Windows.Forms.NotifyIcon
try {
 $n.Icon=[System.Drawing.SystemIcons]::Warning
 $n.Visible=$true
 $n.ShowBalloonTip(4500,'PrivacyGuard Hub','Startup changes detected. Review Autostart in PrivacyGuard Hub.',2)
 Start-Sleep -Seconds 5
} finally {$n.Dispose()}
""",10)
        elif Path("/usr/bin/notify-send").is_file():
            subprocess.run([executable("/usr/bin/notify-send"),"--app-name=PrivacyGuard Hub",
                            "Изменения автозагрузки",f"Проверьте записи в PrivacyGuard Hub · {count}"],
                           shell=False,capture_output=True,timeout=4)
    except (OSError,ValueError,subprocess.SubprocessError):
        return
