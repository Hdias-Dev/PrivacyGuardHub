"""Личный список ящиков и локальный учёт запросов без доступа к паролям почты."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, replace
from email.parser import BytesHeaderParser
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path
from time import time
from urllib.parse import urlsplit

from . import crypto_store, paths
from .navigation import site_url
from .task_runner import UserError, checkpoint

VAULT = paths.CONFIG / "mail.enc.json"
CUSTOM = "Другой домен"


@dataclass(frozen=True)
class Provider:
    """Ссылки на сервис, без параметров конкретного пользователя."""
    signup: str
    inbox: str
    password: str


PROVIDERS = {
    "Proton Mail":Provider("https://account.proton.me/mail/signup","https://mail.proton.me/",
                           "https://account.proton.me/u/0/mail/account-password"),
    "Gmail":Provider("https://accounts.google.com/SignUp","https://mail.google.com/",
                     "https://myaccount.google.com/signinoptions/password"),
    "Outlook":Provider("https://signup.live.com/","https://outlook.live.com/mail/",
                       "https://account.microsoft.com/security"),
}


def domain(value: str) -> str:
    """Привести домен к IDNA без управления портом и схемой."""
    try:
        name = value.strip().encode("idna").decode("ascii").lower()
        if (len(name)>253 or "." not in name or name.split(".")[-1].isdigit() or
                not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",s)
                        for s in name.split("."))):
            raise ValueError
        return name
    except (UnicodeError, ValueError):
        raise UserError("Укажите домен, например example.org") from None


def normalize(value: str) -> str:
    """Проверить обычный адрес без отображаемого имени и комментариев."""
    local,_,host = value.strip().partition("@")
    if (not re.fullmatch(r"[\w.!#$%&'*+/=?^`{}|~-]+",local) or ".." in local
            or local.startswith(".") or local.endswith(".") or len(local.encode())>64
            or host.strip()!=host):
        raise UserError("Проверьте адрес почты")
    address = local+"@"+domain(host)
    if len(address.encode())>254:
        raise UserError("Слишком длинный почтовый адрес")
    return address


def portal(value: str) -> str:
    """Сохранять только HTTPS-адреса без ссылок входа и параметров."""
    value = value.strip()
    if not value:
        return ""
    url = site_url(value)
    p = urlsplit(url)
    if p.query or p.fragment or p.path not in ("","/") or p.port not in (443,None):
        raise UserError("Нужен корневой адрес портала без пути и параметров")
    return "https://"+domain(p.hostname or "")+"/"


@dataclass(frozen=True)
class Mailbox:
    """Адрес и выбранный пользователем провайдер."""
    address: str
    provider: str
    web: str = ""

    def validated(self) -> Mailbox:
        """Проверить данные из формы и при чтении файла."""
        if self.provider not in PROVIDERS and self.provider!=CUSTOM:
            raise UserError("Выберите почтовый сервис")
        return Mailbox(normalize(self.address),self.provider,
                       portal(self.web) if self.provider==CUSTOM else "")

    def links(self) -> Provider:
        """Для своего домена управление осуществляется в указанной панели."""
        return PROVIDERS.get(self.provider,Provider(self.web,self.web,self.web))


@dataclass(frozen=True)
class Book:
    """Неизменяемый снимок, обновляемый после успешного сохранения."""
    boxes: tuple[Mailbox,...] = ()
    revision: str = ""

    def add(self, box: Mailbox) -> Book:
        """Отклонить дубликаты адресов."""
        valid = box.validated()
        if any(b.address==valid.address for b in self.boxes):
            raise UserError("Такой ящик уже есть в списке")
        return replace(self,boxes=self.boxes+(valid,))

    def remove(self, box: Mailbox) -> Book:
        """Удалить только локальную ссылку."""
        return replace(self,boxes=tuple(b for b in self.boxes if b!=box))

    @classmethod
    def load(cls, password: str, path: Path = VAULT) -> Book:
        """Расшифровать хранилище с отдельным назначением AAD."""
        blob = path.read_bytes()
        raw = json.loads(crypto_store.decrypt(blob,password,"mailbook"))
        book = cls(revision=hashlib.sha256(blob).hexdigest())
        for data in raw:
            book = book.add(Mailbox(**data))
        return book

    def save(self, password: str, path: Path = VAULT) -> Book:
        """Записать зашифрованный снимок, обнаружить устаревшие данные."""
        if len(password)<10:
            raise UserError("Пароль списка должен содержать не менее 10 символов")
        data = json.dumps([asdict(b) for b in self.boxes]).encode()
        blob = crypto_store.encrypt(data,password,"mailbook")
        checkpoint()
        if self.revision and hashlib.sha256(path.read_bytes()).hexdigest()!=self.revision:
            raise UserError("Список изменился. Заблокируйте и откройте его заново")
        paths.atomic(path,blob,replace=bool(self.revision))
        return replace(self,revision=hashlib.sha256(blob).hexdigest())


@dataclass(frozen=True)
class Request:
    """Таймер запроса подтверждения. Сам код сюда не попадает."""
    address: str
    sender_domain: str
    start: float
    minutes: int
    received: float | None = None

    @classmethod
    def create(cls, address: str, sender: str, minutes: int) -> Request:
        """Запустить отсчёт по введённому домену отправителя."""
        if not 1<=minutes<=60:
            raise UserError("Выберите от 1 до 60 минут")
        return cls(normalize(address),domain(sender),time(),minutes)

    def status(self, now: float) -> str:
        """Показать локальный ориентир, без утверждения о сроке кода."""
        if self.received is not None:
            return "Получено"
        remaining = int(self.start+self.minutes*60-now)
        return f"Ожидание {remaining//60:02}:{remaining%60:02}" if remaining>0 else "Таймер истёк"

    def matches(self, path: Path) -> bool:
        """Сверить только заголовки выбранного письма, не открывая вложения."""
        if path.suffix.lower()!=".eml" or not path.is_file():
            raise UserError("Выберите файл письма .eml")
        headers = bytearray()
        with path.open("rb") as stream:
            while len(headers)<65536:
                line = stream.readline(65537-len(headers))
                if line in (b"\n",b"\r\n"):
                    break
                if not line:
                    return False
                headers.extend(line)
            else:
                return False
        msg = BytesHeaderParser().parsebytes(bytes(headers))
        try:
            sender, = getaddresses(msg.get_all("From",[]))
            recipients = getaddresses(msg.get_all("To",[]))
            stamp = parsedate_to_datetime(msg["Date"])
            host = normalize(sender[1]).split("@")[1]
            return (stamp.tzinfo is not None and int(self.start)<=stamp.timestamp()<=time()+60
                    and (host==self.sender_domain or host.endswith("."+self.sender_domain))
                    and any(normalize(addr)==self.address for _,addr in recipients))
        except (ValueError,TypeError,IndexError,OverflowError,UserError):
            return False

    def has_mail(self, folder: Path) -> bool:
        """Сверить только свежие локальные .eml верхнего уровня по явному выбору."""
        if str(folder).startswith(("\\\\","//")) or folder.is_symlink() or not folder.is_dir():
            raise UserError("Нужна локальная папка .eml")
        for index,path in enumerate(folder.iterdir()):
            checkpoint()
            if index>=5000:
                raise UserError("Для сверки выберите папку до 5000 файлов")
            if path.suffix.lower()!=".eml" or path.is_symlink():
                continue
            try:
                if path.stat().st_mtime>=self.start and path.is_file() and self.matches(path):
                    return True
            except FileNotFoundError:
                continue
        return False
