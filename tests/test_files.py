import contextlib
import io
from pathlib import Path
import shutil
import tempfile
import unittest
import zipfile

from aidc import files, workspace
from aidc.config import Problem


class LocalFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dest = self.root / "selected"
        self.home = self.root / "state"
        self.source = self.root / "notes.md"
        self.source.write_text("# Example\n\nUse `add(-1, 4)` for a sum of 3.\n")

    def test_selected_files_only_and_no_overwrite(self):
        (self.root / "other.json").write_text("private")
        with contextlib.redirect_stdout(io.StringIO()):
            files.intake(self.home, self.dest, [self.source])
        self.assertEqual(workspace.git(self.dest, "ls-files"), b"notes.md\n")
        self.assertEqual((self.dest / "notes.md").read_bytes(), self.source.read_bytes())
        self.assertRaises(Problem, files.intake, self.home, self.dest, [self.source])

    def test_invalid_inputs_never_publish_workspace(self):
        link = self.root / "link"
        link.symlink_to(self.source)
        binary = self.root / "asset"
        binary.write_bytes(b"\0")
        for inputs in ([self.source, self.source], [binary], [link], [self.root]):
            self.assertRaises(Problem, files.intake, self.home, self.dest, inputs)
            self.assertFalse(self.dest.exists())

    def test_odt_body_and_malformed_office(self):
        source = self.root / "notes.odt"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("content.xml", '<a xmlns:t="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
                             '<t:p>One <t:span>two</t:span></t:p></a>')
        self.assertEqual(files.extract(source), ("notes.odt.txt", b"One two\n"))
        source.write_bytes(b"invalid")
        self.assertRaises(Problem, files.extract, source)

    @unittest.skipUnless(shutil.which("libreoffice") and shutil.which("pdftotext"), "needs Writer and Poppler")
    def test_office_round_trip(self):
        for suffix in (".pdf", ".docx"):
            target = self.root / ("out"+suffix)
            with contextlib.redirect_stdout(io.StringIO()):
                files.render(self.source, target)
            self.assertIn(b"add(-1, 4)", files.extract(target)[1])
            self.assertRaises(Problem, files.render, self.source, target)
        self.source.write_text("```python\nprint(0)")
        self.assertRaises(Problem, files.render, self.source, self.root / "bad.docx")
