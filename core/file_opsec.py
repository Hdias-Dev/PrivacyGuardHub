"""Проверка содержимого и создание очищенных копий."""
import hashlib
import io
import re
import subprocess
from pathlib import Path
from typing import Callable
from .paths import locate, atomic
from .task_runner import UserError, checkpoint

IMAGES = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".tif": "TIFF", ".tiff": "TIFF"}


def hashes(path: Path, progress: Callable[[float], None] | None = None) -> dict[str, str]:
    """Два хеша за один проход по обычному файлу."""
    if not path.is_file():
        raise UserError("Выберите обычный файл")
    before = path.stat()
    digests = [hashlib.sha256(), hashlib.sha512()]
    with path.open("rb") as f:
        while block := f.read(1024 * 1024):
            for h in digests:
                h.update(block)
            if progress:
                progress(min(1., f.tell() / max(before.st_size, 1)))
    if before.st_mtime_ns != path.stat().st_mtime_ns or before.st_size != path.stat().st_size:
        raise UserError("Во время чтения файл изменился")
    return {h.name: h.hexdigest() for h in digests}


def verify_signature(path: Path, signature: Path) -> str:
    """Только локальная проверка. Не импортировать ключи из сети."""
    exe = locate("gpg")
    if not exe or not signature.is_file() or not path.is_file():
        raise UserError("Проверьте наличие GPG, файла и подписи")
    res = subprocess.run([exe, "--no-options", "--batch", "--no-auto-key-retrieve", "--disable-dirmngr",
                          "--status-fd", "1", "--verify", "--", str(signature.resolve()), str(path.resolve())],
                         shell=False, capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    match = re.search(rb"(?m)^\[GNUPG:\] VALIDSIG ([A-F0-9]{40,64}) ", res.stdout)
    if res.returncode or not match or re.search(rb"\] (?:EXPKEYSIG|EXPSIG|REVKEYSIG|BADSIG|ERRSIG) ", res.stdout):
        return "Не подтверждена. Проверьте подпись и локальный открытый ключ"
    return "Подпись корректна. Сверьте отпечаток издателя: " + match[1].decode()


def metadata(path: Path, extended: bool = False) -> str:
    """Свойства документа или EXIF без передачи файла наружу."""
    if not path.is_file():
        raise UserError("Выберите обычный файл")
    ext = path.suffix.lower()
    if extended:
        exe = locate("exiftool")
        if not exe:
            raise UserError("ExifTool не найден")
        return subprocess.run([exe, "-config", "", "-G", "-s", str(path.resolve())], capture_output=True,
                              check=True, timeout=30, shell=False).stdout[:65536].decode(errors="replace")
    if ext == ".pdf":
        from pypdf import PdfReader
        return str(PdfReader(path).metadata)
    if ext == ".docx":
        from docx import Document
        props = Document(str(path)).core_properties
        return "\n".join(f"{k} · {getattr(props, k)}" for k in PROPS + ("created", "modified", "last_printed"))
    from PIL import Image, ExifTags
    with Image.open(path) as img:
        exif = img.getexif()
        fields = {ExifTags.TAGS.get(k, str(k)): v for k, v in exif.items()}
        if 34853 in exif:
            fields["GPS"] = exif.get_ifd(34853)
        return "\n".join(f"{k} · {str(v)[:512]}" for k, v in fields.items()) or "EXIF не обнаружен"


PROPS = ("author", "last_modified_by", "comments", "title", "subject", "keywords", "category",
         "identifier", "language", "version", "content_status")


def clean(path: Path, overwrite: bool = False) -> Path:
    """Пересоздать изображение либо удалить базовые поля документа."""
    if path.is_symlink() or not path.is_file():
        raise UserError("Выберите обычный файл без символьной ссылки")
    ext = path.suffix.lower()
    before = path.stat()
    out = io.BytesIO()
    if ext in IMAGES:
        from PIL import Image, ImageOps
        with Image.open(path) as img:
            if getattr(img, "n_frames", 1) != 1:
                raise UserError("Многостраничные изображения не поддерживаются")
            pixels = ImageOps.exif_transpose(img).convert("RGB" if IMAGES[ext] == "JPEG" else "RGBA")
            new = Image.frombytes(pixels.mode, pixels.size, pixels.tobytes())
            new.save(out, format=IMAGES[ext], quality=95)
    elif ext == ".pdf":
        from pypdf import PdfReader, PdfWriter
        writer = PdfWriter(clone_from=PdfReader(path))
        writer.metadata = None
        writer.root_object.pop("/Metadata", None)
        writer.write(out)
    elif ext == ".docx":
        from docx import Document
        doc = Document(str(path))
        for field in PROPS:
            setattr(doc.core_properties, field, "")
        root = doc.core_properties._element
        for child in list(root):
            root.remove(child)
        doc.save(out)
    else:
        raise UserError("Поддерживаются JPEG, PNG, WebP, TIFF, DOCX и PDF")
    dest = path if overwrite else path.with_stem(path.stem + "_clean")
    if overwrite and path.stat().st_mtime_ns != before.st_mtime_ns:
        raise UserError("Исходный файл изменился")
    checkpoint()
    atomic(dest, out.getvalue(), overwrite)
    return dest
