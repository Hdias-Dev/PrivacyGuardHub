"""GeoNode без обращения к внешним сервисам или сторонним прокси."""
from concurrent.futures import CancelledError
import json
from pathlib import Path
from threading import Event
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from core import geonode
from core.config import Config
from core.network_guard import NetworkGuard, OfflineModeError
from core.task_runner import UserError
from core.tunnel_manager import TunnelManager
from core.vless_parser import parse_profile
from gui.views.tunnels_tab import Tunnels


def listing(count=8):
    return json.dumps({"data":[{"ip":f"8.8.8.{i}", "port":"1080","protocols":["socks5"]}
                               for i in range(1,count+1)]})


class GeoNodeTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.guard = NetworkGuard(Config(offline_mode=False))
        self.tm = TunnelManager(self.guard, Path(tmp.name) / "vault")
        self.tm._password = "test-only-unlock"
        self.feed = listing()
        self.get = MagicMock(side_effect=lambda url,*args: self.feed if url==geonode.LIST_URL else json.dumps({"ip":"1.1.1.1"}))
        self.probe = MagicMock(side_effect=lambda host,port,epoch: host)
        self.guard.get = self.get
        self.guard.proxy_exit = self.probe

    def test_filtered_candidates(self):
        items = json.loads(listing(1))["data"]
        sample = items[0]
        bad = [dict(sample,ip=host) for host in ("127.0.0.1","192.168.1.1","10.0.0.1","169.254.169.254",
               "100.64.1.1","224.0.0.1","::1", "localhost","user@8.8.8.8",134744072,None)]
        bad += [dict(sample,ip="9.9.9.9",port=value) for value in (0,-1,65536,"8080/path",True,1.1)]
        bad += [dict(sample,ip="9.9.9.9",protocols=value) for value in ("socks5",["socks4"],None)]
        for item in bad:
            with self.assertRaises(UserError):
                geonode.candidates(json.dumps({"data":[item]}))
        profiles = geonode.candidates(json.dumps({"data":[sample,sample,dict(sample,port=2000)]}))
        self.assertEqual([p.uri for p in profiles],["socks5h://8.8.8.1:1080"])
        for payload in ("null","html","{}",'{"data":"error"}'):
            with self.assertRaises(UserError):
                geonode.candidates(payload)

    def test_distinct_exits_and_encrypted_roundtrip(self):
        self.probe.side_effect = [None,"1.1.1.1","9.9.9.1","9.9.9.1","9.9.9.2","9.9.9.3","9.9.9.4"]
        result = self.tm.refresh_free()
        self.assertEqual(result,geonode.FreeResult(4,4,0,7))
        self.assertEqual(self.probe.call_count,7)
        ids = self.tm.free_ids()
        self.assertEqual(len(ids),4)
        self.assertEqual({self.tm.binding(k)[1] for k in ids},{f"9.9.9.{i}" for i in range(1,5)})
        raw = self.tm.path.read_bytes()
        self.assertNotIn(b"8.8.8.",raw)
        self.assertNotIn(b"9.9.9.",raw)
        self.tm.lock()
        self.assertFalse(self.tm.free_ids())
        self.tm.unlock("test-only-unlock")
        self.assertEqual(ids,self.tm.free_ids())
        key = next(iter(ids))
        with self.guard.route("leak_check",key) as (_,proxy):
            self.assertTrue(proxy.startswith("socks5h://"))
        with self.assertRaises(UserError):
            self.tm.pin(key,"1.2.3.4")
        with self.assertRaises(UserError):
            self.tm.change("http://proxy.example:80",key)

    def test_recheck_and_prune_only_free(self):
        self.tm._profiles["a"*16] = parse_profile("http://private.example:80","a"*16)
        self.tm.refresh_free()
        old = list(self.tm.snapshot()[1])[1:]
        self.guard.config.action_routing["leak_check"] = old[0]
        self.get.reset_mock()
        self.probe.side_effect = [None,None,None,"8.8.8.2","9.9.9.9","9.9.9.9","8.8.8.4"]
        result = self.tm.refresh_free(False)
        self.assertEqual(result,geonode.FreeResult(2,0,2,7))
        self.assertEqual(self.tm.free_ids(),{old[1],old[3]})
        self.assertIn("a"*16,self.tm.snapshot()[1])
        self.assertTrue(all(c.args[0]==geonode.IP_ECHO for c in self.get.call_args_list))
        with self.assertRaises(UserError):
            with self.guard.route("leak_check"):
                self.fail("No Direct fallback")

    def test_full_pool_only_rechecks(self):
        self.tm.refresh_free()
        self.get.reset_mock()
        with patch("core.tunnel_manager.atomic") as write:
            self.assertEqual(self.tm.refresh_free(),geonode.FreeResult(4,0,0,4))
            write.assert_not_called()
        self.get.assert_called_once_with(geonode.IP_ECHO,"default","direct")

    def test_replenish_dead_slots_respects_combined_capacity(self):
        for i in range(9):
            key = f"{i:016x}"
            self.tm._profiles[key] = parse_profile(f"http://example.org:{i+1}",key)
        self.assertEqual(self.tm.refresh_free().total,1)
        self.probe.side_effect = [None,None,"9.9.9.9"]
        self.assertEqual(self.tm.refresh_free(),geonode.FreeResult(1,1,1,3))
        self.assertEqual(len(self.tm.snapshot()[1]),10)

    def test_temporary_outage_does_not_erase(self):
        self.tm.refresh_free()
        before = self.tm.path.read_bytes()
        self.probe.side_effect = [None]*8
        self.get.side_effect = [json.dumps({"ip":"1.1.1.1"}),UserError("service offline")]
        with self.assertRaises(UserError):
            self.tm.refresh_free(False)
        self.assertEqual(len(self.tm.free_ids()),4)
        self.assertEqual(before,self.tm.path.read_bytes())

    def test_locked_offline_and_cancelled(self):
        self.guard.switch(True)
        with self.assertRaises(OfflineModeError):
            self.tm.refresh_free()
        self.guard.switch(False)
        self.tm._password = ""
        with self.assertRaises(UserError):
            self.tm.refresh_free()
        self.get.assert_not_called()
        self.tm._password = "test-only"
        self.probe.side_effect = ["9.9.9.9",CancelledError()]
        with self.assertRaises(CancelledError):
            self.tm.refresh_free()
        self.assertFalse(self.tm.path.exists())

    def test_revoked_epoch_or_locked_during_probe(self):
        def toggle(*args):
            self.guard.switch(True)
            self.guard.switch(False)
            return "9.9.9.9"
        self.probe.side_effect = toggle
        with self.assertRaises(OfflineModeError):
            self.tm.refresh_free()
        self.probe.side_effect = lambda *args: self.tm.lock()
        with self.assertRaises(UserError):
            self.tm.refresh_free()
        self.assertFalse(self.tm.path.exists())

    def test_probe_isolated_and_fixed_target(self):
        g = NetworkGuard(Config(offline_mode=False))
        with patch("httpx.Client") as client, patch("httpx_socks.SyncProxyTransport.from_url") as transport:
            stream = client.return_value.stream
            res = stream.return_value.__enter__.return_value
            res.status_code = 200
            res.iter_raw.return_value = [b'{"ip":"9.9.',b'9.9"}\n']
            self.assertEqual(g.proxy_exit("8.8.8.8",1080,0),"9.9.9.9")
            transport.assert_called_once_with("socks5://8.8.8.8:1080", rdns=True, trust_env=False)
            client.assert_called_once_with(transport=transport.return_value, timeout=3.0,
                                           trust_env=False,follow_redirects=False)
            self.assertEqual(stream.call_args.args,("GET","https://api.ipify.org?format=json"))
            client.return_value.close.assert_called_once()
            for bad in (b'{"ip":"10.0.0.1"}',b"9.9.9.9",b"abc",b"x"*129,b"\xff"):
                res.iter_raw.return_value = [bad]
                self.assertIsNone(g.proxy_exit("8.8.8.8",1080,0))
            res.status_code = 302
            self.assertIsNone(g.proxy_exit("8.8.8.8",1080,0))
            from python_socks import ProxyError
            stream.side_effect = ProxyError("Malformed reply")
            self.assertIsNone(g.proxy_exit("8.8.8.8",1080,0))
            g.switch(True)
            with self.assertRaises(OfflineModeError):
                g.proxy_exit("8.8.8.8",1080,0)
            self.assertFalse(g.resources)

    def test_slow_candidate_skipped_then_next_can_be_saved(self):
        release = Event()
        started = Event()
        self.feed = listing(2)

        def probe(host, port, epoch):
            if host == "8.8.8.1":
                started.set()
                release.wait(5)
            return host

        self.probe.side_effect = probe
        try:
            with patch.object(geonode, "PROBE_SECONDS", .15):
                result = self.tm.refresh_free()
            self.assertTrue(started.is_set())
            self.assertEqual(result, geonode.FreeResult(1,1,0,2))
            self.assertEqual(set(self.tm._pins.values()), {"8.8.8.2"})
        finally:
            release.set()

    def test_search_budget_preserves_vault_on_incomplete_recheck(self):
        self.tm.refresh_free()
        original = self.tm.path.read_bytes()
        release = Event()
        self.probe.side_effect = lambda *args: release.wait(5)
        try:
            with patch.object(geonode, "SEARCH_SECONDS", .2), self.assertRaisesRegex(UserError, "времени"):
                self.tm.refresh_free(False)
            self.assertEqual(original, self.tm.path.read_bytes())
            self.assertEqual(len(self.tm.free_ids()),4)
        finally:
            release.set()

    def test_ui_requires_confirmation_before_network(self):
        tab = MagicMock(free_busy=False,unlocked=True)
        tab.app.guard = self.guard
        with patch("gui.views.tunnels_tab.confirm",return_value=False) as consent:
            Tunnels.free_ips(tab,True)
            consent.assert_called_once()
            tab.app.run.assert_not_called()
            consent.return_value = True
            Tunnels.free_ips(tab,True)
            tab.app.run.assert_called_once()
            Tunnels.free_ips(tab,True)
            tab.app.run.assert_called_once()


class GeoNodeAPITests(TestCase):
    """Реальное кодирование запросов HTTPX с локальным подставным транспортом."""
    def setUp(self):
        import httpx
        self.guard = NetworkGuard(Config(offline_mode=False))
        self.tm = TunnelManager(self.guard)
        self.sent = []
        self.status = 200
        self.body = {"total":9,"sessions":[{"country":"de","id":"private-id","domain":"private-domain"},
                                           {"country":"NL","port":"1234"},{"country":"not-a-code"}]}

        def reply(request):
            self.sent.append(request)
            return httpx.Response(self.status,headers={"Location":"https://example.org/"},
                                  stream=httpx.ByteStream(json.dumps(self.body).encode()))

        client = httpx.Client
        self.enterContext(patch("httpx.Client",side_effect=lambda **kw:
                                client(transport=httpx.MockTransport(reply),**kw)))

    def test_credentials_only_for_account(self):
        import base64
        summary = self.guard.geonode_sessions("test-user","test:password")
        self.assertEqual(summary,geonode.SessionSummary(9,("DE","NL")))
        self.assertNotIn("private",repr(summary))
        req = self.sent[0]
        self.assertEqual(req.method,"GET")
        self.assertEqual(str(req.url),"https://app-api.geonode.com/api/sessions/proxies?page=1&pageSize=4")
        expected = base64.b64encode(b"test-user:test:password").decode()
        self.assertEqual(req.headers["authorization"],"Basic "+expected)
        self.assertEqual(req.headers["accept"],"application/json")
        for url in (geonode.LIST_URL,geonode.IP_ECHO):
            self.guard.get(url,"default")
            self.assertNotIn("authorization",self.sent[-1].headers)
        self.assertFalse(self.guard.resources)

    def test_wrong_endpoint_rejected(self):
        for url in (geonode.IP_ECHO,geonode.LIST_URL,geonode.SESSIONS_URL+"&extra=1"):
            with self.assertRaises(UserError):
                self.guard._get(url,"default","direct",account_auth=object())
        self.assertFalse(self.sent)

    def test_no_retry_or_redirect(self):
        self.body = {"message":"private response"}
        for status in (301,302,307,401,403,407,411,429,466,500):
            self.sent.clear()
            self.status = status
            with self.assertRaises(UserError) as cause:
                self.guard.geonode_sessions("username","secret")
            self.assertNotIn("secret",str(cause.exception))
            self.assertNotIn("private",str(cause.exception))
            self.assertEqual(len(self.sent),1)
            self.assertFalse(self.guard.resources)

    def test_offline_invalid_and_public_route(self):
        self.guard.switch(True)
        with self.assertRaises(OfflineModeError):
            self.guard.geonode_sessions("test","test")
        self.guard.switch(False)
        for user,pw in (("","pw"),("x:y","pw"),("user",""),("user","a\nb")):
            with self.assertRaises(UserError):
                self.guard.geonode_sessions(user,pw)
        profile = geonode.candidates(listing(1))[0]
        self.tm._profiles[profile.id] = profile
        self.guard.config.action_routing["default"] = profile.id
        with self.assertRaisesRegex(UserError,"публичного"):
            self.guard.geonode_sessions("user","pw")
        self.assertFalse(self.sent)

    def test_invalid_sessions(self):
        for payload in (None,{},[],{"total":False,"sessions":[]},{"sessions":["invalid"],"total":1},
                        {"total":0,"sessions":[{}]},{"total":5,"sessions":[{}]*5}):
            with self.assertRaises(UserError):
                geonode.sessions(json.dumps(payload))
        self.assertEqual(geonode.sessions('{"total":0,"sessions":[]}'),geonode.SessionSummary(0,()))

    def test_ui_clears_password_and_discards_stale_response(self):
        tab = MagicMock(api_job="")
        tab.app.guard = self.guard
        tab.app.run.return_value = "job"
        tab.api_login.get.return_value = "user"
        tab.api_password.get.return_value = "pw"
        Tunnels.check_account(tab)
        tab.api_login.delete.assert_called_once_with(0,"end")
        tab.api_password.delete.assert_called_once_with(0,"end")
        work,done = tab.app.run.call_args.args[1:]
        result = work(MagicMock())
        self.guard.switch(True)
        done(result)
        self.assertEqual(tab.api_job,"")
        tab.api_info.configure.assert_called_with(text="Данные сеансов не получены")
