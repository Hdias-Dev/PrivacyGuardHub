import importlib.util
import subprocess
import unittest
from unittest.mock import patch,MagicMock
from core.tunnel_manager import TunnelManager,Process
from core.network_guard import NetworkGuard,OfflineModeError
from core.config import Config
from core.vless_parser import parse_profile
from tests.test_vless_parser import URI


class TunnelTests(unittest.TestCase):
    def setUp(self):
        self.tm = TunnelManager(NetworkGuard(Config()))
        self.tm._profiles["a"] = parse_profile(URI+"security=tls")

    def test_offline(self):
        with patch("subprocess.Popen") as popen,self.assertRaises(OfflineModeError):
            self.tm.start("a")
        popen.assert_not_called()

    def test_kill(self):
        proc = MagicMock()
        proc.poll.return_value = None
        proc.wait.side_effect = [subprocess.TimeoutExpired("x",2),0]
        self.tm.pool["k"] = Process(proc,1000,True,0)
        self.tm.stop_all()
        proc.kill.assert_called_once()
        self.assertFalse(self.tm.pool)

    def test_stdin(self):
        self.tm.guard.switch(False)
        with patch.object(self.tm,"binary",return_value="xray"),patch("core.tunnel_manager.free_port",return_value=23456), \
            patch("subprocess.run",return_value=MagicMock(returncode=0)) as run,patch("subprocess.Popen") as proc, \
            patch.object(self.tm.guard,"ready",return_value=True):
            proc.return_value.poll.return_value = None
            self.tm.start("a")
            self.assertEqual(proc.call_args.args[0],["xray","run","-config","stdin:"])
            self.assertFalse(proc.call_args.kwargs["shell"])
            self.assertIn("-test",run.call_args.args[0])
            proc.return_value.stdin.write.assert_called_once()
            proc.return_value.stdin.__exit__.assert_called_once()
            self.tm.lock()
            self.assertFalse(self.tm.snapshot()[0])

    def test_limit(self):
        self.tm.guard.switch(False)
        self.tm.pool = {str(i):Process(MagicMock(),1,True,0) for i in range(3)}
        for p in self.tm.pool.values():
            p.proc.poll.return_value = None
        with self.assertRaisesRegex(ValueError,"три"):
            self.tm.start("a")

    def test_no_replace_on_locked_or_failed_write(self):
        with patch("core.tunnel_manager.atomic") as write:
            with self.assertRaises(ValueError):
                self.tm.change("socks5h://host:80")
            write.assert_not_called()
            self.tm._password = "test"
            write.side_effect = PermissionError
            with patch("core.crypto_store.encrypt",return_value=b"ciphertext"),self.assertRaises(PermissionError):
                self.tm.change("socks5h://host:80")
            self.assertEqual(len(self.tm.snapshot()[1]),1)
            self.assertEqual(write.call_args.args[1],b"ciphertext")

    def test_automatic_reap(self):
        proc = MagicMock()
        proc.poll.return_value = None
        self.tm.pool["k"] = Process(proc,1000,False,0,users=1)
        with patch("core.tunnel_manager.time.monotonic",return_value=121):
            self.tm.reap()
            proc.terminate.assert_not_called()
            self.tm.pool["k"].users = 0
            self.tm.reap()
            proc.terminate.assert_called_once()

    @unittest.skipUnless(importlib.util.find_spec("cryptography"),"cryptography")
    def test_store_restart(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as d:
            tm = TunnelManager(NetworkGuard(Config()),Path(d)/"tunnels.enc.json")
            pw = "test-only-password"
            tm.unlock(pw)
            tm.change("socks5h://test:private@example.org:1080")
            self.assertNotIn(b"private",tm.path.read_bytes())
            before = tm.snapshot()
            tm.lock()
            with self.assertRaises(ValueError):
                tm.unlock("incorrect")
            tm.unlock(pw)
            self.assertEqual(before,tm.snapshot())
