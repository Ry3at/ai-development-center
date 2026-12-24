"""Explicit local intake and delivery. Never search a user's folder for inputs."""
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree as ET
import zipfile

from . import workspace as ws
from .config import Problem
from .spec import require, validate

MAX_FILE = 8 * 1024 * 1024
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ODT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"


def office(path, docx):
    member = "word/document.xml" if docx else "content.xml"
    try:
        with zipfile.ZipFile(path) as archive:
            require(archive.getinfo(member).file_size <= MAX_FILE, "Document XML exceeds 8 MiB")
            raw = archive.read(member)
        # Limit the importer to plain UTF-8 office body XML, without declarations of entities.
        raw.decode("utf-8")
        require(b"\0" not in raw and b"<!DOCTYPE" not in raw and b"<!ENTITY" not in raw,
                "Unsupported XML declaration")
        root = ET.fromstring(raw)
    except (KeyError, RuntimeError, zipfile.BadZipFile, ET.ParseError, UnicodeError) as exc:
        raise Problem("Cannot extract office document body") from exc
    if docx:
        paragraphs = ["".join(el.text or "" for el in p.iter(WORD+"t")) for p in root.iter(WORD+"p")]
    else:
        paragraphs = ["".join(p.itertext()) for p in root.iter() if p.tag in {ODT+"p", ODT+"h"}]
    return ("\n".join(paragraphs) + "\n").encode()


def extract(path):
    suffix = path.suffix.lower()
    name = path.name
    if suffix in (".docx", ".odt"):
        data = office(path, suffix == ".docx")
        name += ".txt"
    elif suffix == ".pdf":
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "body.txt"
            try:
                result = subprocess.run(["pdftotext", "-enc", "UTF-8", str(path.resolve()), str(out)],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, timeout=30)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise Problem("PDF extraction requires a working pdftotext command") from exc
            require(not result.returncode and out.is_file() and out.stat().st_size <= MAX_FILE,
                    "PDF extraction failed or exceeded 8 MiB")
            data = out.read_bytes()
        name += ".txt"
    else:
        data = path.read_bytes()
    require(len(data) <= MAX_FILE and data.strip() and b"\0" not in data, "Expected nonempty text up to 8 MiB")
    try:
        data.decode("utf-8")
    except UnicodeError as exc:
        raise Problem("Use UTF-8 text, DOCX, ODT or a text PDF") from exc
    return name, data


def intake(home, destination, inputs):
    root = destination.expanduser().absolute()
    require(not root.exists() and not root.is_symlink() and root.parent.is_dir(), "Use a new folder")
    require(not root.resolve().is_relative_to(home), "Keep the new Git project outside AIDC state")
    require(1 <= len(inputs) <= 64, "Select 1 to 64 individual files")
    selected = {}
    total = 0
    for source in inputs:
        path = source.expanduser()
        require(path.is_file() and not path.is_symlink() and not path.name.startswith(".")
                and path.name.isprintable() and "\\" not in path.name and path.stat().st_size <= MAX_FILE,
                "Select visible regular files up to 8 MiB each")
        name, data = extract(path)
        total += len(data)
        require(total <= 32 * 1024 * 1024, "Limit the selected text to 32 MiB")
        require(name not in selected, "Duplicate input names")
        selected[name] = data
    base = initialize(root, selected)
    print("Local Git workspace", root, base)
    for name in selected:
        print(" ", name)
    print("Inspect extracted text before authorizing any model access.")
    return 0


def initialize(root, selected):
    root.mkdir(mode=0o700)
    for name, data in selected.items():
        require(not Path(name).is_absolute() and ".." not in Path(name).parts, "Invalid project path")
        (root/name).parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with (root/name).open("xb") as file:
            file.write(data)
    ws.git(root, "init", "-q", "-b", "main")
    ws.git(root, "add", "--", ".")
    ws.git(root, "commit", "--allow-empty", "-qm", "Selected local inputs")
    return ws.revision(root)


def verified_files(run, checkout=None):
    """Replay the published patch and collect only declared regular Git blobs."""
    require(run.state() == "PASSED", "Delivery requires a passed job")
    meta = run.meta()
    original = Path(meta["source"])
    source = checkout.expanduser().resolve() if checkout else original
    require(source.is_dir(), "Use --source with a clean copy of the recorded revision")
    require(ws.revision(source) == meta["base"], "Restore the recorded clean checkout before delivery")
    tasks = validate(meta["spec"])
    allowed = {file for task in tasks.values() for file in task["files"]}
    patches = [
        run.patch(key) for key, task in tasks.items() if task.get("role") not in {"gate", "review"}]
    published = run.path / "result.patch"
    require(published.is_file() and not published.is_symlink(), "Missing verified result")
    with tempfile.TemporaryDirectory(dir=run.path) as tmp:
        repo = ws.snapshot(Path(tmp), source, meta["base"])
        with ws.tree(repo, meta["base"], patches) as tree:
            patch = ws.difference(tree)
            require(patch == published.read_bytes(), "Published result differs from verified patches")
            names = ws.git(tree, "diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD").split(b"\0")
            changed = {name.decode() for name in names if name}
            require(changed <= allowed, "Unexpected output path")
            files = {}
            for entry in ws.git(tree, "ls-files", "-s", "-z").split(b"\0"):
                if not entry:
                    continue
                attrs, name = entry.split(b"\t", 1)
                path = name.decode(errors="surrogateescape")
                if path in changed:
                    mode, blob, stage = attrs.split()
                    require(mode in {b"100644", b"100755"} and stage == b"0", "Expected regular output files")
                    files[path] = ws.git(tree, "cat-file", "blob", blob.decode())
    return files, changed - files.keys(), patch


def deliver(run, destination, checkout=None):
    """Replay verified DB patches and copy only changed regular Git blobs."""
    root = destination.expanduser().absolute()
    require(not root.exists() and not root.is_symlink() and root.parent.is_dir(), "Use a new folder")
    meta = run.meta()
    original = Path(meta["source"])
    source = checkout.expanduser().resolve() if checkout else original
    require(not any(root.resolve().is_relative_to(p.resolve()) for p in (original, source)),
            "Deliver outside the original and replay checkouts")
    files, deleted, _ = verified_files(run, checkout)
    root.mkdir(mode=0o700)
    for path, data in files.items():
        target = root / path
        target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
        print("Delivered", target)
    for path in sorted(deleted):
        print("Deletion recorded in patch only", path)
    return 0


def render(source, destination):
    """Render a text derivative. No raw HTML, embedded resources or macros."""
    from html import escape
    import re
    import shutil

    source = source.expanduser()
    target = destination.expanduser()
    fmt = target.suffix.lower().lstrip(".")
    require(fmt in {"docx", "pdf"}, "Choose a .docx or .pdf output")
    require(source.suffix.lower() in {".txt", ".md"} and not source.is_symlink() and source.is_file()
            and source.stat().st_size <= MAX_FILE, "Select a regular Markdown or text file up to 8 MiB")
    require(not target.exists() and not target.is_symlink() and target.parent.is_dir(), "Use a new output file")
    exe = shutil.which("libreoffice")
    require(exe, "Install LibreOffice Writer for DOCX and PDF rendering")
    markdown = source.suffix.lower() == ".md"
    html = ['<html><head><meta charset="utf-8"><style>body{font-family:sans-serif;font-size:11pt}'
            'h1,h2,h3{color:#125066}code,pre{font-family:monospace}</style></head><body>']
    code = False
    for line in source.read_text(encoding="utf-8").splitlines():
        if markdown and line.strip().startswith("```"):
            html.append("</pre>" if code else "<pre>")
            code = not code
        elif code:
            html.append(escape(line))
        elif line.strip():
            heading = re.match(r"^(#{1,3}) +(.*)", line) if markdown else None
            tag = f"h{len(heading[1])}" if heading else "p"
            content = escape(heading[2] if heading else line)
            if markdown:
                content = re.sub(r"`([^`]+)`", r"<code>\1</code>", content)
            html.append(f"<{tag}>{content}</{tag}>")
    require(not code, "Close the Markdown code block before rendering")
    html.append("</body></html>")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "document.html").write_text("\n".join(html), encoding="utf-8")
        try:
            result = subprocess.run([exe, "-env:UserInstallation=" + (folder/"profile").as_uri(),
                                     "--headless", "--infilter=HTML (StarWriter)", "--convert-to", fmt,
                                     "--outdir", tmp, "document.html"], cwd=folder, timeout=60,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as exc:
            raise Problem("LibreOffice conversion timed out") from exc
        product = folder / ("document." + fmt)
        require(not result.returncode and product.is_file() and product.stat().st_size, "LibreOffice conversion failed")
        with product.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    print("Rendered", target)
    return 0
