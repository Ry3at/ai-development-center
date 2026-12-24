"""Workspace scope, local intake, offline checks and verified delivery."""
import asyncio
import base64
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from aidc import config, files, studio, workspace

try:
    import httpx
    from aidc.api import create_app
except ModuleNotFoundError as e:
    if e.name not in ("httpx", "fastapi"):
        raise
    httpx = None


def upload(name, data=b"PRIVATE"):
    return dict(name=name, data=base64.b64encode(data).decode())


@unittest.skipUnless(httpx, "requires requirements-dashboard.txt")
class StudioTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "state"
        exe = self.root / "fake"
        exe.write_bytes(Path(__file__).with_name("fixtures").joinpath("management_worker.py").read_bytes())
        exe.chmod(0o700)
        cfg = dict(config.load_config(self.home), opencode=str(exe), model="test/local")
        (self.home / "config.json").write_text(json.dumps(cfg))

        async def tick():
            while True:
                await asyncio.sleep(.01)
        ticker = asyncio.create_task(tick())
        self.addCleanup(ticker.cancel)
        self.client = self.session()
        self.project = dict(action="import", project="math", files=[upload("notes.md"), upload("add.py", b"pass\n")])
        self.output = dict(name="add.py", role="software", check="python", prompt="")
        self.plan = dict(action="plan", project="math", mode="offline", name="sum", title="Sum", goal="Add integers",
                         outputs=[self.output], policy=dict(workers=1, models=dict(review="test/reader")))

    def session(self, enabled=True):
        app = create_app(self.home, "test", 8888, workspace=enabled, allow_models=["test/reader"] if enabled else [])
        client = httpx.AsyncClient(base_url="http://127.0.0.1:8888", headers={"Authorization": "Bearer test"},
                                   transport=httpx.ASGITransport(app=app))
        self.addAsyncCleanup(client.aclose)
        return client

    async def post(self, payload, expected=200, path="/v1/workspace"):
        response = await self.client.post(path, json=payload)
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    async def create(self):
        await self.post(self.project)
        self.plan["base"] = (await self.client.get("/v1/workspace")).json()[0]["base"]

    async def test_access_and_persistence(self):
        await self.create()
        plain = self.session(False)
        for path in ("/v1/workspace", "/v1/workspace/math/files/0", "/v1/workspace/sum/delivery"):
            self.assertEqual((await plain.get(path)).status_code, 403)
        self.assertNotEqual((await plain.post("/v1/workspace", json=self.plan)).status_code, 200)
        await self.post(self.project, 409)
        await self.post(self.plan)
        await self.post(self.plan, 409)
        self.assertFalse((self.root / "planner-input").exists())
        client = self.session()
        project = (await client.get("/v1/workspace")).json()[0]
        self.assertEqual(project["missions"], ["sum"])
        self.assertNotIn("PRIVATE", str(project))
        self.assertEqual((await client.get("/v1/workspace/math/files/0")).json()["text"], "PRIVATE")
        self.assertEqual((await client.get("/v1/workspace/math/files/-1")).status_code, 409)
        self.assertEqual((await client.get("/v1/management")).json()["members"], {"sum": 1})
        draft = (await client.get("/v1/management/sum")).json()
        self.assertEqual(draft["inputs"], ["notes.md", "add.py"])
        self.assertTrue(draft["isolated"])
        self.assertEqual([t["role"] for t in draft["spec"]["tasks"]], ["software", "gate", "review"])
        self.assertEqual(draft["spec"]["checks"][0][-2:], ["python", "add.py"])
        (self.root / "state-workspaces/math/add.py").write_text("changed")
        await self.post(dict(self.plan, name="next"), 409)
        self.assertEqual((await client.get("/v1/workspace/math/files/1")).status_code, 409)

    async def test_empty_and_office(self):
        await self.post(dict(self.project, files=[]))
        doc = io.BytesIO()
        with zipfile.ZipFile(doc, "w") as archive:
            archive.writestr("word/document.xml", f'<w:p xmlns:w="{files.WORD[1:-1]}"><w:t>Hello</w:t></w:p>')
        item = upload("note.docx", doc.getvalue())
        await self.post(dict(self.project, project="book", files=[item, upload("note.docx.txt")]), 409)
        await self.post(dict(self.project, project="book", files=[item]))
        self.assertEqual((await self.client.get("/v1/workspace")).json()[0]["files"], ["note.docx.txt"])
        self.assertEqual((await self.client.get("/v1/workspace/book/files/0")).json()["text"], "Hello\n")

    async def test_injection_and_invalid_inputs(self):
        for name in ("../x", "/tmp/file", "a\\b", ".git", ".env", "opencode.jsonc", "AGENTS.md", "-x"):
            await self.post(dict(self.project, files=[upload(name)]), 409)
        for items in ([upload("x"), upload("X")], [upload("file", b"\0")], [{"name":"x","data":"?"}]):
            await self.post(dict(self.project, files=items), 409)
        await self.post(dict(self.project, project="../dest"), 409)
        await self.create()
        for change in (dict(check="run"), dict(name="../x"), dict(role="planner"), dict(command="exec")):
            await self.post(dict(self.plan, mode="live", outputs=[dict(self.output, **change)]), 409)
        for change in (dict(policy=dict(models=dict(planner="test/unlisted"))), dict(outputs=[self.output]*2),
                       dict(base="stale"), dict(checks=[["sh"]]), dict(project="other")):
            await self.post(dict(self.plan, mode="live", **change), 409)
        self.assertFalse((self.root / "planner-input").exists())

    async def test_live_planning_and_accepted_delivery(self):
        await self.create()
        (self.root / "proposal.json").write_text(json.dumps([
            dict(id="addition", files=["add.py"], depends_on=[], prompt="Add integers")]))
        await self.post(dict(self.plan, mode="live"))
        prompt = (self.root / "planner-input").read_text()
        self.assertNotIn("notes.md", prompt)
        self.assertNotIn("PRIVATE", prompt)
        path = "/v1/workspace/sum/delivery"
        decision = dict(action="approve", mission="sum", revision=1, job=None)
        job = (await self.post(decision, path="/v1/management"))["job"]
        self.assertEqual((await self.client.post(f"/v1/jobs/{job}/start")).status_code, 202)
        for _ in range(100):
            await asyncio.sleep(.1)
            result = (await self.client.get("/v1/management/sum")).json()
            if result["state"] in ("AWAITING_ACCEPTANCE", "FAILED"):
                break
        self.assertEqual(result["state"], "AWAITING_ACCEPTANCE")
        self.assertEqual((await self.client.get(path)).status_code, 409)
        follow = dict(action="continue", project="math-next", mission="sum", revision=1, job=job)
        await self.post(follow, 409)
        await self.post(dict(decision, action="accept", digest=result["digest"], job=job), path="/v1/management")
        with zipfile.ZipFile(io.BytesIO((await self.client.get(path)).content)) as archive:
            self.assertEqual(set(archive.namelist()), {"outputs/add.py", "result.patch"})
            self.assertIn(b"return a+b", archive.read("outputs/add.py"))
        self.assertEqual((self.root / "state-workspaces/math/add.py").read_text(), "pass\n")
        for change in (dict(revision=2), dict(job="other"), dict(project="../other"), dict(project="math")):
            await self.post(dict(follow, **change), 409)
        await self.post(follow)
        await self.post(follow, 409)
        child = self.root / "state-workspaces/math-next"
        self.assertEqual(workspace.git(child, "rev-parse", "HEAD^").decode().strip(), self.plan["base"])
        self.assertEqual(workspace.git(child, "remote"), b"")
        self.assertEqual((child / "notes.md").read_text(), "PRIVATE")
        self.assertEqual((child / "add.py").read_text(), "def add(a,b): return a+b\n")
        self.assertEqual((self.root / "state-workspaces/math/add.py").read_text(), "pass\n")
        catalog = (await self.session().get("/v1/workspace")).json()
        self.assertEqual(catalog[0]["origin"]["mission"], "sum")
        self.assertEqual(catalog[0]["origin"]["parent"], "math")
        self.assertEqual(catalog[0]["missions"], [])
        await self.post(dict(self.plan, project="math-next", base=catalog[0]["base"], name="further"))
        self.assertEqual((await self.client.get("/v1/management/further")).json()["state"], "DRAFT")
        (self.home / "jobs" / job / "result.patch").write_text("changed")
        await self.post(dict(follow, project="tampered"), 409)
        self.assertFalse((child.parent / "tampered").exists())
        self.assertEqual((await self.client.get(path)).status_code, 409)

    def test_checks_never_execute_code(self):
        file = self.root / "target"
        for kind, good, bad in [("python", "raise RuntimeError()", "if"),
                                ("text", "Hello", "\0"), ("csv", "x,y\n1,2", "x,y\n1"), ("json", "[]", "NaN")]:
            for content, valid in ((good, True), (bad, False)):
                file.write_text(content)
                proc = subprocess.run(["/usr/bin/python3", "-I", "-S", "-c", studio.VALIDATOR, kind, file.name],
                                      cwd=self.root, capture_output=True)
                self.assertEqual(proc.returncode == 0, valid)

    async def test_unittest_scope_and_draft_inheritance(self):
        self.project["files"].append(upload("test_add.py", b"raise RuntimeError('never during planning')"))
        await self.create()
        out = dict(self.output, check="unittest", suite="test_add.py")
        for change in (dict(suite="add.py"), dict(suite="../test_add.py"), dict(suite="test_other.py"),
                       dict(suite=None), dict(name="target.md"), dict(check="python")):
            await self.post(dict(self.plan, outputs=[dict(out, **change)], mode="live"), 409)
        await self.post(dict(self.plan, outputs=[out, dict(self.output, name="test_add.py")]), 409)
        self.assertFalse((self.root / "planner-input").exists())
        await self.post(dict(self.plan, outputs=[out]))
        before = (await self.client.get("/v1/management/sum")).json()
        check, = before["spec"]["checks"]
        self.assertEqual(check[-3:], ["test_add.py", "unittest", "add.py"])
        await self.post(dict(action="revise", mission="sum", revision=1, job=None, mode="offline",
                             updates=dict(task1=dict(prompt="Add signed integers", depends_on=[]))),
                        path="/v1/management")
        after = (await self.client.get("/v1/management/sum")).json()
        self.assertEqual(after["revision"], 2)
        for stage in after["spec"]["tasks"]:
            self.assertEqual(stage["checks"], [check])

    async def test_functional_failure_retries_with_debugger(self):
        suite = Path(__file__).parents[1] / "examples/workspace/test_add.py"
        self.project["files"].append(upload("test_add.py", suite.read_bytes()))
        await self.create()
        (self.root / "retry").touch()
        await self.post(dict(self.plan, outputs=[dict(self.output, check="unittest", suite="test_add.py")]))
        job = (await self.post(dict(action="approve", mission="sum", revision=1, job=None),
                               path="/v1/management"))["job"]
        self.assertEqual((await self.client.post(f"/v1/jobs/{job}/start")).status_code, 202)
        for _ in range(150):
            await asyncio.sleep(.1)
            data = (await self.client.get("/v1/jobs/" + job)).json()
            if data["state"] in ("PASSED", "FAILED"):
                break
        self.assertEqual(data["state"], "PASSED", data["attempts"])
        first, retry, gate, reviewer = data["attempts"]
        self.assertEqual((first["role"], first["reason"]), ("software", "CHECK_FAILED"))
        self.assertEqual(first["tests"], [dict(total=3, problems=2, skipped=0, passed=False)])
        self.assertEqual(retry["role"], "debug")
        for results in (retry["tests"], gate["tests"], reviewer["tests"], data["integration"]):
            self.assertEqual(results, [dict(total=3, problems=0, skipped=0, passed=True)])
        self.assertNotIn("PRIVATE", json.dumps(data))
        self.assertEqual((self.root / "state-workspaces/math/add.py").read_text(), "pass\n")

    async def test_project_tree_conflicts(self):
        for name in ("src//x", "src/../other", "src/.git/config", "lib/.env", "src/AGENTS.md", "src/"):
            await self.post(dict(self.project, files=[upload(name)]), 409)
        for names in (["src", "src/child"], ["src/code", "Src/tests"], ["x/file", "x/File"]):
            await self.post(dict(self.project, files=[upload(n) for n in names]), 409)
        self.project["files"] = [upload("docs/note.md"), upload("src/note.md")]
        await self.create()
        for path in ("docs", "Src/task.py", "docs/note.md/file", "src/../foo.py", "src/.opencode/agents/x.md"):
            await self.post(dict(self.plan, outputs=[dict(self.output, name=path)], mode="live"), 409)
        self.assertFalse((self.root / "planner-input").exists())
        await self.post(dict(self.plan, outputs=[dict(self.output, name="src/lib/math.py")]))

    async def test_nested_suite_delivery_and_continuation(self):
        suite = Path(__file__).parents[1] / "examples/workspace/test_add.py"
        self.project["files"] = [upload("src/add.py", b"pass\n"), upload("docs/reference.md"),
                                 upload("tests/test_add.py", suite.read_bytes().replace(b"from add", b"from src.add"))]
        await self.create()
        target = dict(self.output, name="src/add.py", check="unittest", suite="tests/test_add.py")
        await self.post(dict(self.plan, outputs=[target]))
        decision = dict(action="approve", mission="sum", revision=1, job=None)
        job = (await self.post(decision, path="/v1/management"))["job"]
        self.assertEqual((await self.client.post(f"/v1/jobs/{job}/start")).status_code, 202)
        for _ in range(150):
            await asyncio.sleep(.1)
            result = (await self.client.get("/v1/management/sum")).json()
            if result["state"] in ("AWAITING_ACCEPTANCE", "FAILED"):
                break
        self.assertEqual(result["state"], "AWAITING_ACCEPTANCE")
        await self.post(dict(decision, action="accept", digest=result["digest"], job=job), path="/v1/management")
        with zipfile.ZipFile(io.BytesIO((await self.client.get("/v1/workspace/sum/delivery")).content)) as archive:
            self.assertEqual(set(archive.namelist()), {"outputs/src/add.py", "result.patch"})
            self.assertIn(b"return a+b", archive.read("outputs/src/add.py"))
        await self.post(dict(action="continue", project="next", mission="sum", revision=1, job=job))
        catalog = (await self.client.get("/v1/workspace")).json()
        self.assertEqual(catalog[0]["files"], ["docs/reference.md", "src/add.py", "tests/test_add.py"])
        self.assertIn("return a+b", (await self.client.get("/v1/workspace/next/files/1")).json()["text"])
