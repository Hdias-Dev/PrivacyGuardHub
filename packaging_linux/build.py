"""Package an existing relocatable CPython 3.12 x64 distribution with Tcl/Tk 9."""
import argparse
from pathlib import Path
import shutil
import subprocess

PROJECT = Path(__file__).resolve().parents[1]
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".git", "*.log", "direct_url.json")
PURE = ("anyio", "certifi", "customtkinter", "darkdetect", "dns", "dnspython", "h11",
        "httpcore", "httpx", "httpx_socks", "idna", "packaging", "psutil", "PySocks",
        "python_socks", "sniffio", "socks", "sockshandler", "socksio", "typing_extensions")
NATIVE = ("PIL", "pillow", "pillow.libs", "lxml", "docx", "python_docx", "pypdf",
          "cryptography", "cffi", "pycparser")


def copy(src: Path, dest: Path) -> None:
    """Copy a file or directory into the fresh distribution tree."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dest, ignore=SKIP)
    else:
        shutil.copy2(src, dest)


def packages(site: Path, target: Path, allowed: tuple[str, ...]) -> None:
    """Select only named dependencies and their distribution metadata."""
    for src in site.iterdir():
        name = src.name
        if name.endswith(".dist-info"):
            name = name.split("-", 1)[0]
        if name.removesuffix(".py") in allowed:
            copy(src, target / src.name)


def build() -> None:
    """Compile the native launcher and stage the runtime in an empty directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path, help="CPython 3.12 prefix")
    parser.add_argument("--packages", required=True, type=Path, help="site-packages with Hub requirements and psutil abi3")
    parser.add_argument("--native", required=True, type=Path, help="cp312 site-packages including Pillow, cryptography, python-docx, pypdf")
    parser.add_argument("--licenses", type=Path, default=Path("/usr/share/licenses"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    base = args.runtime.resolve()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    lib = out / "lib"
    for entry in ("libpython3.12.so.1.0", "libtcl9.0.so", "libtcl9tk9.0.so", "libncursesw.so.6",
                  "tcl9", "tcl9.0", "tk9.0"):
        copy(base / "lib" / entry, lib / entry)
    for dependency in ("tk", "tcl", "ncurses"):
        copy(args.licenses / dependency, out / "licenses" / dependency)
    for item in (base / "lib/python3.12").iterdir():
        if item.name in {"site-packages", "ensurepip", "idlelib", "test", "turtledemo",
                         "venv", "__pycache__", "build-details.json"} or item.name.startswith("config-"):
            continue
        copy(item, lib / "python3.12" / item.name)
    site = lib / "python3.12/site-packages"
    packages(args.packages, site, PURE)
    packages(args.native, site, NATIVE)
    for file in args.native.glob("_cffi_backend.cpython-312-*.so"):
        copy(file, site / file.name)
    for name in ("core", "gui", "data", "assets", "main.py"):
        copy(PROJECT / name, out / "app" / name)
    copy(PROJECT / "packaging_linux/portable_start.py", out / "app/portable_start.py")
    copy(PROJECT / "packaging_linux/START.txt", out / "START.txt")
    copy(PROJECT / "README.md", out / "README.md")
    launcher = out / "PrivacyGuardHub"
    subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-fPIE", "-pie", "-s",
                    "-I" + str(base / "include/python3.12"), str(PROJECT / "packaging_linux/launcher.c"),
                    "-Wl,-z,now,-z,relro,-z,origin,-rpath,$ORIGIN/lib", str(lib / "libpython3.12.so.1.0"),
                    "-o", str(launcher)], check=True)
    subprocess.run([str(launcher), "--self-test"], check=True, cwd=out)


if __name__ == "__main__":
    build()
