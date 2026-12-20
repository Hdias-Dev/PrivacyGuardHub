"""Проверка установки во временной папке и с имитацией системных диалогов."""
from hashlib import sha256
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from unittest import TestCase,skipUnless
from unittest.mock import patch,MagicMock
from zipfile import ZipFile
import sys

from core.apps_hub import load
from core.config import Config
from core.installer import install,method,compatible
from core.network_guard import NetworkGuard,OfflineModeError
from core.package_selection import Target,automatic
from core.downloads import Package
from core.task_runner import Token,UserError


class InstallationTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.guard=NetworkGuard(Config(offline_mode=False))
        self.token=Token(Queue())
        self.apps={app.id:app for app in load()}
        self.app=self.apps["keepassxc"]
        self.linux=Target("linux","x86_64","arch")
        self.win=Target("windows","x86_64")

    def run_install(self,path,target=None):
        digest=sha256(path.read_bytes()).hexdigest()
        with patch.object(Target,"current",return_value=target or self.linux),patch("core.installer.STORAGE",self.root):
            return install(self.app,path,digest,self.guard,0,self.token)

    def test_native(self):
        for ext,family,manager,header in ((".deb","deb","dpkg",b"!<arch>\n"),(".rpm","rpm","rpm",b"\xed\xab\xee\xdb"),
                (".pkg.tar.zst","arch","pacman",b"\x28\xb5\x2f\xfd")):
            p=self.root/("пакет с пробелами"+ext)
            p.write_bytes(header+b"fixture")
            with patch("core.installer._tool",side_effect=lambda name:"/usr/bin/"+name),patch("core.installer.subprocess.Popen") as popen:
                popen.return_value.wait.return_value=0
                self.assertIn(manager,self.run_install(p,Target("linux","x86_64",family)).message)
                args=popen.call_args.args[0]
                self.assertEqual(args[2],"/usr/bin/"+manager)
                self.assertEqual(Path(args[-1]).name,p.name)
                self.assertFalse(popen.call_args.kwargs["shell"])
                popen.return_value.wait.return_value=126
                with self.assertRaisesRegex(UserError,"polkit"):
                    self.run_install(p,Target("linux","x86_64",family))

    def test_incompatible(self):
        for name in ("a.arm64.AppImage","test.rpm","bad.exe","test.iso"):
            self.assertFalse(compatible(self.app,name,self.linux))
        self.assertFalse(compatible(self.app,"app.msi",self.win))
        self.assertFalse(compatible(self.apps["tails"],"app.exe",self.win))

    def test_digest_and_offline(self):
        p=self.root/"test.AppImage"
        p.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02"+bytes(7)+b"\x3e\x00")
        with patch.object(Target,"current",return_value=self.linux),patch("core.installer._portable") as helper:
            with self.assertRaisesRegex(UserError,"SHA-256"):
                install(self.app,p,"a"*64,self.guard,0,self.token)
            self.guard.switch(True)
            self.guard.switch(False)
            with self.assertRaises(OfflineModeError):
                self.run_install(p)
            helper.assert_not_called()

    @skipUnless(sys.platform=="linux","GNU install")
    def test_appimage(self):
        p=self.root/"fixture.AppImage"
        p.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02"+bytes(7)+b"\x3e\x00")
        path=Path(self.run_install(p).launcher)
        self.assertEqual(path.read_bytes(),p.read_bytes())
        self.assertEqual(path.stat().st_mode & 0o777,0o700)

    def test_exe(self):
        p=self.root/"test.exe"
        p.write_bytes(b"MZ"+bytes(58)+b"\x40\0\0\0PE\0\0"+bytes(20))
        with patch("core.windows_installer.launch_exe") as launch,patch("core.installer.executable",return_value=str(p)):
            for visible in (False,True):
                launch.return_value=visible
                result=self.run_install(p,self.win)
                self.assertEqual("Открыто окно установки" in result.message,visible)
            p.write_bytes(b"MZ"+bytes(62))
            with self.assertRaises(UserError):
                self.run_install(p,self.win)
            self.assertEqual(launch.call_count,2)

    def test_existing(self):
        p=self.root/"setup-x64.exe"
        p.write_bytes(b"fixture")
        digest=sha256(p.read_bytes()).hexdigest()
        packages=[Package("setup-x64.msi",""),Package(p.name,"",sha256=digest)]
        with patch.object(Target,"current",return_value=self.win),patch("core.package_selection.lookup",return_value=packages):
            result=automatic(self.app,self.guard,"direct",self.token,self.root,installing=True)
            self.assertEqual(result.file,p)
            self.assertEqual(result.sha256,digest)

    def test_archive_paths(self):
        self.app=self.apps["age"]
        p=self.root/"age-linux-amd64.zip"
        with ZipFile(p,"w") as z:
            z.writestr("../age",b"fixture")
        with self.assertRaisesRegex(UserError,"путь"):
            self.run_install(p)
