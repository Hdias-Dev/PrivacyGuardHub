"""Даты, локальный список ящиков и заголовки тестового письма."""
import unittest
from datetime import date
from email.utils import formatdate
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from core.mail import Book, CUSTOM, Mailbox, PROVIDERS, Request, normalize, portal
from core.navigation import site_url
from core.personas import generate, COUNTRIES
from core.task_runner import UserError


class GeneratorTests(unittest.TestCase):
    def test_calendar_boundaries(self):
        for today in (date(2024,2,29),date(2025,2,28),date(2025,3,1),date(2026,1,1)):
            for name in COUNTRIES:
                for age in (18,19,20,100):
                    for endpoint in (lambda n:0,lambda n:n-1):
                        with patch("core.personas.randbelow",side_effect=endpoint):
                            data = generate(name,age,today)
                        d = data.birthday
                        self.assertEqual(age,today.year-d.year-((today.month,today.day)<(d.month,d.day)))
                        self.assertIn(data.city,COUNTRIES[name][2].split())
                        self.assertIn("Вымышленный",data.summary())

    def test_invalid(self):
        for age in (17,101,False,"27"):
            with self.assertRaises(ValueError):
                generate("Россия",age)
        with self.assertRaises(ValueError):
            generate("XX")


class MailTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name)/"mail.enc.json"
        self.key = "test local secret"
        self.box = Mailbox("test+tag@EXAMPLE.org",CUSTOM,"https://mail.example.org")

    def test_encrypted_book(self):
        original = Book().add(self.box).save(self.key,self.file)
        self.assertNotIn(b"example.org",self.file.read_bytes())
        self.assertNotIn(self.key.encode(),self.file.read_bytes())
        self.assertEqual(Book.load(self.key,self.file),original)
        with self.assertRaises(ValueError):
            Book.load("wrong-key",self.file)
        with self.assertRaises(FileExistsError):
            Book().save(self.key,self.file)
        original.remove(original.boxes[0]).save(self.key,self.file)
        with self.assertRaises(UserError):
            original.save(self.key,self.file)
        self.assertEqual(Book.load(self.key,self.file).boxes,())

    def test_provider_and_duplicate(self):
        self.assertEqual(normalize("mail@пример.рф"),"mail@xn--e1afmkfd.xn--p1ai")
        with self.assertRaises(UserError):
            Book().add(self.box).add(self.box)
        for provider in PROVIDERS.values():
            for value in (provider.signup,provider.password,provider.inbox):
                self.assertEqual(site_url(value),value)
        for value in ("bad","test\n@host.com","a..b@host.com","a@b@host.com","a@localhost"):
            with self.assertRaises(UserError):
                normalize(value)
        for value in ("http://test.org","https://user:test@host.org","https://test.org/?secret",
                      "https://example.org/key","https://localhost"):
            with self.assertRaises(UserError):
                portal(value)

    @patch("core.mail.time",return_value=1000)
    def test_request(self,_):
        req = Request.create("a@example.org","example.net",2)
        self.assertEqual(req.status(1000),"Ожидание 02:00")
        self.assertEqual(req.status(1120),"Таймер истёк")
        path = self.file.with_suffix(".eml")
        for sender,receiver,stamp,expected in [
            ("notice.example.net","a",1001,True),("example.net","a",1001,True),
            ("fakeexample.net","a",1001,False),("example.net","b",1001,False),
            ("example.net","a",500,False)]:
            path.write_text(f"From: service@{sender}\nTo: {receiver}@example.org\nDate: {formatdate(stamp,usegmt=True)}\n\nBody")
            self.assertEqual(req.matches(path),expected)
        path.write_text("X: "+"a"*90000+"\n\n")
        self.assertFalse(req.matches(path))

    @patch("core.mail.time",return_value=1000.7)
    def test_local_folder(self,_):
        req = Request.create("a@example.org","example.net",2)
        folder = self.file.parent
        data = f"From: mail@example.net\nTo: a@example.org\nDate: {formatdate(1000,usegmt=True)}\n\nBody"
        (folder/"other.txt").write_text(data)
        (folder/"sub").mkdir()
        (folder/"sub"/"test.eml").write_text(data)
        self.assertFalse(req.has_mail(folder))
        (folder/"test.EML").write_text(data)
        self.assertTrue(req.has_mail(folder))
