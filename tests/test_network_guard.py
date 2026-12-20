import ast
from pathlib import Path
import unittest
from core.config import Config
from core.network_guard import NetworkGuard, OfflineModeError
from core.tunnel_manager import TunnelManager


class GuardTests(unittest.TestCase):
    def test_priority(self):
        g = NetworkGuard(Config())
        for route in ("","direct","unknown"):
            with self.assertRaises(OfflineModeError):
                g.get("https://example.org","leak_check",route)
        g.switch(False)
        epoch = g.epoch
        g.switch(True)
        g.switch(False)
        with self.assertRaises(OfflineModeError):
            g.ensure_online(epoch)

    def test_closed_route(self):
        g = NetworkGuard(Config(offline_mode=False,action_routing={"default":"a"*16}))
        TunnelManager(g)
        with self.assertRaisesRegex(ValueError,"недоступен"):
            with g.route("url_tls"):
                self.fail("unexpected route")

    def test_architecture(self):
        for file in Path("core").glob("*.py"):
            tree = ast.parse(file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node,ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name,("tkinter","customtkinter","PIL.ImageTk"))
                        if alias.name=="httpx":
                            self.assertEqual(file.stem,"network_guard")
                if isinstance(node,ast.keyword) and node.arg=="shell":
                    self.assertIs(node.value.value,False)

    def test_client_isolation(self):
        import sys
        from unittest.mock import MagicMock,patch
        http = MagicMock()
        http.Client.return_value.stream.return_value.__enter__.return_value.iter_raw.return_value = [b"192.0.2.1"]
        g = NetworkGuard(Config(offline_mode=False))
        with patch.dict(sys.modules,{"httpx":http,"httpx_socks":MagicMock()}):
            self.assertEqual(g.get("https://example.org","default"),"192.0.2.1")
            self.assertFalse(http.Client.call_args.kwargs["trust_env"])
            self.assertFalse(http.Client.call_args.kwargs["follow_redirects"])
            http.Client.return_value.close.assert_called_once()

    def test_proxy_transport(self):
        import sys
        from unittest.mock import MagicMock,patch
        from core.vless_parser import parse_profile
        g = NetworkGuard(Config(offline_mode=False))
        tm = TunnelManager(g)
        http = MagicMock()
        socks = MagicMock()
        with patch.dict(sys.modules,{"httpx":http,"httpx_socks":socks}):
            tm._profiles["x"] = parse_profile("socks5h://example.org:1080")
            g.get("https://example.org","default","x")
            transport = socks.SyncProxyTransport.from_url
            transport.assert_called_once_with("socks5://example.org:1080", rdns=True, trust_env=False)
            self.assertIs(http.Client.call_args.kwargs["transport"], transport.return_value)
