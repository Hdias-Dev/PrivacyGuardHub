"""Проверки на искусственных снимках и в изолированных каталогах."""
import json
import os
import subprocess
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, MagicMock

from core import startup_sources as sources
from core.startup_monitor import StartupMonitor
from core.startup_sources import Inventory, Entry, desktops, linux_entry, windows_entry, tasks, units
from core.task_runner import UserError


def sample(*rows):
    return Inventory({row.key:row for row in rows},checked=["XDG"])


class MonitorTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"snapshot.json"
        self.monitor = StartupMonitor(self.path)
        self.item = linux_entry("XDG","Steam","example.desktop","/tmp/steam --key private-key","argv private-key")

    def test_baseline_changes_and_restart(self):
        baseline = self.monitor.scan(data=sample(self.item))
        self.assertTrue(baseline.first)
        self.assertFalse(baseline.alerts)
        self.assertFalse(self.item.known)
        self.assertNotIn("private-key",self.path.read_text(encoding="utf-8"))
        item = replace(self.item,location="other.desktop")
        result = StartupMonitor(self.path).scan(data=sample(self.item,item))
        self.assertEqual(len(result.alerts),1)
        self.assertEqual(result.alerts[0].event,"Добавлено")
        self.assertFalse(self.monitor.scan(data=sample(self.item,item)).alerts)
        result = self.monitor.scan(data=sample(item))
        self.assertEqual(result.history[0].event,"Удалено")
        self.assertFalse(result.alerts)

    def test_known_not_by_name(self):
        self.monitor.scan(data=sample())
        good = replace(self.item,known="Steam",target="/usr/bin/steam",location="known.desktop")
        self.assertEqual(self.monitor.scan(data=sample(self.item,good)).alerts[0].item,self.item)
        result = self.monitor.scan(data=sample(self.item,replace(good,fingerprint="changed")))
        self.assertEqual(result.alerts[0].event,"Изменено")
        self.monitor.scan(data=sample())
        self.assertTrue(self.monitor.scan(False,sample(good)).alerts)

    def test_manual_exception_exact_version(self):
        self.monitor.scan(data=sample(self.item))
        self.monitor.trust(self.item,True)
        self.monitor.scan(data=sample())
        self.assertFalse(self.monitor.scan(data=sample(self.item)).alerts)
        changed = replace(self.item,fingerprint="other")
        result = self.monitor.scan(data=sample(changed))
        self.assertFalse(result.trusted)
        self.assertEqual(result.alerts[0].item,changed)
        with self.assertRaises(UserError):
            self.monitor.trust(self.item,True)

    def test_partial_snapshot(self):
        self.monitor.scan(data=sample(self.item))
        failed = Inventory(failures=["XDG"])
        self.assertFalse(self.monitor.scan(data=failed).history)
        self.assertFalse(self.monitor.scan(data=sample(self.item)).alerts)
        new_time = replace(self.item,last_run="2026-01-01 05:00:00Z")
        self.assertFalse(self.monitor.scan(data=sample(new_time)).alerts)

    def test_corruption(self):
        self.path.write_bytes(b"bad")
        with self.assertRaises(UserError):
            self.monitor.scan(data=sample())
        self.assertEqual(self.path.read_bytes(),b"bad")

    def test_history_limit(self):
        self.monitor.scan(data=sample())
        changes = [replace(self.item,location=f"{i}.desktop") for i in range(210)]
        result = self.monitor.scan(data=sample(*changes))
        self.assertEqual(len(result.alerts),210)
        self.assertEqual(len(result.history),200)

    def test_desktop_precedence(self):
        user = self.path.parent / "user"
        user.mkdir()
        (user/"test.desktop").write_text("[Desktop Entry]\nHidden=true",encoding="utf-8")
        (self.path.parent/"test.desktop").write_text("[Desktop Entry]\nExec=/bin/test",encoding="utf-8")
        self.assertEqual(list(desktops([user,self.path.parent])),[])
        (user/"test.desktop").write_text('[Desktop Entry]\nName=App\nExec="/opt/Example App" --key TOKEN',encoding="utf-8")
        record, = desktops([user,self.path.parent])
        self.assertEqual(record.target,"/opt/Example App")
        self.assertNotIn("TOKEN",str(record))

    def test_non_interactive_sources(self):
        for source,line in (("cron","@reboot /opt/tool --pass TOKEN"),("Hyprland","exec-once = /opt/tool --pass TOKEN")):
            item, = sources.lines(source,"test",line)
            self.assertEqual(item.target,"/opt/tool")
            self.assertNotIn("TOKEN",str(item))

    @unittest.skipIf(os.name=="nt","Linux unit file fixture")
    def test_unit(self):
        root = self.path.parent
        target = root/"test.service"
        target.write_text("[Service]\nExecStart=/opt/app --key private-key",encoding="utf-8")
        folder = root/"default.target.wants"
        folder.mkdir()
        (folder/target.name).symlink_to(target)
        with patch("subprocess.run",return_value=subprocess.CompletedProcess([],0,b"Id=test.service\nExecMainStartTimestamp=Fri 2026-05-01 01:00:00 UTC\n")),patch("core.startup_sources.executable",return_value="/usr/bin/systemctl"),patch("pathlib.Path.is_file",return_value=True):
            row, = units("systemd",[root],True)
        self.assertEqual(row.target,"/opt/app")
        self.assertEqual(row.last_run,"2026-05-01 01:00:00Z")
        self.assertNotIn("private-key",str(row))

    def test_registry_parser(self):
        row = windows_entry("Реестр","Steam","Run",r'"C:\Temp\Steam.exe" -silent',"other")
        self.assertEqual(row.target,r"C:\Temp\Steam.exe")
        self.assertFalse(row.known)
        with patch("core.startup_sources.WINDOWS",True),patch.dict(os.environ,ProgramFiles=r"C:\Program Files"), \
                patch.object(Path,"is_file",return_value=True),patch.object(Path,"resolve",lambda p:p):
            good = windows_entry("Реестр","Steam","Run",r'"C:\Program Files\Steam\steam.exe" -silent',"one",allow=True)
            bad = windows_entry("Реестр","Steam","Run",r'"C:\Program Files\Steam\steam.exe" -silent other',"two",allow=True)
        self.assertEqual(good.known,"Steam")
        self.assertFalse(bad.known)

    def test_scheduler(self):
        response = dict(task=r"\Vendor\Task",name="Запуск",index=1,exe=r"C:\App\sample.exe",fp="sig",last="2026-04-04 10:00:00Z")
        proc = MagicMock(stdout=json.dumps(response).encode(),returncode=0)
        with patch("core.startup_sources.powershell",return_value=proc):
            record, = tasks()
            self.assertEqual(record.target,response["exe"])
            self.assertEqual(record.last_run,response["last"])
            proc.returncode=2
            inv = Inventory()
            inv.collect("Планировщик",tasks)
            self.assertTrue(inv.failures)
            self.assertEqual(len(inv.rows),1)

    def test_bad_entry_does_not_hide_other_files(self):
        inv = Inventory()
        root = self.path.parent
        (root/"a.desktop").write_text("broken",encoding="utf-8")
        (root/"b.desktop").write_text("[Desktop Entry]\nName=OK\nExec=/bin/true",encoding="utf-8")
        inv.collect("XDG",lambda:desktops([root]))
        self.assertEqual(inv.failures,["XDG"])
        self.assertEqual([e.name for e in inv.rows.values()],["OK"])

    def test_edit_in_separate_folder(self):
        folder = self.path.parent/"fixtures"
        folder.mkdir()
        def scan():
            inv = Inventory()
            inv.collect("XDG",lambda:desktops([folder]))
            return self.monitor.scan(data=inv)
        self.assertFalse(scan().alerts)
        file = folder/"test.desktop"
        file.write_text("[Desktop Entry]\nExec=/example/app --one",encoding="utf-8")
        event, = scan().alerts
        self.assertEqual(event.event,"Добавлено")
        self.monitor.trust(event.item,True)
        file.write_text("[Desktop Entry]\nExec=/example/app --two",encoding="utf-8")
        event, = scan().alerts
        self.assertEqual(event.event,"Изменено")
        self.assertEqual(event.previous,event.item.target)
        file.unlink()
        self.assertEqual(scan().history[0].event,"Удалено")
        self.monitor.clear_trusted()
        self.assertFalse(scan().trusted)

    def test_notification_redaction(self):
        with patch.object(sources,"WINDOWS",False),patch.object(Path,"is_file",return_value=True), \
                patch.object(sources,"executable",return_value="/usr/bin/notify-send"),patch("subprocess.run") as run:
            sources.notify(2)
            self.assertFalse(run.call_args.kwargs["shell"])
            self.assertIn("2",run.call_args.args[0][-1])
        with patch.object(sources,"WINDOWS",True),patch.object(sources,"powershell") as win:
            sources.notify(1)
            self.assertIn("ShowBalloonTip",win.call_args.args[0])

    def test_partial_and_complete(self):
        partial = Inventory(rows={self.item.key:self.item},failures=["XDG"])
        self.monitor.scan(data=partial)
        other = replace(self.item,location="other")
        self.assertEqual(len(self.monitor.scan(data=sample(self.item,other)).alerts),1)
