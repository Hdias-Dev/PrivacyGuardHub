import unittest
from core.host_audit import severity


class HostTests(unittest.TestCase):
    def test_bindings(self):
        for addr in ("0.0.0.0","::"):
            self.assertEqual(severity(addr,6379),"Critical")
        self.assertEqual(severity("127.0.0.1",445),"OK")
        self.assertEqual(severity("192.168.1.1",3389),"Warning")
