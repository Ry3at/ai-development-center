"""Smoke test the local toolchain with an accepted-style Angular entry point."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
import zipfile

from aidc import angular


@unittest.skipUnless((angular.TOOLS/"node_modules/.bin/ngc").exists(), "requires dashboard build dependencies")
class AngularBuildTests(unittest.TestCase):
    def test_isolated_compilation(self):
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            root = home/"app"
            (root/"src").mkdir(parents=True)
            (root/"package.json").write_text('{"scripts":{"build":"exit 1"}}')
            main = root/"src/main.ts"
            main.write_text("""
import {Component} from '@angular/core';
import {bootstrapApplication} from '@angular/platform-browser';
@Component({selector:'app-root',template:'<h1>Local total {{total}}</h1>'})
class Panel {total=15.25}
bootstrapApplication(Panel);
""")
            with zipfile.ZipFile(BytesIO(angular.build(home, root))) as data:
                self.assertEqual(set(data.namelist()), {"app.js", "styles.css", "index.html"})
                self.assertIn(b"Local total", data.read("app.js"))
                self.assertIn(b"default-src 'none'", data.read("index.html"))
            main.write_text("const bad:number='wrong';")
            with self.assertRaisesRegex(angular.CompilationError, "Angular build failed") as failure:
                angular.build(home, root)
            self.assertIn(("src/main.ts", "1", "TS2322"), failure.exception.locations, str(failure.exception))
            self.assertFalse((root/"dist").exists())
