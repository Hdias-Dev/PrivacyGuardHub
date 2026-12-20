"""Проверка 2IP на границе сетевого шлюза и в обработчиках экрана."""
import json
from concurrent.futures import CancelledError
from queue import Queue
from unittest import TestCase
from unittest.mock import MagicMock, call, patch

from core.config import Config
from core.ip_check import GEO_URL, IPInfo, check_ip
from core.network_guard import NetworkGuard, OfflineModeError
from core.task_runner import Token, UserError
from gui.task_status import INFO_READY
from gui.views.ip_check_view import IPCheckView


class IPCheckTests(TestCase):
    def setUp(self):
        self.token = Token(Queue())
        self.guard = NetworkGuard(Config(offline_mode=False))
        self.geo = {"ip": "1.1.1.1", "country": "Australia", "country_rus": "Австралия",
                    "city": "Sydney", "region_rus": "Новый Южный Уэльс",
                    "latitude": "-33.86882", "longitude": 151.2093}
        self.network = {"ip": self.geo["ip"], "name_ripe": "Example", "as": "13335"}
        self.get = MagicMock(side_effect=[json.dumps(self.geo), json.dumps(self.network)])
        self.guard.get = self.get

    def lookup(self, value=""):
        return check_ip(self.guard, value, "profile", self.token, 0)

    def test_exit_then_provider_same_ip_and_route(self):
        info = self.lookup("  ")
        self.assertEqual(self.get.call_args_list, [
            call("https://api.2ip.ua/geo.json?ip=", "leak_check", "profile"),
            call("https://api.2ip.ua/provider.json?ip=1.1.1.1", "leak_check", "profile")])
        self.assertEqual(info.country, "Австралия")
        self.assertEqual(info.coordinates, "-33.8688, 151.2093")
        self.assertEqual(info.city, "Sydney")
        self.assertEqual(info.provider, "Example")
        self.assertIn("AS13335", info.summary())
        self.assertNotIn("profile", info.summary())
        self.assertEqual(self.token.last, 1000)

    def test_explicit_ipv4(self):
        self.assertEqual(self.lookup(" 1.1.1.1 ").ip, "1.1.1.1")
        self.assertEqual(self.get.call_args_list[0].args[0], GEO_URL + "1.1.1.1")

    def test_ipv6_normalized_geo_only(self):
        self.get.side_effect = [json.dumps({"ip": "2001:4860:4860::8844", "country_code": "US"})]
        info = self.lookup("2001:4860:4860:0:0:0:0:8844")
        self.assertEqual(info.country, "US")
        self.assertIn("IPv6", info.note)
        self.get.assert_called_once_with(GEO_URL + info.ip, "leak_check", "profile")

    def test_validation_before_sending(self):
        for value in ("example.org", "https://example.org", "1.1.1.1&ip=9.9.9.9", "127.0.0.1",
                      "192.168.0.1", "169.254.169.254", "0.0.0.0", "224.0.0.1", "100.64.0.1",
                      "1.1.1.1:443", "1.1.1.1/24", "::1", "fe80::1", "ff02::1",
                      "2001:4860:4860::8844%eth0", "1.1.1.1,8.8.8.8"):
            with self.subTest(value=value), self.assertRaises(UserError):
                self.lookup(value)
        self.get.assert_not_called()

    def test_bad_response_or_mismatched_ip_stops_lookup(self):
        for raw in ("<html>", "null", "[]", "{}", '{"error":"secret"}', '{"ip":42}',
                    '{"ip":"127.0.0.1"}', '{"ip":"9.9.9.9"}'):
            self.get.reset_mock()
            self.get.side_effect = [raw]
            with self.subTest(raw=raw), self.assertRaises(UserError) as error:
                self.lookup("1.1.1.1")
            self.assertNotIn("secret", str(error.exception))
            self.get.assert_called_once()

    def test_partial_reply_does_not_mix_networks(self):
        for reply in (json.dumps(dict(self.network, ip="8.8.8.8")), "null", UserError("unavailable")):
            self.get.side_effect = [json.dumps(self.geo), reply]
            result = self.lookup()
            self.assertTrue(result.note)
            self.assertFalse(result.asn or result.provider)
            self.assertEqual(result.ip, self.geo["ip"])

    def test_ignore_invalid_fields(self):
        geo = dict(self.geo, latitude="nan", city="x\nspoofed", region_rus=["x"])
        network = dict(self.network, name_rus="X" * 400, **{"as": "AS-1"})
        self.get.side_effect = [json.dumps(geo), json.dumps(network)]
        info = self.lookup()
        self.assertEqual((info.city, info.region, info.asn, info.coordinates), ("", "", "", ""))
        self.assertEqual(info.provider, "Example")

    def test_offline_prevents_sending_and_invalidates_old_request(self):
        self.guard.switch(True)
        with self.assertRaises(OfflineModeError):
            self.lookup()
        self.guard.switch(False)
        with self.assertRaises(OfflineModeError):
            self.lookup()
        self.get.assert_not_called()

    def test_change_during_geo_prevents_second_request(self):
        def changed(*args):
            self.guard.switch(True)
            self.guard.switch(False)
            return json.dumps(self.geo)
        self.get.side_effect = changed
        with self.assertRaises(OfflineModeError):
            self.lookup()
        self.get.assert_called_once()

    def test_cancellation_and_offline_are_not_partial_success(self):
        for error in (CancelledError(), OfflineModeError()):
            self.get.side_effect = [json.dumps(self.geo), error]
            with self.assertRaises(type(error)):
                self.lookup()
        self.token.stop.set()
        self.get.reset_mock()
        with self.assertRaises(CancelledError):
            self.lookup()
        self.get.assert_not_called()

    def test_rate_limit_in_transport(self):
        guard = NetworkGuard(Config(offline_mode=False))
        with patch("httpx.Client") as client:
            response = client.return_value.stream.return_value.__enter__.return_value
            response.status_code = 429
            with self.assertRaisesRegex(UserError, "лимит 2IP"):
                check_ip(guard, "", "direct", self.token, 0)
            client.return_value.stream.assert_called_once()
            self.assertFalse(client.call_args.kwargs["follow_redirects"])

    def test_view_uses_queue_and_does_not_copy_automatically(self):
        view = MagicMock(checking=False)
        view.app.guard = self.guard
        view.route.get.return_value = "profile"
        view.address.get.return_value = "1.1.1.1"
        view.cells = [MagicMock() for _ in IPInfo("").fields()]
        IPCheckView.start(view)
        IPCheckView.start(view)
        view.app.run.assert_called_once()
        job = view.app.run.call_args
        self.assertEqual(job.kwargs["completion"], INFO_READY)
        self.assertEqual(job.kwargs["route"], "profile")
        self.get.assert_not_called()
        result = job.args[1](self.token)
        IPCheckView.finish(view, result)
        self.assertFalse(view.checking)
        view.title.configure.assert_called_with(text="1.1.1.1")
        view.app.clipboard_append.assert_not_called()
        IPCheckView.copy(view)
        view.app.clipboard_append.assert_called_once_with(result.summary())
        IPCheckView.start(view)
        IPCheckView.finish(view)
        self.assertIsNone(view.result)
        view.copy_button.configure.assert_called_with(state="disabled")
        view.submit.configure.assert_called_with(state="normal")
