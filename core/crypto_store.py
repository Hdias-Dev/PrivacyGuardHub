"""Единый формат отчётов и хранилища."""
import base64
import json
import secrets
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PARAMS = {"v": 1, "alg": "AES-256-GCM", "kdf": "scrypt", "n": 131072, "r": 8, "p": 1}


def _cipher(password: str, salt: bytes) -> "AESGCM":
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    if not password:
        raise ValueError("Введите пароль")
    kdf = Scrypt(salt=salt, length=32, n=PARAMS["n"], r=8, p=1)
    return AESGCM(kdf.derive(password.encode()))


def _aad(purpose: str) -> bytes:
    return json.dumps(dict(PARAMS, purpose=purpose), sort_keys=True).encode()


def encrypt(data: bytes, password: str, purpose: str) -> bytes:
    """Запечатать данные с привязкой к назначению."""
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    cipher = _cipher(password, salt).encrypt(nonce, data, _aad(purpose))
    obj = dict(PARAMS, purpose=purpose)
    for k, v in (("salt", salt), ("nonce", nonce), ("ciphertext", cipher)):
        obj[k] = base64.b64encode(v).decode("ascii")
    return json.dumps(obj).encode()


def decrypt(blob: bytes, password: str, purpose: str) -> bytes:
    """Проверить формат и аутентичность до выдачи открытого текста."""
    from cryptography.exceptions import InvalidTag
    try:
        obj = json.loads(blob)
        if not isinstance(obj, dict):
            raise ValueError
        salt, nonce, cipher = (base64.b64decode(obj.pop(k), validate=True) for k in ("salt", "nonce", "ciphertext"))
        if json.dumps(obj, sort_keys=True).encode() != _aad(purpose) or len(salt) != 16 or len(nonce) != 12:
            raise ValueError
        return _cipher(password, salt).decrypt(nonce, cipher, _aad(purpose))
    except (KeyError, AttributeError, TypeError, ValueError, InvalidTag, IndexError):
        raise ValueError("Неверный пароль или повреждённый файл") from None
