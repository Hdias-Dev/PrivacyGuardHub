import json
import unittest
from core.vless_parser import parse_profile,build_xray_config

URI = "vless://00000000-0000-4000-8000-000000000001@example.org:443?"


class ParserTests(unittest.TestCase):
    def test_transports(self):
        for net in ("tcp","grpc","ws","xhttp"):
            p = parse_profile(URI+"type="+net+"&security=tls&allowInsecure=1")
            data = build_xray_config(p,12345)
            self.assertTrue(p.warnings)
            self.assertNotIn("allowInsecure",json.dumps(data))
            inbound = data["inbounds"][0]
            self.assertEqual(inbound["listen"],"127.0.0.1")
            self.assertFalse(inbound["settings"]["udp"])
            self.assertNotIn("example.org",repr(p))

    def test_invalid(self):
        for u in ("http://host:0","socks5://bad:65536","vless://bad@host:80","ftp://server:21",
                  URI+"security=reality",URI+"type=ws&type=tcp",URI+"type=invalid",URI+"flow=bad"):
            with self.assertRaises(ValueError):
                parse_profile(u)

    def test_proxy(self):
        self.assertTrue(parse_profile("http://x:80").warnings)
        self.assertTrue(parse_profile("socks5://x:80").warnings)
        self.assertEqual(parse_profile("socks5h://user:pw@[::1]:8080").host,"::1")

    def test_reality(self):
        p = parse_profile(URI+"security=reality&pbk="+"A"*43+"&sni=example.org&sid=aa")
        self.assertEqual(build_xray_config(p,4000)["outbounds"][0]["streamSettings"]["realitySettings"]["shortId"],"aa")
