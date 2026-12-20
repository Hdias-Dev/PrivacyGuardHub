from dataclasses import replace
import unittest
from core.apps_hub import load,allowed
from core.network_guard import NetworkGuard,OfflineModeError
from core.config import Config
from core.apps_hub import open_site


class CatalogTests(unittest.TestCase):
    def test_catalog(self):
        apps = load()
        self.assertEqual(len(apps),36)
        self.assertEqual(len({a.category for a in apps}),10)
        a = apps[0]
        self.assertFalse(allowed(replace(a,official_url="https://www.torproject.org.example.net/")))
        self.assertFalse(allowed(replace(a,official_url="http://www.torproject.org/")))
        with self.assertRaises(OfflineModeError):
            open_site(a,NetworkGuard(Config()))
