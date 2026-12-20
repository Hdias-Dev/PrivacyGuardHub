import unittest
from unittest.mock import patch
from core.leak_check import audit,Adapter
from core.network_guard import NetworkGuard
from core.config import Config


class LeakTests(unittest.TestCase):
    @patch("core.leak_check.interfaces",return_value=[Adapter("wg0",True,True,("10.0.0.1",))])
    @patch("core.leak_check.resolvers",return_value=["127.0.0.53"])
    def test_offline(self,*mocks):
        guard = NetworkGuard(Config())
        with patch.object(guard,"get") as get:
            self.assertEqual(audit(guard)[1]["VPN"],"wg0")
            get.assert_not_called()

    @patch("core.leak_check.interfaces",return_value=[Adapter("wg0",True,True,("10.0.0.1",))])
    @patch("core.leak_check.resolvers",return_value=[])
    def test_v6(self,*mocks):
        guard = NetworkGuard(Config(offline_mode=False))
        with patch.object(guard,"get",side_effect=["192.0.2.1","2001:db8::1","{}"]):
            self.assertTrue(any("IPv6" in f.message for f in audit(guard)[2]))
