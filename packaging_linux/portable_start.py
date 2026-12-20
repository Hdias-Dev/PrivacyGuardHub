"""Entry point for the Linux bundle with a display-independent offline check."""
import locale
import os
from pathlib import Path
import sys

# Tcl reads native paths before Tk opens. A C locale misdecodes non-ASCII directories.
if os.environ.get("LC_ALL") in {"C", "POSIX"}:
    os.environ["LC_ALL"] = "C.UTF-8"
elif not os.environ.get("LC_ALL") and (os.environ.get("LC_CTYPE") or os.getenv("LANG", "C")) in {"C", "POSIX", ""}:
    os.environ["LC_CTYPE"] = "C.UTF-8"
try:
    locale.setlocale(locale.LC_CTYPE, "")
except locale.Error:
    locale.setlocale(locale.LC_CTYPE, "C.UTF-8")

ROOT = Path(sys.executable).parent
os.environ["TCL_LIBRARY"] = str(ROOT / "lib/tcl9.0")
os.environ["TK_LIBRARY"] = str(ROOT / "lib/tk9.0")


def self_test() -> None:
    """Load the bundled libraries, data, Tcl interpreter and UI modules offline."""
    import tkinter
    import certifi
    import dns.resolver
    import docx
    import httpx_socks
    import psutil
    import pypdf
    import socks
    import socksio
    from PIL import Image
    from core import VERSION, apps_hub, crypto_store, paths
    from core.tips import Tips
    from gui.eagle_animator import frames

    if any(not Path(p).is_relative_to(ROOT) for p in sys.path):
        raise RuntimeError("Unexpected module path")
    interpreter = tkinter.Tcl()
    if not Path(interpreter.eval("info library")).is_relative_to(ROOT):
        raise RuntimeError("Tcl library is not bundled")
    if len(apps_hub.load()) != 36 or Tips().fallback or not frames((160, 120)):
        raise RuntimeError("Resources unavailable")
    with Image.open(paths.ASSETS / "privacyguard.png") as icon:
        icon.verify()
    if not Path(certifi.where()).is_file() or not psutil.pid_exists(os.getpid()):
        raise RuntimeError("Missing runtime dependency")
    data = crypto_store.encrypt(b"check", "test only", "report")
    if crypto_store.decrypt(data, "test only", "report") != b"check":
        raise RuntimeError("Report self-test failed")
    print(f"PrivacyGuard Hub {VERSION} · Python {sys.version.split()[0]} · Tcl {interpreter.eval('info patchlevel')} · offline checks OK")


if __name__ == "__main__":
    from main import main
    if "--self-test" in sys.argv:
        self_test()
    else:
        main("--smoke-test" in sys.argv)
