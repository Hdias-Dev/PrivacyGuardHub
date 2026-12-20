"""Проверки автоматического режима GeoNode без внешних запросов."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import MagicMock, patch

from core import geonode
from core.config import Config
from core.free_proxy import CHANGED, DOWN, SLOW, FreeProxy, Health
from core.network_guard import NetworkGuard, OfflineModeError
from core.task_runner import Token, UserError
from core.tunnel_manager import TunnelManager
from gui.views.tunnels_tab import Tunnels


class AutomaticProxyTests(TestCase):
    """Настоящие маршруты и зашифрованное хранилище с подставным транспортом."""
    def setUp(self) -> None:
        self.guard = NetworkGuard(Config(offline_mode=False))
        self.tm = TunnelManager(self.guard, Path(self.enterContext(TemporaryDirectory())) / "vault")
        self.tm._password = "test-only-unlock"
        self.session = FreeProxy(self.tm)
        self.raw = json.dumps({"data": [{"ip": f"8.8.8.{i}", "port": 1080, "protocols": ["socks5"]}
                                        for i in range(1, 8)]})
        self.fetch = self.enterContext(patch.object(self.guard, "get",
            side_effect=lambda url, *_: self.raw if url == geonode.LIST_URL else '{"ip":"1.1.1.1"}'))
        self.probe = self.enterContext(patch.object(self.guard, "proxy_exit", return_value="9.9.9.1"))

    def start(self) -> str:
        self.session.connect(0)
        self.assertEqual(self.guard.epoch, 1)
        return self.guard.hub_proxy

    def test_first_success_and_stable_checks(self) -> None:
        self.probe.side_effect = [None, "1.1.1.1", "9.9.9.1", "9.9.9.1"]
        active = self.start()
        self.assertEqual(self.probe.call_count, 3)
        self.assertEqual(self.tm.free_ids(), {active})
        self.assertNotIn(b"9.9.9.1", self.tm.path.read_bytes())
        revision = self.tm.revision
        result = self.session.check(1)
        self.assertEqual((result.ip, result.previous, result.reason), ("9.9.9.1", "", ""))
        self.probe.assert_called_with("8.8.8.3", 1080, 1, active_key=active)
        self.assertEqual((self.tm.revision, self.guard.epoch), (revision, 1))
        self.assertEqual(self.fetch.call_count, 2)

    def test_deadline_and_late_probe_cannot_undo_switch(self) -> None:
        old = self.start()
        release = Event()
        finished = Event()

        def slow(host: str, *args: object, **kwargs: object) -> str:
            if host == "8.8.8.1":
                release.wait(1)
                finished.set()
                return "9.9.9.1"
            return "9.9.9.2"

        self.probe.side_effect = slow
        try:
            with patch("core.free_proxy.MAX_DELAY", .08):
                result = self.session.check(1)
        finally:
            release.set()
        self.assertTrue(finished.wait(1))
        self.assertEqual((result.reason, result.previous, result.ip), (SLOW, "9.9.9.1", "9.9.9.2"))
        self.assertNotEqual(self.guard.hub_proxy, old)
        self.assertEqual(self.guard.epoch, 2)
        self.assertEqual(self.tm.binding(self.guard.hub_proxy)[1], result.ip)
        self.assertEqual(self.fetch.call_count, 2)

    def test_two_second_threshold(self) -> None:
        self.start()
        self.probe.side_effect = ["9.9.9.1", "9.9.9.2"]
        with patch("core.free_proxy.monotonic", side_effect=[0, 2, 2, 2.25]):
            result = self.session.check(1)
        self.assertEqual((result.reason, result.ms), (SLOW, 250))

    def test_reject_same_exit_block_direct_then_retry_next(self) -> None:
        active = self.start()
        self.probe.side_effect = [None, "9.9.9.1", None, "9.9.9.3"]
        first = self.session.check(1)
        self.assertEqual((first.reason, first.ip), (DOWN, ""))
        self.assertEqual(self.guard.route_id("download"), active)
        with self.assertRaises(UserError), self.guard.route("download"):
            self.fail("Доступ должен быть приостановлен")
        result = self.session.check(1)
        self.assertEqual(result.ip, "9.9.9.3")
        self.assertFalse(self.guard.hub_unavailable)
        self.assertEqual(self.fetch.call_count, 2)

    def test_unexpected_ip_no_spares_and_recovery(self) -> None:
        old = self.start()
        self.session.pending.clear()
        self.probe.side_effect = ["9.9.9.8", "9.9.9.1"]
        self.assertEqual(self.session.check(1).reason, CHANGED)
        self.assertTrue(self.guard.hub_unavailable)
        self.assertEqual(self.session.check(1).ip, "9.9.9.1")
        self.assertFalse(self.guard.hub_unavailable)
        self.assertEqual(self.guard.hub_proxy, old)
        self.assertEqual(self.fetch.call_count, 2)

    def test_refresh_list_only_via_active(self) -> None:
        old = self.start()
        self.session.reload_at = 0
        self.session.check(1)
        self.fetch.assert_called_with(geonode.LIST_URL, "default", old)
        self.assertEqual(self.guard.hub_proxy, old)

    def test_storage_limit_and_manual_profiles(self) -> None:
        self.tm.change("http://private.example:8080")
        manual = next(iter(self.tm.snapshot()[1]))
        self.start()
        for i in range(2, 6):
            self.probe.side_effect = [None] * (2 * (i - 1) - 1) + [f"9.9.9.{i}"]
            for _ in range(i - 1):
                result = self.session.check(self.guard.epoch)
                if result.ip:
                    break
            self.assertEqual(result.ip, f"9.9.9.{i}")
        self.assertEqual(len(self.tm.free_ids()), 4)
        self.assertIn(manual, self.tm.snapshot()[1])

    def test_failed_write_preserves_previous_route(self) -> None:
        active = self.start()
        previous = self.tm.path.read_bytes()
        self.probe.side_effect = [None, "9.9.9.2"]
        with patch("core.tunnel_manager.atomic", side_effect=PermissionError), self.assertRaises(PermissionError):
            self.session.check(1)
        self.assertEqual(self.tm.path.read_bytes(), previous)
        self.assertEqual(self.guard.hub_proxy, active)
        self.assertEqual(self.tm.free_ids(), {active})
        self.assertTrue(self.guard.hub_unavailable)

    def test_offline_during_replacement(self) -> None:
        old = self.start()

        def offline(host: str, *args: object, **kwargs: object) -> str | None:
            if host == "8.8.8.1":
                return None
            self.guard.switch(True)
            return "9.9.9.2"

        self.probe.side_effect = offline
        with self.assertRaises(OfflineModeError):
            self.session.check(1)
        self.assertEqual(self.guard.hub_proxy, old)
        self.assertEqual(self.tm.free_ids(), {old})
        with self.assertRaises(OfflineModeError):
            self.session.check(self.guard.epoch)
        self.assertEqual(self.probe.call_count, 3)

    def test_disconnect_and_lock_revoke_pending_checks(self) -> None:
        self.start()
        self.guard.set_hub_proxy("", 1)
        with self.assertRaises(OfflineModeError):
            self.session.check(1)
        self.tm.lock()
        with self.assertRaises(UserError):
            self.session.connect(self.guard.epoch)
        self.assertEqual(self.probe.call_count, 1)

    def test_timer_single_quiet_task_and_notice(self) -> None:
        self.start()
        tab = MagicMock(unlocked=True, free_busy=False, watch_timer="", watch_job="", watch_warning=False)
        tab.app.guard = self.guard
        tab.app.closing = False
        tab.session = self.session
        tab.app.run.return_value = "ping"
        tab.after.return_value = "timer"
        tab.watch_tick.side_effect = lambda: Tunnels.watch_tick(tab)
        tab.show_health.side_effect = lambda result: Tunnels.show_health(tab, result)
        Tunnels.sync_watch(tab)
        tab.after.assert_called_once_with(5000, tab.watch_tick)
        tab.watch_tick()
        tab.watch_tick()
        tab.app.run.assert_called_once()
        self.assertTrue(tab.app.run.call_args.kwargs["quiet"])
        _, work, done = tab.app.run.call_args.args
        self.probe.side_effect = [TimeoutError, "9.9.9.2"]
        done(work(MagicMock(spec=Token)))
        msg = tab.app.toast.notify.call_args.args[0]
        for part in (SLOW, "9.9.9.1", "9.9.9.2"):
            self.assertIn(part, msg)
        self.assertFalse(tab.watch_job)
        tab.watch_tick()
        Tunnels.stop_watch(tab)
        tab.app.runner.cancel.assert_called_once_with("ping")
        tab.after_cancel.assert_called_once_with("timer")

    def test_single_warning_then_recovery_notice(self) -> None:
        self.start()
        tab = MagicMock(unlocked=True, watch_warning=False)
        tab.app.guard = self.guard
        for _ in range(3):
            Tunnels.show_health(tab, Health(1, "", 2000, SLOW, "9.9.9.1"))
        tab.app.toast.notify.assert_called_once()
        Tunnels.show_health(tab, Health(1, "9.9.9.1", 350))
        self.assertIn("восстановлена", tab.app.toast.notify.call_args.args[0])
