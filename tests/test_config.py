import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from core.config import Config


class ConfigTests(unittest.TestCase):
    def test_roundtrip(self):
        with TemporaryDirectory() as d:
            path = Path(d)/"Новая папка"/"config.json"
            self.assertTrue(Config.load(path).offline_mode)
            cfg = Config(animations=False)
            cfg.save(path)
            self.assertEqual(cfg,Config.load(path))
            path.write_text("{",encoding="utf-8")
            with self.assertRaises(ValueError):
                Config.load(path)

    def test_reject(self):
        for cfg in (Config(ipv6="http://server"),Config(offline_mode=1),Config(interval=0),
                    Config(action_routing={"default":"socks5://example.com:1"})):
            with self.assertRaises(ValueError):
                cfg.validate()
