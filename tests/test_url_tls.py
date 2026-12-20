import unittest
from core.url_tls import audit,analyze
from core.config import Config
from core.network_guard import NetworkGuard,OfflineModeError


class URLTests(unittest.TestCase):
    def test_analyze(self):
        self.assertGreaterEqual(len(analyze("http://user@раypal.example/login")[2]),4)
        self.assertTrue(analyze("https://[::1]")[2])
        self.assertFalse(analyze("https://example.org")[2])
        with self.assertRaises(ValueError):
            analyze("file:///etc/hosts")

    def test_offline(self):
        with self.assertRaises(OfflineModeError):
            audit("https://example.org",NetworkGuard(Config()))
