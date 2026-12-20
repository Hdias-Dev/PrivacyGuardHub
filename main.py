"""PrivacyGuard Hub. Единственная точка входа приложения."""
from __future__ import annotations
from typing import Any
import importlib.util
import sys
from pathlib import Path
import customtkinter as c
from core import apps_hub,leak_check,logger,paths
from core.config import Config
from core.task_runner import Token
from core.tips import Tips
from gui.app import App
from PIL import Image, ImageTk
from gui.eagle_animator import frames,frame,opaque
from gui.theme import BG, PANEL
from core.browser import channel_browser, discover
from gui.splash_screen import SplashScreen


def main(smoke: bool = False) -> None:
    """Скрытый корень, фоновая инициализация, затем показ главного окна."""
    app = App()
    scale = max(.8,min(2.,app.winfo_fpixels("1i")/96))
    warnings = []
    app.smoke = smoke
    app.smoke_ok = False
    if smoke:
        def timeout() -> None:
            if not app.smoke_ok:
                app.close()
        app.after(30000, timeout)

    def prepare(t: Token) -> tuple[Any, ...]:
        try:
            cfg = Config(splash_min_duration_ms=100) if smoke else Config.load()
        except (OSError,ValueError,TypeError):
            cfg = Config()
            warnings.append("Ошибка конфигурации. Включён Offline")
        tips = Tips()
        images = frames((round(160*scale),round(120*scale))) if cfg.show_splash_screen else []
        try:
            with Image.open(paths.ASSETS / "privacyguard.png") as icon:
                icon_data = icon.copy()
        except OSError:
            icon_data = None
        eagle = frame(1.19,(480,360))
        eagle.putalpha(eagle.getchannel("A").point(lambda x: x*.24))
        images = [opaque(im,BG[1]) for im in images]
        logos = [opaque(eagle,color) for color in (*PANEL,*BG)]
        return cfg,tips,images,icon_data,logos

    def begin(prepared: tuple[Any, ...]) -> None:
        cfg,tips,images,icon_data,logos = prepared
        app.watermark = c.CTkImage(light_image=logos[0],dark_image=logos[1],size=(192,144))
        app.brand = c.CTkImage(light_image=logos[2],dark_image=logos[3],size=(56,42))
        if icon_data:
            app.icon_image = ImageTk.PhotoImage(icon_data,master=app)
            app.iconphoto(True,app.icon_image)
        if images:
            app.splash = SplashScreen(app,cfg,images,tips)

        def smoke_data(t: Token) -> tuple[Any, ...]:
            from core.crypto_store import encrypt, decrypt
            from core.models import AppStatus
            import httpx_socks, dns.resolver, psutil, socks, socksio
            if tips.fallback or not images:
                raise RuntimeError("Missing resources")
            entries = apps_hub.load()
            if len(entries) != 36:
                raise RuntimeError("Invalid catalog")
            ciphertext = encrypt(b"check", "test only", "report")
            if decrypt(ciphertext, "test only", "report") != b"check":
                raise RuntimeError("Crypto self-test failed")
            t.progress(.90)
            return cfg,entries,{a.id:AppStatus() for a in entries},[],dict.fromkeys(
                ("gpg","exiftool","xray","docx","pypdf"),False),False,[]

        def init(t: Token) -> tuple[Any, ...]:
            t.progress(.15)
            t.status("Настройка локального журнала…")
            try:
                if smoke:
                    return smoke_data(t)
                logger.setup()
                Path(cfg.reports).mkdir(mode=0o700,parents=True,exist_ok=True)
            except OSError:
                warnings.append("Проверьте права на папки журнала и отчётов")
            t.progress(.30)
            t.status("Индексация каталога приложений…")
            if tips.fallback:
                warnings.append("Используются резервные советы")
            try:
                entries = apps_hub.load()
            except (OSError,ValueError,TypeError,KeyError):
                entries = []
                warnings.append("Каталог недоступен")
            t.progress(.50)
            t.status("Проверка хранилища туннелей…")
            tools = {name:bool(paths.locate(name)) for name in ("gpg","exiftool","xray")}
            tools["chromium"] = discover()
            tools["channel_browser"] = channel_browser()
            tools.update({name:importlib.util.find_spec(name) is not None for name in ("docx","pypdf")})
            if cfg.xray:
                try:
                    tools["xray"] = bool(paths.executable(cfg.xray,True))
                except (ValueError,OSError):
                    tools["xray"] = False
            exists = paths.STORE.is_file()
            t.progress(.70)
            t.status("Локальные адаптеры и приложения…")
            try:
                statuses = apps_hub.scan(entries,cfg.paths)
            except Exception:
                statuses = {}
                warnings.append("Обнаружение приложений недоступно")
            try:
                adapters = leak_check.interfaces()
            except Exception:
                adapters = []
                warnings.append("Список адаптеров недоступен")
            t.progress(.90)
            t.status("Подготовка экранов…")
            return cfg,entries,statuses,adapters,tools,exists,warnings
        app.run("Запуск",init,app.build,quiet=True)
    app.run("Конфигурация",prepare,begin,quiet=True)
    app.mainloop()
    if smoke and not app.smoke_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main("--smoke-test" in sys.argv)
