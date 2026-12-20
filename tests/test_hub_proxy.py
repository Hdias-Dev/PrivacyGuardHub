"""Проверки выбора и отказа общего маршрута без подключения к публичным узлам."""
from pathlib import Path
from queue import Queue
from threading import Event
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch
import json
import httpcore

from core import geonode
from core.config import ACTIONS, Config
from core.network_guard import NetworkGuard, OfflineModeError
from core.navigation import open_default
from core.task_runner import TaskRunner, Token, UserError
from core.tunnel_manager import TunnelManager
from gui.app import App
from gui.task_status import ActivityBar, IDLE
from gui.views.tunnels_tab import Tunnels
from gui.widgets import RouteMenu


class HubProxyTests(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.routes = {"default":"direct","download":"b"*16,"url_tls":"direct"}
        self.guard = NetworkGuard(Config(offline_mode=False,action_routing=self.routes.copy()))
        self.tm = TunnelManager(self.guard,Path(folder)/"vault")
        self.tm._password = "for-tests-only"
        p = geonode.candidates(json.dumps({"data":[{"ip":"8.8.8.8","port":"1080","protocols":["socks5"]}]}))[0]
        self.key = p.id
        self.tm._profiles[p.id] = p
        self.tm._pins[p.id] = "9.9.9.9"

    def connect(self):
        with patch.object(self.guard,"get",return_value='{"ip":"9.9.9.9"}') as get:
            self.guard.set_hub_proxy(self.key,self.guard.epoch)
            get.assert_called_once_with(geonode.IP_ECHO,"default",self.key)

    def test_switch_and_restore_all_actions(self):
        g = self.guard
        resource = MagicMock()
        with g.track(resource,0):
            self.connect()
            resource.close.assert_called_once()
        for action in ACTIONS:
            self.assertEqual(g.route_id(action),self.key)
            with g.route(action) as (epoch,proxy):
                self.assertEqual(epoch,g.epoch)
                self.assertEqual(proxy,"socks5h://8.8.8.8:1080")
        self.assertEqual(g.config.action_routing,self.routes)
        with self.assertRaises(UserError),g.route("download","direct"):
            self.fail("Direct must not be used")
        with patch("webbrowser.open") as opened,self.assertRaises(UserError):
            open_default("https://example.org",g)
        opened.assert_not_called()
        with self.assertRaises(UserError):
            self.tm.change(None,self.key)
        with self.assertRaises(UserError):
            self.tm.refresh_free()
        g.set_hub_proxy("",g.epoch)
        for action in ACTIONS:
            self.assertEqual(g.route_id(action),self.routes.get(action,"direct"))

    def test_mismatch_revoked_or_offline_during_confirmation(self):
        g = self.guard
        for response in ('{"ip":"1.1.1.1"}','{}','bad'):
            with patch.object(g,"get",return_value=response),self.assertRaises(UserError):
                g.set_hub_proxy(self.key,0)
            self.assertEqual(g.hub_proxy,"")
        def offline(*args):
            g.switch(True)
            return '{"ip":"9.9.9.9"}'
        with patch.object(g,"get",side_effect=offline),self.assertRaises(OfflineModeError):
            g.set_hub_proxy(self.key,0)
        self.assertEqual(g.hub_proxy,"")
        self.assertEqual(g.config.action_routing,self.routes)

    def test_lock_and_offline_do_not_drop_to_direct(self):
        self.connect()
        g = self.guard
        g.switch(True)
        with self.assertRaises(OfflineModeError),g.route("leak_check"):
            self.fail("offline")
        g.switch(False)
        self.tm.lock()
        self.assertEqual(g.hub_proxy,self.key)
        with self.assertRaises(UserError),g.route("leak_check"):
            self.fail("locked")
        g.set_hub_proxy("",g.epoch)
        self.assertEqual(g.route_id("leak_check"),"direct")

    def test_real_httpx_socks5h_handshake_and_disconnect(self):
        g = self.guard
        body = b'{"ip":"9.9.9.9"}'
        reply = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body
        stream = httpcore.MockStream([b"\x05\x00",b"\x05\x00\x00\x01"+bytes(6),reply])
        with patch.object(httpcore.SyncBackend,"connect_tcp",return_value=stream) as dial, \
                patch.object(stream,"write",wraps=stream.write) as write:
            g.set_hub_proxy(self.key,0)
            self.assertEqual(write.call_args_list[0].args[0],b"\x05\x01\x00")
            self.assertEqual(write.call_args_list[1].args[0],b"\x05\x01\x00\x03\x0dapi.ipify.org\x01\xbb")
            self.assertEqual(dial.call_args.kwargs["host"],"8.8.8.8")
            self.assertEqual(dial.call_args.kwargs["port"],1080)
            dial.reset_mock()
            dial.side_effect = httpcore.ConnectError("proxy down")
            with self.assertRaises(UserError):
                g.get("https://example.org","download")
            self.assertEqual(dial.call_count,1)
            self.assertEqual(dial.call_args.kwargs["host"],"8.8.8.8")
            self.assertEqual(g.hub_proxy,self.key)

    def test_ui_offer_only_on_success_and_explicit_consent(self):
        tab = MagicMock(free_busy=False,unlocked=True,free_keys=set())
        tab.app.guard = self.guard
        tab.free_options = {"GeoNode test":self.key}
        tab.free_choice.get.return_value = "GeoNode test"
        tab.toggle_proxy.side_effect = lambda:Tunnels.toggle_proxy(tab)
        with patch("gui.views.tunnels_tab.confirm",side_effect=[True,False,True]) as consent:
            Tunnels.free_ips(tab,True)
            finish = tab.app.run.call_args.args[2]
            finish(geonode.FreeResult(0,0,0,2))
            tab.toggle_proxy.assert_not_called()
            finish(geonode.FreeResult(1,1,0,2))
            self.assertEqual(consent.call_count,2)
            self.assertEqual(tab.app.run.call_count,1)
            self.assertEqual(self.guard.hub_proxy,"")
            finish(geonode.FreeResult(1,1,0,2))
            self.assertEqual(tab.app.run.call_count,2)
            work,done = tab.app.run.call_args.args[1:]
            with patch.object(self.guard,"get",return_value='{"ip":"9.9.9.9"}'):
                done(work(Token(Queue())))
            self.assertEqual(self.guard.hub_proxy,self.key)
            self.assertFalse(tab.free_busy)

    def proxy_tab(self):
        app = MagicMock(closing=False, splash=None, callbacks={}, guard=self.guard)
        app.cfg.animations = True
        app.runner = TaskRunner()
        self.addCleanup(app.runner.close)
        app.activity = ActivityBar(app)
        app.run.side_effect = lambda *a, **kw: App.run(app, *a, **kw)
        app.after.side_effect = lambda ms, fn: "reset" if ms == 2000 else "poll"
        tab = MagicMock(app=app, free_busy=False, free_options={"GeoNode test": self.key})
        tab.free_choice.get.return_value = "GeoNode test"
        self.enterContext(patch("gui.views.tunnels_tab.confirm", return_value=True))
        return tab

    def test_proxy_progress_finishes_while_previous_connection_is_closing(self):
        tab = self.proxy_tab()
        app = tab.app
        closing, release = Event(), Event()
        old = MagicMock()

        def wait_for_release():
            closing.set()
            release.wait(5)

        old.close.side_effect = wait_for_release
        with self.guard.track(old, 0), patch.object(self.guard, "get", return_value='{"ip":"9.9.9.9"}'):
            try:
                Tunnels.toggle_proxy(tab)
                self.assertTrue(closing.wait(2))
                self.assertEqual(self.guard.hub_proxy, self.key)
                App.poll(app)
                self.assertFalse(app.activity.running, "Маршрут активен, но панель ждёт закрытия соединения")
                self.assertFalse(tab.free_busy)
                app.progress.stop.assert_called_once()
                app.status.configure.assert_called_with(text="Прокси подключён")
                app.after.assert_called_with(2000, app.activity._expire)
                app.activity._expire()
                app.status.configure.assert_called_with(text=IDLE)
                app.progress.set.assert_called_with(0)
                self.assertEqual(self.guard.route_id("default"), self.key)
            finally:
                release.set()
        old.close.assert_called_once()

    def test_cancel_while_verifying_proxy_does_not_switch_route(self):
        tab = self.proxy_tab()
        app = tab.app
        checking, release = Event(), Event()

        def verify(*args):
            checking.set()
            release.wait(5)
            return '{"ip":"9.9.9.9"}'

        with patch.object(self.guard, "get", side_effect=verify):
            Tunnels.toggle_proxy(tab)
            job = app.activity.current
            try:
                self.assertTrue(checking.wait(2))
                app.runner.cancel(job)
            finally:
                release.set()
            app.runner.futures[job].result(timeout=2)
        App.poll(app)
        self.assertFalse(self.guard.hub_proxy)
        self.assertFalse(tab.free_busy)
        self.assertFalse(app.activity.running)
        app.status.configure.assert_called_with(text=IDLE)
        app.toast.notify.assert_called_once_with("Отменено", True)

    def test_proxy_disconnect_resets_progress(self):
        self.connect()
        tab = self.proxy_tab()
        app = tab.app
        Tunnels.toggle_proxy(tab)
        app.runner.futures[app.activity.current].result(timeout=2)
        App.poll(app)
        self.assertEqual(self.guard.hub_proxy, "")
        self.assertFalse(tab.free_busy)
        app.status.configure.assert_called_with(text="Прокси отключён")
        app.activity._expire()
        app.status.configure.assert_called_with(text=IDLE)
        self.assertFalse(app.activity.running)

    def test_proxy_failure_clears_previous_search_notice(self):
        tab = self.proxy_tab()
        app = tab.app
        job = app.run("Поиск", lambda t: None, completion="Информация загружена")
        app.runner.futures[job].result(timeout=2)
        App.poll(app)
        with patch.object(self.guard, "get", return_value='{"ip":"1.1.1.1"}'):
            Tunnels.toggle_proxy(tab)
            app.runner.futures[app.activity.current].result(timeout=2)
        App.poll(app)
        self.assertFalse(self.guard.hub_proxy)
        self.assertFalse(tab.free_busy)
        self.assertFalse(app.activity.running)
        self.assertIsNone(app.activity.timer)
        app.status.configure.assert_called_with(text=IDLE)
        app.progress.set.assert_called_with(0)
        app.toast.notify.assert_called_once()
        self.assertTrue(app.toast.notify.call_args.args[1])

    def test_route_menu_restores_previous_override(self):
        menu = object.__new__(RouteMenu)
        menu.app = MagicMock(guard=self.guard)
        menu.widget = MagicMock()
        menu.previous = None
        menu.widget.get.return_value = "Direct"
        self.connect()
        menu.refresh({self.key:"proxy"})
        menu.widget.set.assert_called_with("proxy")
        menu.widget.get.return_value = "proxy"
        self.assertEqual(menu.get(),self.key)
        self.guard.set_hub_proxy("",self.guard.epoch)
        menu.refresh({self.key:"proxy"})
        menu.widget.set.assert_called_with("Direct")
