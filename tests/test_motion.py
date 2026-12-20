"""Проверка прокрутки без графического сеанса."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from gui.motion import Wheel, approach


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.widget = MagicMock()
        self.widget.yview.return_value = (0.,.2)
        self.widget.winfo_height.return_value = 420
        self.widget.winfo_toplevel.return_value.cfg.animations = True
        self.widget.after.return_value = "unique"
        self.wheel = Wheel(self.widget)
        self.down = SimpleNamespace(num=5,state=0)

    def test_merge_and_cancel(self):
        with patch("gui.motion.monotonic",return_value=1.):
            self.assertEqual(self.wheel.push(self.down),"break")
            self.wheel.push(self.down)
            self.assertAlmostEqual(self.wheel.goal,.08)
            self.widget.after.assert_called_once()
            self.wheel.reset()
            self.widget.after_cancel.assert_called_once_with("unique")

    def test_disabled(self):
        self.widget.winfo_toplevel.return_value.cfg.animations = False
        self.wheel.push(self.down)
        self.widget.after.assert_not_called()
        self.assertAlmostEqual(self.widget.yview_moveto.call_args.args[0],.04)

    def test_decay(self):
        halfway = approach(.2,.8,.05)
        self.assertAlmostEqual(approach(halfway,.8,.05),approach(.2,.8,.1))

    def test_boundary(self):
        self.widget.yview.return_value=(.8,1.)
        self.wheel.push(self.down)
        self.assertAlmostEqual(self.wheel.goal,.8)
        self.widget.after.assert_not_called()

    def test_routing_above_card_and_over_toolbar(self):
        from gui.motion import route_wheel
        root = MagicMock()
        catalog = SimpleNamespace(_pg_wheel=self.wheel, master=root)
        card = SimpleNamespace(master=SimpleNamespace(master=catalog))
        root.winfo_containing.return_value = card
        for num,delta in ((5,0),("??",-120)):
            event = SimpleNamespace(num=num,delta=delta,state=16,widget="tk",x_root=20,y_root=30)
            self.assertEqual(route_wheel(root,event),"break")
        self.assertAlmostEqual(self.wheel.goal,.08)
        self.widget.after.assert_called_once()
        self.widget.winfo_ismapped.return_value=False
        self.assertIsNone(route_wheel(root,event))

    def test_small_linux_delta(self):
        with patch("gui.motion.sys.platform","linux"):
            self.wheel.push(SimpleNamespace(num="??",state="??",delta=-1))
            self.assertAlmostEqual(self.wheel.goal,.04)
