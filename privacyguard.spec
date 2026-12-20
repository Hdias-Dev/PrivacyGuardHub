# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH)
datas = [(str(root / name), name) for name in ("data", "assets")]
datas += collect_data_files("customtkinter") + collect_data_files("certifi")
hidden = collect_submodules("dns") + collect_submodules("python_socks.sync")
hidden += ["httpx_socks", "socksio", "PIL.ImageTk", "PIL.GifImagePlugin",
           "pypdf", "docx", "cryptography.hazmat.primitives.kdf.scrypt"]
a = Analysis([str(root/"main.py")], pathex=[str(root)], binaries=[], datas=datas,
             hiddenimports=hidden, hookspath=[], runtime_hooks=[], excludes=["pytest", "tests"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="PrivacyGuardHub",
          debug=False, strip=False, upx=False, console=False, icon=str(root/"assets/privacyguard.ico"))
