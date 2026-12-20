import unittest
from unittest.mock import patch
from core.vpn_watchdog import Watchdog
from core.network_guard import NetworkGuard
from core.config import Config
from core.leak_check import Adapter


class WatchTests(unittest.TestCase):
    def test_sequence(self):
        watch = Watchdog(NetworkGuard(Config()),"wg0")
        up = [Adapter("wg0",True,True,())]
        with patch("core.vpn_watchdog.interfaces",side_effect=[up,[],[],up,up]), \
             patch.object(watch.guard,"get",side_effect=["192.0.2.1","192.0.2.2"]):
            self.assertFalse(watch.tick())
            self.assertEqual(watch.tick()[0].severity,"Critical")
            self.assertFalse(watch.tick())
            watch.guard.switch(False)
            watch.tick()
            self.assertEqual(watch.tick()[0].severity,"Warning")
            watch.stop()
            self.assertFalse(watch.tick())
