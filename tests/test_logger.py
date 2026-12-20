import logging
import unittest
from core.logger import SafeFilter


class LoggerTests(unittest.TestCase):
    def test_no_payload(self):
        for msg in ("vless://secret","pbk=abc sid=test","/home/name/config","%s", "START"):
            r = logging.LogRecord("test",20,"",1,msg,("secret",),None)
            r.exc_text = "password"
            SafeFilter().filter(r)
            self.assertIn(logging.Formatter().format(r),("REDACTED","START"))
