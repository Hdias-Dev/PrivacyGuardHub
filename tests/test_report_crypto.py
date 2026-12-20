import importlib.util
import json
import unittest
from core.models import Finding,AuditSnapshot
from core.report import score,render,export,read_encrypted
from core.crypto_store import encrypt,decrypt
from tempfile import TemporaryDirectory
from pathlib import Path


class ReportTests(unittest.TestCase):
    def test_index(self):
        s = AuditSnapshot([Finding("Critical","a"),Finding("Warning","b"),Finding("Info","c")])
        self.assertEqual(json.loads(render(s,"json"))["score"],73)
        s.findings *= 5
        self.assertEqual(score(s),0)

    @unittest.skipUnless(importlib.util.find_spec("cryptography"),"cryptography")
    def test_crypto(self):
        pw = "test-only-password"
        blob = encrypt(b"abc",pw,"report")
        self.assertEqual(decrypt(blob,pw,"report"),b"abc")
        for password,purpose in ((pw,"tunnels"),("wrong","report")):
            with self.assertRaises(ValueError):
                decrypt(blob,password,purpose)
        obj = json.loads(blob)
        obj["n"] = 2**40
        with self.assertRaises(ValueError):
            decrypt(json.dumps(obj).encode(),pw,"report")
        with TemporaryDirectory() as d:
            p = Path(d)/"audit.pghub.enc"
            snapshot = AuditSnapshot()
            export(p,snapshot,pw)
            self.assertEqual(read_encrypted(p,pw),render(snapshot))
