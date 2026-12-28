"""Fixed Angular compilation for accepted source. No project build scripts or package installs."""
import asyncio
from io import BytesIO
from pathlib import Path
import tempfile
import zipfile
import re

from . import isolation, process
from .config import Problem
from .spec import require

TOOLS = Path(__file__).resolve().parents[1] / "dashboard"
INDEX = b"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Local application</title><link rel="stylesheet" href="styles.css"></head>
<body><app-root></app-root><script src="app.js" defer></script></body></html>"""


def build(home, root):
    return asyncio.run(build_async(home, root, isolation.probe(home)))


class CompilationError(Problem):
    def __init__(self, output):
        super().__init__("Angular build failed. " + output[-1600:])
        # Only structured locations are eligible for repair, never compiler output or source excerpts.
        clean = re.sub(r"\[[\d;]+m", "", output)
        self.locations = re.findall(
            r"^(src/[^\n()]+\.ts)[:(](\d{1,7})[:,]\d+(?:\):| -) error ((?:TS|NG)\d{1,9}):",
            clean, re.MULTILINE)


async def build_async(home, root, wrapper, *, pass_fds=(), timeout=40):
    require((root/"src/main.ts").is_file(), "Angular builds require src/main.ts")
    require((TOOLS/"node_modules/.bin/ngc").is_file(), "Install the dashboard dependencies first")
    require(wrapper, "Angular builds require isolated verification")
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        result = Path(tmp)/"app.js"
        result.touch()
        # The project is mounted read-only. Only the compiled bundle crosses the sandbox boundary.
        extra = ["--size", str(96*1024**2), "--tmpfs", "/project",
                 "--ro-bind", str(root/"src"), "/project/src",
                 "--ro-bind", str(TOOLS/"node_modules"), "/project/node_modules",
                 "--ro-bind", str(TOOLS/"tsconfig.json"), "/project/tsconfig.json",
                 "--ro-bind", str(TOOLS/"bundle.mjs"), "/project/bundle.mjs",
                 "--dir", "/project/dist", "--bind", str(result), "/project/dist/app.js",
                 "--setenv", "GOMAXPROCS", "2", "--setenv", "NODE_OPTIONS", "--max-old-space-size=384",
                 "--chdir", "/project"]
        argv = ["/usr/bin/prlimit", "--nproc=64:64", "--cpu=20:20", "--nofile=256:256",
                "--fsize=8388608:8388608", "--core=0:0", "--", "/usr/bin/node", "--input-type=module",
                "-e", """import {execFileSync} from 'node:child_process';
execFileSync('/usr/bin/node',['node_modules/.bin/ngc','-p','tsconfig.json','--pretty','false'],{stdio:'inherit'});
process.argv.push('--bundle-only');
await import('./bundle.mjs');"""]
        blank = Path(tmp)/"empty"
        blank.mkdir()
        cmd = isolation.check_command(wrapper, blank, argv, readonly=True)
        cmd[cmd.index("--"):cmd.index("--")] = extra
        tmpfs = cmd.index("--tmpfs")
        cmd[tmpfs:tmpfs] = ["--size", str(32*1024**2)]
        outcome = await process.execute(cmd, root, timeout=min(timeout,40), pass_fds=pass_fds)
        if outcome.reason == "EXIT_ERROR":
            raise CompilationError(outcome.tail)
        require(not outcome.reason and 0 < result.stat().st_size <= 8*1024**2,
                f"Angular build failed ({outcome.reason or 'empty bundle'}). {outcome.tail[-1600:]}")
        data = BytesIO()
        with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("app.js", result.read_bytes())
            archive.writestr("index.html", INDEX)
            css = root/"src/styles.css"
            archive.writestr("styles.css", css.read_bytes() if css.is_file() else b"")
        return data.getvalue()
