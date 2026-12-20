"""Подбор дистрибутива и загрузка без сетевого доступа."""
import json
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from core.apps_hub import load
from core.config import Config
from core.downloads import Package, validate_url
from core.network_guard import NetworkGuard, OfflineModeError
from core.package_selection import Target, automatic, choose, lookup, SOURCES
from core.task_runner import Token, UserError


class Packages(TestCase):
    def setUp(self):
        self.apps = {a.id:a for a in load()}
        self.guard = NetworkGuard(Config(offline_mode=False))
        self.linux = Target("linux","x86_64")
        self.win = Target("windows","x86_64")
        self.token = Token(Queue())

    def test_choice(self):
        self.assertLessEqual(SOURCES.keys(),self.apps.keys())
        items = [Package(name,"") for name in ("Tool-x86_64.AppImage","Tool-amd64.deb","Tool-arm64.rpm",
                "tool-win64.msi","tool-win-x64.exe","tool-linux-amd64.tar.gz","Tool-debug-x64.AppImage",
                "tool-win32.exe","tool-linux-arm64.tar.gz","tool-x64.dmg")]
        self.assertEqual(choose(items,self.linux),items[0])
        self.assertEqual(choose(items,Target("linux","x86_64","deb")),items[1])
        self.assertEqual(choose(items,Target("linux","aarch64","rpm")),items[2])
        self.assertEqual(choose(items,self.win),items[3])
        self.assertIsNone(choose(items,Target("windows","aarch64")))
        self.assertIsNone(choose(items,Target("linux","mips")))
        self.assertIsNone(choose(items+[items[0]],self.linux))
        self.assertIsNone(choose([Package("tool-win64.msi","")],self.linux))

    def test_tor(self):
        app = self.apps["tor"]
        url = "https://dist.torproject.org/torbrowser/1.2/tor-browser-linux-x86_64-1.2.tar.xz"
        with patch.object(self.guard,"get",return_value=json.dumps({"version":"1.2","binary":url})) as get:
            pkg, = lookup(app,self.linux,self.guard,"custom")
            self.assertEqual(pkg.url,url)
            self.assertEqual(get.call_args.args[1:],("download","custom"))
            get.return_value=json.dumps({"version":"1.2","binary":url.replace("dist.","evil.")})
            self.assertFalse(lookup(app,self.linux,self.guard,"custom"))
        with self.assertRaises(UserError):
            validate_url(self.apps["age"],url)

    def test_thunderbird(self):
        data = [json.dumps({"LATEST_THUNDERBIRD_VERSION":"1.0"}),"a"*64+"  win64/ru/Thunderbird Setup 1.0.exe"]
        with patch.object(self.guard,"get",side_effect=data):
            item, = lookup(self.apps["thunderbird"],self.win,self.guard,"direct")
            self.assertEqual(item.sha256,"a"*64)
            self.assertTrue(item.url.endswith("Thunderbird%20Setup%201.0.exe"))

    def test_automatic(self):
        app = self.apps["keepassxc"]
        item = Package("example-x64.AppImage","")
        with TemporaryDirectory() as tmp, patch("core.package_selection.Target.current",return_value=self.linux), \
                patch("core.package_selection.lookup",return_value=[item]) as find, \
                patch("core.package_selection.save_package",return_value="hash") as save:
            result = automatic(app,self.guard,"chosen",self.token,Path(tmp))
            self.assertEqual(result.file,Path(tmp)/item.name)
            self.assertTrue(result.downloaded)
            self.assertEqual(save.call_args.args[4],"chosen")
            find.return_value=[item,item]
            result = automatic(app,self.guard,"chosen",self.token,Path(tmp))
            self.assertIsNone(result.file)
            self.assertFalse(result.downloaded)
            save.assert_called_once()
            self.guard.switch(True)
            with self.assertRaises(OfflineModeError):
                automatic(app,self.guard,"chosen",self.token,Path(tmp))
            self.assertEqual(find.call_count,2)

    def test_only_stable_desktop(self):
        app = self.apps["bitwarden"]
        filename = "Bitwarden-x86_64.AppImage"
        url = "https://github.com/bitwarden/clients/releases/download/desktop-v1.2.3/"+filename
        metadata = [{"tag_name":"cli-v2.0.0"},{"tag_name":"desktop-v2.0.0","prerelease":True},
                    {"tag_name":"desktop-v1.2.3","assets":[{"state":"uploaded","size":20,
                     "name":filename,"browser_download_url":url}]}]
        with patch.object(self.guard,"get",return_value=json.dumps(metadata)):
            item, = lookup(app,self.linux,self.guard,"direct")
            self.assertEqual(item.url,url)
        for name in ("Tool-rc1-x64.AppImage","Tool-beta5-win64.exe"):
            self.assertIsNone(choose([Package(name,"")],self.win if name.endswith(".exe") else self.linux))

    def test_cancel_during_selection(self):
        from concurrent.futures import CancelledError
        def abort(*args):
            self.token.stop.set()
            return [Package("Tool-x64.AppImage","")]
        with patch("core.package_selection.lookup",side_effect=abort),patch("core.package_selection.save_package") as save:
            with self.assertRaises(CancelledError):
                automatic(self.apps["keepassxc"],self.guard,"direct",self.token)
            save.assert_not_called()
