"""Переходы по подтверждённым адресам."""
import unittest
from unittest.mock import patch
from core.browser import browser_args
from core.navigation import site_url,open_default
from core.network_guard import NetworkGuard,OfflineModeError
from core.config import Config
from core.task_runner import UserError


class NavigationTests(unittest.TestCase):
    def test_invalid(self):
        for link in ("file:///tmp/file","--flag","javascript:alert(1)","https://user@host/",
                     "http://example.org","https://ex\\ample.org","https://example.org:90000","https://a.org/\nx"):
            with self.assertRaises(UserError):
                site_url(link)

    def test_site_in_private_window(self):
        url = "https://example.org/test"
        args = browser_args("chromium","folder","socks5h://127.0.0.1:8080",True,url)
        self.assertIn("--incognito",args)
        self.assertEqual(args[-1],url)
        self.assertTrue(site_url("https://пример.рф").startswith("https://xn--"))

    def test_offline_no_browser(self):
        with patch("webbrowser.open") as opened:
            with self.assertRaises(OfflineModeError):
                open_default("https://example.org",NetworkGuard(Config()))
            opened.assert_not_called()


class ProjectChannelTests(unittest.TestCase):
    """Проверка ссылки и доступных маршрутов без внешнего трафика."""

    def setUp(self):
        self.guard = NetworkGuard(Config(offline_mode=False))

    def test_chrome_preferred_to_chromium(self):
        from core.browser import channel_browser
        browsers = {"google-chrome-stable": "/opt/google/chrome/google-chrome",
                    "chromium": "/usr/bin/chromium"}
        with patch("core.browser.WINDOWS",False), patch("core.browser.locate",side_effect=lambda n:browsers.get(n,"")):
            self.assertEqual(channel_browser(), ("Chrome", browsers["google-chrome-stable"]))
            del browsers["google-chrome-stable"]
            self.assertEqual(channel_browser(), ("Chromium", browsers["chromium"]))
            browsers.clear()
            self.assertEqual(channel_browser(), ("", ""))

    def test_windows_install(self):
        from core.browser import channel_browser
        from pathlib import Path
        import os
        with patch("core.browser.WINDOWS",True), patch("core.browser.locate",return_value=""), \
                patch.dict(os.environ, {"PROGRAMFILES":"C:/Program Files"}), \
                patch("core.browser.executable",side_effect=lambda name:name):
            self.assertEqual(channel_browser(), ("Chrome", str(Path("C:/Program Files/Google/Chrome/Application/chrome.exe"))))

    def test_exact_channel(self):
        from core.browser import open_channel
        chrome = "/opt/google/chrome/google-chrome"
        with patch("core.browser.executable",return_value=chrome) as validate, patch("core.browser.subprocess.Popen") as launch:
            open_channel(chrome,self.guard,self.guard.epoch)
            validate.assert_called_once_with(chrome)
            self.assertEqual(launch.call_args.args[0],[chrome,"https://t.me/privacyguard_hub"])
            self.assertFalse(launch.call_args.kwargs["shell"])

    def test_offline_and_proxy_block_direct_launch(self):
        from core.browser import open_channel
        with patch("core.browser.executable",return_value="chrome"), patch("core.browser.subprocess.Popen") as launch:
            epoch = self.guard.epoch
            self.guard.switch(True)
            with self.assertRaises(OfflineModeError):
                open_channel("chrome",self.guard,epoch)
            self.guard.switch(False)
            with self.assertRaises(OfflineModeError):
                open_channel("chrome",self.guard,epoch)
            self.guard.hub_proxy = "configured"
            with self.assertRaises(UserError):
                open_channel("chrome",self.guard,self.guard.epoch)
            launch.assert_not_called()

    def test_tooltip_and_command(self):
        from gui.widgets import ChannelLink
        from unittest.mock import MagicMock
        command = MagicMock()
        with patch("gui.widgets.c.CTkFrame.__init__",return_value=None), \
                patch("gui.widgets.c.CTkButton") as create, patch("gui.widgets.c.CTkLabel"):
            link = ChannelLink(None,command)
            handlers = dict(c.args for c in link.icon.bind.call_args_list)
            handlers["<Enter>"](None)
            link.hint.configure.assert_called_with(text="канал проекта")
            handlers["<Leave>"](None)
            link.hint.configure.assert_called_with(text="")
            command.assert_not_called()
            create.call_args.kwargs["command"]()
            command.assert_called_once()

    def test_confirm_channel_in_chrome(self):
        from unittest.mock import MagicMock
        from gui.site_dialog import request_site
        from core.browser import PROJECT_CHANNEL
        app = MagicMock(guard=self.guard,tools={"channel_browser":("Chrome","/opt/google/chrome/google-chrome")})
        with patch("gui.site_dialog.c.CTkToplevel") as dialog, patch("gui.site_dialog.c.CTkFrame"), \
                patch("gui.site_dialog.label"), patch("gui.site_dialog.row"), \
                patch("gui.site_dialog.button") as create, patch("gui.site_dialog.open_channel") as launch:
            app.winfo_rootx.return_value = app.winfo_rooty.return_value = 0
            app.winfo_width.return_value,app.winfo_height.return_value = 1200,760
            dialog.return_value.winfo_reqwidth.return_value = 500
            dialog.return_value.winfo_reqheight.return_value = 320
            request_site(app,PROJECT_CHANNEL)
            self.assertFalse(app.run.called)
            choices = {c.args[1]:c.args[2] for c in create.call_args_list}
            choices["Открыть в Chrome"]()
            app.run.call_args.args[1](None)
            launch.assert_called_once_with("/opt/google/chrome/google-chrome",self.guard,self.guard.epoch)
