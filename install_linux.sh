#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "$0")"
root="$(pwd -P)"
if [[ "$EUID" == 0 ]]; then
    echo 'Установку выполняйте от имени обычного пользователя.' >&2
    exit 1
fi
python="${PYTHON:-python3}"
if ! "$python" -c 'import sys; sys.exit(sys.version_info < (3,11))'; then
    echo 'Установите Python 3.11 или новее.' >&2
    exit 1
fi
if ! "$python" -c 'import tkinter' 2>/dev/null; then
    echo 'Tk недоступен. Для Arch установите tk через sudo pacman -S --needed tk, для Debian и Fedora — python3-tk и python3-tkinter соответственно.' >&2
    exit 1
fi
"$python" -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
if [[ "${1:-}" == "--documents" ]]; then
    .venv/bin/python -m pip install 'pypdf>=6,<8' 'python-docx>=1.2,<2'
fi
.venv/bin/python -m pip check
.venv/bin/python -c 'import main,psutil,httpx_socks,cryptography,dns,socks; from core.apps_hub import load; load()'
.venv/bin/python - <<'PY'
import os
from pathlib import Path
root = Path.cwd()
directory = Path(os.getenv("XDG_DATA_HOME") or Path.home()/".local/share")/"applications"
directory.mkdir(parents=True,exist_ok=True)
def quoted(p):
    s = str(p)
    if "\n" in s or "\r" in s:
        raise ValueError("Недопустимый путь")
    for ch in ('\\','"','$','`'):
        s = s.replace(ch,'\\'+ch)
    return '"'+s.replace('%','%%').replace('\\','\\\\')+'"'
(directory/"privacyguard-hub.desktop").write_text(f"""[Desktop Entry]
Type=Application
Name=PrivacyGuard Hub
Exec={quoted(root/'.venv/bin/python')} {quoted(root/'main.py')}
Icon={root/'assets/privacyguard.png'}
Terminal=false
Categories=Utility;Security;
""",encoding="utf-8")
PY
printf 'Готово. Для запуска из папки проекта выполните\n%s\n' '.venv/bin/python main.py'
