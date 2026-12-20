"""Проверка загрузчика с потоками в памяти, без сети и установщиков."""
from concurrent.futures import CancelledError
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, MagicMock

from core.apps_hub import load
from core.config import Config
from core.downloads import manual, releases, save_package, validate_url, MAX_SIZE
from core.network_guard import NetworkGuard, OfflineModeError
from core.task_runner import Token, UserError


class DownloadTests(unittest.TestCase):
    def setUp(self):
        apps = {a.id:a for a in load()}
        self.app = apps["keepassxc"]
        self.guard = NetworkGuard(Config(offline_mode=False))
        self.token = Token(Queue())
        self.url = "https://github.com/keepassxreboot/keepassxc/releases/download/test/fixture.zip"
        self.data = b"test archive content"
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.item = manual(self.app,self.url,self.sha)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name)/self.item.name
        self.client = MagicMock()
        self.res = self.client.stream.return_value.__enter__.return_value
        self.res.status_code = 200
        self.res.headers = {"content-length":str(len(self.data))}
        self.res.iter_raw.return_value = [self.data[:5],self.data[5:]]

    @contextmanager
    def transport(self,*args,**kwargs):
        yield self.guard.epoch,self.client

    def save(self):
        with patch.object(self.guard,"transport",self.transport):
            return save_package(self.app,self.item,self.dest,self.guard,"direct",self.token)

    def test_digest_and_existing(self):
        self.assertEqual(self.save(),self.sha)
        self.assertEqual(self.dest.read_bytes(),self.data)
        self.dest.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            self.save()
        self.assertEqual(self.dest.read_bytes(),b"existing")

    def test_wrong_digest(self):
        self.res.iter_raw.return_value = [b"a"*len(self.data)]
        with self.assertRaisesRegex(UserError,"SHA-256"):
            self.save()
        self.assertEqual(list(self.dest.parent.iterdir()),[])

    def test_redirect(self):
        self.res.status_code = 302
        self.res.headers = {"location":"https://other.invalid/file.zip"}
        with self.assertRaises(UserError):
            self.save()
        self.assertEqual(self.client.stream.call_count,1)
        self.assertFalse(self.dest.exists())

    def test_invalid_urls(self):
        for url in (self.url.replace("https:","http:"),self.url.replace("github.com","github.com.invalid"),
                    self.url.replace("keepassxreboot","unrelated"),self.url.replace("github.com","user@github.com"),
                    "https://objects.githubusercontent.com/fixture.zip",self.url.replace("test","%2e%2e")):
            with self.assertRaises(UserError):
                validate_url(self.app,url)
        validate_url(self.app,"https://release-assets.githubusercontent.com/file?signature=test",redirect=True)

    def test_api(self):
        data = {"assets":[{"state":"uploaded","size":len(self.data),"digest":"sha256:"+self.sha,
                           "browser_download_url":self.url,"name":self.dest.name}]}
        with patch.object(self.guard,"get",return_value=json.dumps(data)) as get:
            pkg, = releases(self.app,self.guard,"direct")
            self.assertEqual(pkg.sha256,self.sha)
            self.assertEqual(pkg.size,len(self.data))
            self.assertEqual(get.call_args.args[1],"download")

    def test_html_truncation_and_size(self):
        for headers in ({"content-type":"text/html"},{"content-length":str(MAX_SIZE+1)},{"content-length":"123"}):
            self.res.headers = headers
            with self.assertRaises(UserError):
                self.save()
            self.assertFalse(list(self.dest.parent.iterdir()))

    def test_offline(self):
        self.guard.switch(True)
        with self.assertRaises(OfflineModeError):
            self.save()
        self.client.stream.assert_not_called()

    def test_interruption(self):
        for error in (OfflineModeError,CancelledError):
            def blocks():
                yield self.data[:3]
                if error is OfflineModeError:
                    self.guard.switch(True)
                else:
                    self.token.stop.set()
                yield self.data[3:]
            self.guard.switch(False)
            self.res.iter_raw.return_value = blocks()
            with self.assertRaises(error):
                self.save()
            self.assertFalse(list(self.dest.parent.iterdir()))
