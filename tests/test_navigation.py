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
