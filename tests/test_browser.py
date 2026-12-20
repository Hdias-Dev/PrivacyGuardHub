"""Проверки без запуска внешнего браузера и реальных сетевых запросов."""
import json
import os
import unittest
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from unittest.mock import patch
from core.config import Config
from core.browser import BrowserSession, browser_args
from core.network_guard import NetworkGuard, OfflineModeError
from core.tunnel_manager import TunnelManager
from core.task_runner import Token, UserError


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.guard = NetworkGuard(Config())
        self.session = BrowserSession(self.guard)
        self.token = Token(Queue())

    def test_require_route(self):
        with self.assertRaises(OfflineModeError):
            self.session.launch(self.token,"id","chromium",True,True)
        self.guard.switch(False)
        with self.assertRaises(UserError):
            self.session.launch(self.token,"direct","chromium",True,True)

    def test_invalid_args(self):
        for addr in ("","socks5h://user:pw@127.0.0.1:8080","socks5h://domain.example:9090","http://127.0.0.1:3128"):
            with self.assertRaises(UserError):
                browser_args("chromium","dir",addr,True)

    def test_isolation(self):
        args = browser_args("chromium","/tmp/dir","socks5h://127.0.0.1:9050",True)
        self.assertIn("--proxy-server=socks5://127.0.0.1:9050",args)
        self.assertIn("--incognito",args)
        self.assertIn("--user-data-dir=/tmp/dir",args)
        self.assertNotIn("--no-sandbox",args)

    def test_pins_and_session(self):
        with TemporaryDirectory() as d:
            vault = Path(d)/"store"
            g = self.guard
            tm = TunnelManager(g,vault)
            tm.unlock("testing-pins-only")
            tm.change("socks5h://127.0.0.1:8050")
            key = next(iter(tm.snapshot()[1]))
            tm.pin(key,"8.8.8.8")
            self.assertNotIn(b"8.8.8.8",vault.read_bytes())
            tm.lock()
            tm.unlock("testing-pins-only")
            self.assertEqual(tm.binding(key)[1],"8.8.8.8")
            g.switch(False)
            with patch("core.browser.executable",return_value="chromium"),patch.object(g,"get") as get,patch("subprocess.Popen") as popen:
                get.return_value = "1.1.1.1"
                with self.assertRaises(UserError):
                    self.session.launch(self.token,key,"chromium",True,True)
                popen.assert_not_called()
                get.return_value = "8.8.8.8"
                proc = popen.return_value
                proc.returncode = 0
                proc.poll.return_value = 0
                self.session.launch(self.token,key,"chromium",True,True)
                self.assertFalse(popen.call_args.kwargs["shell"])
                if os.name!="nt":
                    self.assertEqual(popen.call_args.kwargs["env"]["TZ"],"UTC")
                self.assertFalse(Path(popen.call_args.args[0][1].split("=",1)[1]).exists())
                self.assertEqual(get.call_count,2)
                tm.change("socks5h://127.0.0.1:8051",key)
                self.assertFalse(tm.binding(key)[1])

    def test_cache(self):
        g = self.guard
        g.switch(False)
        address = "8.8.8.8"
        data = json.dumps(dict(ip=address,org="test",country="ZZ",city="private"))
        for policy in ("private","no-store","public, no-cache, max-age=60","public, max-age=0"):
            g._remember("a",address,data,{"cache-control":policy},0)
            self.assertFalse(g._metadata)
        g._remember("a",address,data,{"cache-control":"public, max-age=60"},0)
        with patch.object(g,"get",return_value="live") as get:
            self.assertNotIn("private",g.ip_metadata("a",address))
            get.assert_not_called()
            self.assertEqual(g.ip_metadata("b",address),"live")
            self.assertEqual(g.ip_metadata("a","1.1.1.1"),"live")
        g.switch(True)
        self.assertFalse(g._metadata)
        with self.assertRaises(OfflineModeError):
            g.ip_metadata("a",address)

    def test_upgrade_preferences(self):
        with TemporaryDirectory() as d:
            path = Path(d)/"config.json"
            path.write_text('{"splash_min_duration_ms":3200,"dark":false}',encoding="utf-8")
            cfg = Config.load(path)
            self.assertEqual(cfg.splash_min_duration_ms,7000)
            self.assertFalse(hasattr(cfg,"dark"))
            cfg.save(path)
            self.assertNotIn("dark",json.loads(path.read_text(encoding="utf-8")))
