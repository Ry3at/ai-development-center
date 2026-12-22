from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from aidc.report import render
from aidc.store import Run


class Report(unittest.TestCase):
    def test_title_escaped_and_private_data_excluded(self):
        with TemporaryDirectory() as d:
            spec = dict(title="Example <script>alert('x')</script>", tasks=[
                        dict(id="one", prompt="PRIVATE_MESSAGE")])
            run = Run.create(Path(d), dict(spec=spec, base="abcdef", mode="demo"), quiet=True)
            try:
                run.start("one")
                run.task("one", "FAILED", "CHECK_FAILED", "PRIVATE_ERROR")
                run.job("FAILED", "No result")
                page = render(run)
                self.assertIn("&lt;script&gt;", page)
                for text in ("<script>", "PRIVATE_MESSAGE", "PRIVATE_ERROR"):
                    self.assertNotIn(text, page)
            finally:
                run.close()

    def test_sample_attempts_and_timeline(self):
        from html.parser import HTMLParser
        import re

        class Audit(HTMLParser):
            def __init__(self):
                super().__init__()
                self.opened = []
                self.bars = []
                self.rows = 0

            def handle_starttag(self, tag, attributes):
                attrs = dict(attributes)
                if tag in ("meta", "br"):
                    return
                assert tag not in ("iframe", "script", "object", "link", "img")
                assert not any(key in attrs for key in ("src", "href", "onclick"))
                self.opened.append(tag)
                if tag == "tr":
                    self.rows += 1
                if "bar" in attrs.get("class", "").split():
                    start, width = map(float, re.findall(r"([\d.]+)%", attrs["style"]))
                    assert 0 <= start < start + width <= 100.01
                    self.bars.append((start, start + width))

            def handle_endtag(self, tag):
                assert self.opened.pop() == tag

        parser = Audit()
        page = (Path(__file__).resolve().parents[1] / "examples/sample-report.html").read_text()
        parser.feed(page)
        parser.close()
        self.assertEqual(parser.opened, [])
        self.assertEqual(parser.rows, 12)
        self.assertEqual(len(parser.bars), 5)
        self.assertLess(parser.bars[1][0], parser.bars[0][1])
        self.assertGreaterEqual(parser.bars[-1][0], max(end for _, end in parser.bars[:-1]) - .001)
        self.assertIn("Raw tool text", page)
        self.assertIn("Check failed", page)
