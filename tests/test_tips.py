import unittest
from core.tips import Tips
from core.paths import DATA


class TipsTests(unittest.TestCase):
    def test_cycle(self):
        tips = Tips()
        self.assertFalse(tips.fallback)
        rows = [tips.next() for _ in tips.rows]
        self.assertGreaterEqual(len(set(rows)),20)
        self.assertNotEqual(tips.next(),rows[-1])

    def test_fallback(self):
        self.assertTrue(Tips(DATA/"missing").fallback)
