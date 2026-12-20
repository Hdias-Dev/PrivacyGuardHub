import hashlib
import unittest
import importlib.util
from tempfile import TemporaryDirectory
from pathlib import Path
from core.file_opsec import clean
from core.apps_hub import verify_installer


class FileTests(unittest.TestCase):
    def test_hash(self):
        with TemporaryDirectory() as d:
            p = Path(d)/"файл.iso"
            p.write_bytes(b"a"*1100000)
            seq = []
            result = verify_installer(p,hashlib.sha256(p.read_bytes()).hexdigest().upper(),progress=seq.append)
            self.assertEqual(result["SHA-256"],"Совпадает")
            self.assertEqual(len(seq),2)
            self.assertEqual(seq[-1],1)

    @unittest.skipUnless(importlib.util.find_spec("PIL"),"Pillow")
    def test_clean(self):
        from PIL import Image
        with TemporaryDirectory() as d:
            p = Path(d)/"image.jpg"
            exif = Image.Exif()
            exif[271] = "Example"
            Image.new("RGB",(20,20)).save(p,exif=exif)
            source = p.read_bytes()
            dest = clean(p)
            self.assertEqual(source,p.read_bytes())
            with Image.open(dest) as img:
                self.assertFalse(img.getexif())
            with self.assertRaises(FileExistsError):
                clean(p)

    def test_signature_offline(self):
        from unittest.mock import patch,MagicMock
        from core.file_opsec import verify_signature
        with TemporaryDirectory() as d:
            p = Path(d)/"тест"
            sig = p.with_suffix(".asc")
            p.touch()
            sig.touch()
            with patch("core.file_opsec.locate",return_value="gpg"),patch("subprocess.run") as run:
                run.return_value = MagicMock(returncode=0,stdout=b"[GNUPG:] VALIDSIG "+b"A"*40+b" 1\n")
                self.assertIn("A"*40,verify_signature(p,sig))
                self.assertIn("--no-auto-key-retrieve",run.call_args.args[0])
                self.assertFalse(run.call_args.kwargs["shell"])
                run.return_value.returncode = 1
                self.assertIn("Не подтверждена",verify_signature(p,sig))

    @unittest.skipUnless(importlib.util.find_spec("docx"),"python-docx")
    def test_docx(self):
        from docx import Document
        with TemporaryDirectory() as d:
            p = Path(d)/"doc.docx"
            doc = Document()
            doc.core_properties.author = "Private Author"
            doc.add_paragraph("Content")
            doc.save(str(p))
            target = Document(str(clean(p)))
            self.assertFalse(target.core_properties.author)
            self.assertEqual(target.paragraphs[0].text,"Content")

    @unittest.skipUnless(importlib.util.find_spec("pypdf"),"pypdf")
    def test_pdf(self):
        from pypdf import PdfWriter,PdfReader
        with TemporaryDirectory() as d:
            p = Path(d)/"doc.pdf"
            writer = PdfWriter()
            writer.add_blank_page(80,100)
            writer.add_metadata({"/Author":"Private Author"})
            writer.write(str(p))
            reader = PdfReader(clean(p))
            self.assertNotIn("Private Author",str(reader.metadata))
            self.assertEqual(len(reader.pages),1)
