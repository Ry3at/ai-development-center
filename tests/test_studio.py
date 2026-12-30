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

    @unittest.skipUnless((Path(__file__).parents[1]/"dashboard/dist/frame.js").is_file(), "build dashboard first")
    async def test_preview_frame_is_an_empty_sandbox_without_dashboard_authority(self):
        response = await self.client.get("/app-frame", headers={"Authorization":""})
        self.assertEqual(response.status_code, 200)
        csp = response.headers["content-security-policy"]
        for rule in ("sandbox allow-scripts", "frame-ancestors 'self'", "connect-src 'none'",
                     "worker-src 'none'", "default-src 'none'", "script-src 'sha256-"):
            self.assertIn(rule, csp)
        self.assertNotIn("allow-same-origin", csp)
        self.assertNotIn("Bearer", response.text)
        self.assertNotIn("PRIVATE", response.text)
        self.assertEqual((await self.session(False).get("/app-frame", headers={"Authorization":""})).status_code,401)
        denied = await self.client.get("/v1/workspace", headers={"Origin":"null"})
        self.assertEqual(denied.status_code, 403)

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
        preview = dict(action="preview_python", mission="sum", revision=1, job=job,
                       entry="add.py", args=[], tests=False)
        app = dict(action="run_app", mission="sum", revision=1, job=job, entry="add.py",
                   mode="data", options=[], version=0)
        data_path = f"/v1/workspace/sum/runtime/{job}"
        source = f"/v1/workspace/sum/source/1/{job}"
        self.assertEqual((await self.client.get(source)).status_code, 409)
        self.assertEqual((await self.client.get(source + "/0")).status_code, 409)
        inspect = dict(action="inspect_data", mission="sum", revision=1, job=job, version=0,
                       file="store.db", table=None, offset=0)
        launch = dict(action="launch_angular", mission="sum", revision=1, job=job)
        await self.post(launch, 409)
        await self.post(inspect, 409)
        self.assertEqual((await self.client.get(data_path)).status_code, 409)
        await self.post(app, 409)
        await self.post(preview, 409)
        await self.post(follow, 409)
        await self.post(dict(decision, action="accept", digest=result["digest"], job=job), path="/v1/management")
        for suffix in ("", "/0"):
            self.assertEqual((await self.session(False).get(source + suffix)).status_code, 403)
        for invalid in (source + "/-1", source + "/2", source + "x", source.replace("/1/", "/2/")):
            self.assertEqual((await self.client.get(invalid)).status_code, 409)
        self.assertEqual((await self.client.get(source)).json(),
                         {"files": ["add.py", "notes.md"], "changed": ["add.py"]})
        delivered = (await self.client.get(source + "/0")).json()
        self.assertTrue(delivered["editable"])
        self.assertIn("return a+b", delivered["text"])
        self.assertEqual((await self.client.get(source + "/1")).json()["text"], "PRIVATE")
        edit = dict(follow, project="custom", file="add.py", text="def add(a,b): return a + b\n")
        for change in (dict(file="missing"), dict(text=delivered["text"]), dict(job="wrong")):
            await self.post(dict(edit, **change), 409)
        await self.post(edit)
        custom = self.root / "state-workspaces/custom"
        self.assertEqual((custom / "add.py").read_text(), edit["text"])
        self.assertEqual((custom / "notes.md").read_text(), "PRIVATE")
        self.assertEqual(workspace.git(custom, "show", "HEAD^:add.py").decode(), delivered["text"])
        self.assertEqual((await self.client.get(source + "/0")).json(), delivered)
        copy = (await self.client.get("/v1/workspace")).json()[0]
        self.assertEqual(copy["edit"]["file"], "add.py")
        self.assertEqual(copy["origin"]["job"], job)
        for change in (dict(revision=2), dict(entry="../add.py"), dict(args="bash"), dict(tests=True),
                       dict(job="other"), dict(command="anything"), dict(entry="other.py")):
            await self.post(dict(preview, **change), 409)
        result = await self.post(preview)
        self.assertEqual(result["code"], 0, result)
        self.assertEqual((await self.session(False).get(data_path)).status_code, 403)
        self.assertEqual((await self.client.get(data_path)).json()["version"], 0)
        self.assertEqual((await self.client.get(data_path)).json()["modules"], ["add.py"])
        await self.post(dict(launch, revision=2), 409)
        for change in (dict(version=True), dict(job="wrong"), dict(file="../store.db"), dict(sql="SELECT 1")):
            await self.post(dict(inspect, **change), 409)
        await self.post(dict(app, mode="web", entry="other.py", options=dict(method="GET", path="/", body=None)), 409)
        for change in (dict(version=True), dict(job="wrong"), dict(revision=2), dict(options="command"),
                       dict(entry="../add.py"), dict(mode="pytest"), dict(mode="shell"), dict(extra=True)):
            await self.post(dict(app, **change), 409)
        runtime_result = await self.post(app)
        self.assertEqual(runtime_result["data"]["version"], 1)
        self.assertEqual((await self.session().get(data_path)).json(), runtime_result["data"])
        await self.post(app, 409)
        with zipfile.ZipFile(io.BytesIO((await self.client.get(data_path+"/download")).content)) as data_zip:
            self.assertEqual(data_zip.namelist(), [])
        with zipfile.ZipFile(io.BytesIO((await self.client.get(path)).content)) as archive:
            self.assertEqual(set(archive.namelist()), {"outputs/add.py", "result.patch"})
            self.assertIn(b"return a+b", archive.read("outputs/add.py"))
        self.assertEqual((self.root / "state-workspaces/math/add.py").read_text(), "pass\n")
        for change in (dict(revision=2), dict(job="other"), dict(project="../other"), dict(project="math")):
            await self.post(dict(follow, **change), 409)
        await self.post(dict(action="add_note", project="math", base=self.plan["base"],
                             kind="Convention", text="Keep APIs small"))
        await self.post(follow)
        memory = (await self.client.get("/v1/workspace/math-next/memory")).json()
        self.assertEqual(memory["notes"][0]["inherited"], "math")
        self.assertEqual(memory["history"][0]["mission"], "sum")
        self.assertEqual(memory["history"][0]["targets"], ["add.py"])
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
        forecast = (await self.client.get("/v1/workspace/further/forecast/1")).json()["usage"]
        self.assertEqual(forecast["tokens"], 260)
        self.assertAlmostEqual(forecast["cost"], .02)
        self.assertEqual([r["samples"] for r in forecast["routes"]], [1, 1])
        await self.post(dict(self.project, project="separate"))
        base = (await self.client.get("/v1/workspace")).json()[0]["base"]
        await self.post(dict(self.plan, name="independent", project="separate", base=base))
        independent = (await self.client.get("/v1/workspace/independent/forecast/1")).json()
        self.assertIsNone(independent["usage"]["tokens"])
        (self.home / "jobs" / job / "result.patch").write_text("changed")
        await self.post(dict(app, version=1), 409)
        await self.post(dict(follow, project="tampered"), 409)
        self.assertEqual((await self.client.get(source)).status_code, 409)
        self.assertEqual((await self.client.get(source + "/1")).status_code, 409)
        await self.post(preview, 409)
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

    def template_command(self, **changes):
        return dict(dict(action="save_template", project="math", base=self.plan["base"], id="release",
                         description="Review a change and update the guide", version=0,
                         outputs=[dict(self.output, prompt="{{objective}}\nImplement public behavior.", depends_on=[]),
                                  dict(name="guide.md", role="documents", check="text", prompt="Use the diff",
                                       depends_on=["task1"])],
                         policy=dict(workers=2, token_limit=7500, cost_limit_usd=1.5, models={"review": "test/reader"})),
                    **changes)

    async def test_starters_build_reviewable_offline_graphs(self):
        await self.create()
        path = "/v1/workspace/templates"
        unprivileged = self.session(False)
        for endpoint in [path, path+"/ai/revisions/1"]:
            self.assertEqual((await unprivileged.get(endpoint)).status_code, 403)
        catalog = (await self.client.get(path)).json()
        self.assertEqual({t["id"] for t in catalog}, {"ai", "analysis", "software", "qa", "documentation"})
        self.assertTrue(all(t["builtin"] and "outputs" not in t for t in catalog))
        roles = set()
        for item in catalog:
            key = item["id"]
            workflow = (await self.client.get(path+"/"+key+"/revisions/1")).json()
            reference = dict(id=key, version=1)
            await self.post(dict(self.plan, name=key, outputs=workflow["outputs"], policy=workflow["policy"],
                                 workflow=reference))
            draft = (await self.client.get("/v1/management/"+key)).json()
            self.assertEqual(draft["workflow"], reference)
            self.assertEqual(draft["state"], "DRAFT")
            self.assertIsNone(draft["job"])
            self.assertTrue(draft["isolated"])
            tasks = draft["spec"]["tasks"]
            self.assertEqual([t["role"] for t in tasks[-2:]], ["gate", "review"])
            for out, task in zip(workflow["outputs"], tasks[:-2], strict=True):
                roles.add(task["role"])
                self.assertEqual(task["depends_on"], out["depends_on"])
                self.assertIn(self.plan["goal"], task["prompt"])
                self.assertNotIn("{{objective}}", task["prompt"])
            if key == "software":
                self.assertEqual(tasks[-2]["depends_on"], ["task3", "task4"])
        self.assertEqual(roles, {"architect", "software", "qa", "ai", "data", "documents", "operations"})
        self.assertFalse((self.root / "planner-input").exists())

    async def test_template_revision_persistence_reuse_and_stale_writes(self):
        await self.create()
        ref = await self.post(self.template_command())
        self.assertEqual(ref, {"id":"release", "version":1})
        self.assertEqual((await self.client.get("/v1/missions")).json(), [])
        await self.post(self.template_command(), 409)
        other = self.session()
        path = "/v1/workspace/templates/release/revisions/"
        first = (await other.get(path+"1")).json()
        self.assertEqual(first["outputs"], self.template_command()["outputs"])
        for excluded in ("project", "base", "goal", "title", "job", "approval"):
            self.assertNotIn(excluded, first)
        self.assertNotIn("PRIVATE", json.dumps(first))
        await self.post(dict(self.project, project="different", files=[]))
        base = (await self.client.get("/v1/workspace")).json()[0]["base"]
        await self.post(dict(self.plan, project="different", base=base, goal="Use decimals", workflow=ref,
                             outputs=first["outputs"], policy=first["policy"]))
        plan = (await self.client.get("/v1/management/sum")).json()
        self.assertEqual(plan["project"], "different")
        self.assertEqual(plan["inputs"], [])
        self.assertEqual(plan["policy"], first["policy"])
        self.assertIn("Use decimals", plan["spec"]["tasks"][0]["prompt"])
        version = await self.post(self.template_command(version=1, outputs=[self.output]))
        self.assertEqual(version["version"], 2)
        await self.post(self.template_command(version=1), 409)
        self.assertEqual((await other.get(path+"1")).json(), first)
        self.assertEqual(len((await other.get(path+"2")).json()["outputs"]), 1)
        self.assertEqual((await other.get(path+"3")).status_code, 409)
        self.assertEqual((await self.session().get("/v1/management/sum")).json(), plan)

    async def test_invalid_workflows_are_rejected_before_planning(self):
        await self.create()
        for change in (dict(id="software"), dict(id="../flow"), dict(version=False), dict(goal="private"),
                       dict(description="bad\nline"), dict(base="stale"), dict(policy={"workers":3}),
                       dict(policy={"models":{"review":"test/unlisted"}}), dict(policy={"recover_abandoned":True}),
                       dict(action="save_template", mode="live")):
            await self.post(self.template_command(**change), 409)
        for edit in (dict(depends_on=["task2"]), dict(depends_on=[{}]), dict(depends_on="task1"),
                     dict(check="shell"), dict(role="review"), dict(prompt="{{objective}}"*2),
                     dict(commands=[["true"]]), dict(name="../outside")):
            await self.post(self.template_command(outputs=[dict(self.output, **edit)]), 409)
        await self.post(dict(self.plan, mode="live", workflow={"id":"unknown","version":1}), 409)
        await self.post(dict(self.plan, mode="live", outputs=[dict(self.output, depends_on=["task1"])]), 409)
        self.assertFalse((self.root / "planner-input").exists())
        self.assertEqual(len((await self.client.get("/v1/workspace/templates")).json()), 5)

    async def test_template_suites_and_routes_rechecked_in_destination(self):
        self.project["files"].append(upload("test_add.py", b"pass"))
        await self.create()
        command = self.template_command(outputs=[dict(self.output, check="unittest", suite="test_add.py")])
        reference = await self.post(command)
        submission = dict(self.plan, workflow=reference, outputs=command["outputs"], policy=command["policy"])
        await self.post(dict(self.project, project="without", files=[]))
        base = (await self.client.get("/v1/workspace")).json()[0]["base"]
        await self.post(dict(submission, project="without", base=base), 409)
        restricted = create_app(self.home, "test", 8888, workspace=True)
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8888", headers={"Authorization":"Bearer test"},
                                     transport=httpx.ASGITransport(app=restricted)) as client:
            self.assertEqual((await client.post("/v1/workspace", json=submission)).status_code, 409)
        await self.post(submission)

    async def test_software_workflow_handoffs_through_delivery(self):
        from aidc import engine, functional, isolation

        (self.root / "software-team").touch()
        await self.create()
        template = (await self.client.get("/v1/workspace/templates/software/revisions/1")).json()
        await self.post(dict(self.plan, workflow=dict(id="software", version=1),
                             policy=template["policy"], outputs=template["outputs"]))
        decision = dict(action="approve", mission="sum", revision=1, job=None)
        job = (await self.post(decision, path="/v1/management"))["job"]
        self.assertEqual((await self.client.post(f"/v1/jobs/{job}/start")).status_code, 202)
        for _ in range(150):
            await asyncio.sleep(.1)
            result = (await self.client.get("/v1/management/sum")).json()
            if result["state"] in ("AWAITING_ACCEPTANCE", "FAILED"):
                break
        detail = (await self.client.get("/v1/jobs/" + job)).json()
        self.assertEqual(result["state"], "AWAITING_ACCEPTANCE", detail["attempts"])
        self.assertCountEqual([a["role"] for a in detail["attempts"]],
                              ["architect", "software", "qa", "documents", "gate", "review"])
        self.assertEqual(detail["passed"], 6)
        await self.post(dict(decision, action="accept", digest=result["digest"], job=job), path="/v1/management")
        payload = (await self.client.get("/v1/workspace/sum/delivery")).content
        checkout = self.root / "replay"
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            names = ["docs/design.md", "src/feature.py", "tests/test_feature.py", "docs/usage.md"]
            self.assertCountEqual(archive.namelist(), ["result.patch", *["outputs/"+name for name in names]])
            for name in names:
                path = checkout / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(archive.read("outputs/" + name))
        # Starter checks compile generated tests. Independently run this trusted local fixture as well.
        check = functional.command("tests/test_feature.py", "src/feature.py", names)
        reason, detail = await engine.verify([check], checkout, 5, self.root, isolation.probe(self.root))
        self.assertFalse(reason, detail)
        self.assertEqual(functional.evidence(self.root, [check])[0]["total"], 1)

    async def experiment_data(self):
        folder = Path(__file__).parents[1] / "examples/evaluation"
        self.project["files"] += [upload(f"data/{f}", (folder / f).read_bytes()) for f in ("train.csv", "holdout.csv")]
        await self.create()
        return dict(project="math", base=self.plan["base"], action="validate_experiment",
                    dataset="data/train.csv", holdout="data/holdout.csv", seed=None, percent=None, target="label")

    async def test_local_experiment_history_and_evidence(self):
        import hashlib
        from aidc import missions

        body = await self.experiment_data()
        api = "/v1/experiments/math"
        preview = await self.post(body)
        self.assertEqual(preview["profile"]["training"], 4)
        self.assertEqual((await self.client.get(api)).json()["history"], [])
        run = dict(body, action="run_experiment", name="first", split=preview["profile"]["split"],
                   device="cpu", variance_floor=1e-9)
        result = await self.post(run)
        await self.post(run, 409)
        self.assertEqual(result["scores"]["majority"]["correct"], 2)
        self.assertEqual(result["scores"]["centroid"]["correct"], 4)
        self.assertGreater(result["usage"]["peak_mib"], 0)
        self.assertNotIn("PRIVATE", json.dumps(result))
        second = await self.post(dict(run, name="second", variance_floor=0.1))
        self.assertEqual(second["profile"]["split"], result["profile"]["split"])
        client = self.session()
        self.assertEqual([r["name"] for r in (await client.get(api)).json()["history"]], ["second", "first"])
        self.assertEqual((await client.get(api+"/first")).json(), result)
        self.assertEqual((await client.get("/v1/missions")).json(), [])
        self.assertFalse((self.root / "planner-input").exists())
        response = await client.get(api+"/first/bundle")
        self.assertEqual(response.headers["content-type"], "application/zip")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertEqual(set(archive.namelist()), {"metrics.json", "model.json", "model-card.md", "SHA256SUMS"})
            self.assertEqual(json.loads(archive.read("metrics.json")), result)
            self.assertIn(b"4/4", archive.read("model-card.md"))
            self.assertIn(b"2/4", archive.read("model-card.md"))
            self.assertEqual(json.loads(archive.read("model.json"))["center"], [5])
            for line in archive.read("SHA256SUMS").decode().splitlines():
                digest, name = line.split()
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
        with missions.database(self.home, write=True) as db:
            db.execute("UPDATE workspace_experiments SET report='{}' WHERE name='first'")
        self.assertEqual((await client.get(api+"/first/bundle")).status_code, 409)

    async def test_experiment_permissions_and_revalidation(self):
        from unittest.mock import patch
        from aidc.store import exclusive

        body = await self.experiment_data()
        ordinary = self.session(False)
        for path in ("/v1/experiments/math", "/v1/experiments/math/test", "/v1/experiments/math/test/bundle"):
            self.assertEqual((await ordinary.get(path)).status_code, 403)
        self.assertNotEqual((await ordinary.post("/v1/workspace", json=body)).status_code, 200)
        for change in (dict(dataset="add.py"), dict(holdout="../test.csv"), dict(project="unknown"),
                       dict(target="absent"), dict(base="stale"), dict(holdout=body["dataset"]),
                       dict(command=["true"]), dict(seed=0)):
            await self.post(dict(body, **change), 409)
        with exclusive(self.home):
            await self.post(body, 409)
        preview = await self.post(body)
        run = dict(body, action="run_experiment", name="abc", split=preview["profile"]["split"],
                   device="cpu", variance_floor=1e-9)
        for change in (dict(split="0"*64), dict(device="auto"), dict(name="../x"), dict(variance_floor=True)):
            await self.post(dict(run, **change), 409)
        with patch("aidc.experiments.gpu.status", return_value=None):
            await self.post(dict(run, device="gpu"), 409)
        self.assertEqual((await self.client.get("/v1/experiments/math")).json()["history"], [])
        (self.root / "state-workspaces/math/data/train.csv").write_text("dirty")
        await self.post(run, 409)

    async def test_code_map_pinned_local_symbols_import_cycles_and_documents(self):
        self.project["files"] = [
            upload("pkg/calc.py", b"from . import util\nclass Calc:\n    async def total(self): return 'PRIVATE'"),
            upload("pkg/util.py", b"import pkg.calc\nimport os\nraise RuntimeError('PRIVATE')"),
            upload("tests/test_totals.py", b"from pkg.calc import Calc\n"),
            upload("data.csv", b'name,"total, USD"\nPRIVATE,123\n'),
            upload("readme.md", b"# Usage\n~~~py\n# PRIVATE\n~~~\nPRIVATE"),
            upload("meta.json", b'{"version":"PRIVATE","data":{"PRIVATE":true}}'),
            upload("bad.py", b"def PRIVATE"), upload("large.py", b"a"*131073),
            upload("other.txt")]
        await self.create()
        url = "/v1/workspace/math/map"
        self.assertEqual((await self.session(False).get(url)).status_code, 403)
        response = await self.client.get(url)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("PRIVATE", response.text)
        self.assertEqual(response.json()["base"], self.plan["base"])
        files = {f["path"]: f for f in response.json()["files"]}
        self.assertEqual(files["pkg/calc.py"]["symbols"][1], dict(kind="method", name="Calc.total", line=3))
        self.assertEqual(files["pkg/calc.py"]["imports"], ["pkg/util.py"])
        self.assertEqual(files["pkg/util.py"]["imports"], ["pkg/calc.py"])
        self.assertEqual(files["pkg/util.py"]["tests"], ["tests/test_totals.py"])
        self.assertEqual(files["data.csv"]["symbols"][1]["name"], "total, USD")
        self.assertIn("heading Usage", files["readme.md"]["outline"])
        self.assertIn("key version", files["meta.json"]["outline"])
        for path in ["bad.py", "large.py", "other.txt"]:
            self.assertIn("problem", files[path])
            self.assertNotIn("outline", files[path])
        (self.root / "state-workspaces/math/pkg/util.py").write_text("dirty")
        self.assertEqual((await self.client.get(url)).status_code, 409)
        self.assertFalse((self.root / "planner-input").exists())

    @unittest.skipUnless((Path(__file__).parents[1]/"dashboard/node_modules/typescript").is_dir(), "npm ci first")
    async def test_code_map_typescript_and_javascript(self):
        self.project["files"] = [
            upload("src/lib/index.ts", b"export interface Item {id:number}\nexport const make = () => 'PRIVATE';"),
            upload("src/index.ts", b"export {make} from './lib';"),
            upload("test/check.test.js", b"import {make} from '../src/index.js';\nclass Check {go(){make()}}"),
            upload("bad.ts", b"const PRIVATE = ;")]
        await self.create()
        response = await self.client.get("/v1/workspace/math/map")
        self.assertNotIn("PRIVATE", response.text)
        lib, index, test, bad = response.json()["files"]
        self.assertIn("interface Item", lib["outline"])
        self.assertIn("function make", lib["outline"])
        self.assertEqual(index["imports"], ["src/lib/index.ts"])
        self.assertEqual(lib["tests"], ["test/check.test.js"])
        self.assertIn("method Check.go", test["outline"])
        self.assertIn("problem", bad)

    async def test_code_map_approval_and_team_handoffs(self):
        self.project["files"] = [upload("run.py", b"import calc\ndef start(): return 'PRIVATE'"),
                                 upload("calc.py", b"import run\ndef unselected(): pass")]
        await self.create()
        req = dict(self.development_request(), team=dict(workers=1))
        first, second = (await self.client.get("/v1/workspace/math/map")).json()["files"]
        ref = dict(path="run.py", digest=first["digest"])
        approval = dict(approved=True, files=[ref])
        for invalid in [None, dict(approval, approved=1), dict(approval, files=[]), dict(approval, files=[ref, ref]),
                        dict(approval, files=[dict(ref, path="calc.py")]), dict(approval, files=[dict(ref, path=[])]),
                        dict(approval, files=[dict(ref, outline="forged")]), dict(approval, files=[ref]*7)]:
            await self.post(dict(req, outlines=invalid), 409)
        self.assertFalse((self.root / "planner-input").exists())
        tasks = [dict(file=f, role="software", prompt="Improve this code", after=[]) for f in ("run.py", "calc.py")]
        (self.root / "proposal.json").write_text(json.dumps(dict(title="Project", summary="Plan", tasks=tasks)))
        result = await self.post(dict(req, outlines=approval))
        prompt = self.root / "planner-input"
        self.assertEqual(json.loads(prompt.read_text().splitlines()[-1])["file_outlines"], [first["outline"]])
        self.assertNotIn("unselected", prompt.read_text())
        plan = (await self.client.get("/v1/management/" + result["mission"])).json()
        graph = {t["id"]: t["depends_on"] for t in plan["spec"]["tasks"] if t["files"]}
        self.assertEqual(graph, dict(task1=["task2"], task2=[]))
        self.assertNotIn("function start", str(plan["spec"]))
        await self.post(dict(req, turn=1))
        self.assertNotIn("file_outlines", prompt.read_text())
        approval["files"].append(dict(path="calc.py", digest=second["digest"]))
        await self.post(dict(req, turn=2, outlines=approval))

    async def test_code_map_limits_and_snapshot_binding(self):
        data = ("\n".join("# "+"界"*80 for n in range(41))).encode()
        self.project["files"] = [upload("guide.md", data)]
        await self.create()
        file, = (await self.client.get("/v1/workspace/math/map")).json()["files"]
        self.assertTrue(file["truncated"])
        self.assertEqual(len(file["symbols"]), 40)
        approval = dict(approved=True, files=[dict(path=file["path"], digest=file["digest"])])
        await self.post(dict(self.development_request(), outlines=approval), 409)
        await self.post(dict(self.project, project="other", files=[upload("guide.md", b"# Introduction")]))
        other = (await self.client.get("/v1/workspace/other/map")).json()
        await self.post(dict(self.development_request(), project="other", base=other["base"], outlines=approval), 409)
        self.assertFalse((self.root / "planner-input").exists())

    async def test_plan_impact_local_trails_and_revision_scope(self):
        self.project["files"] = [
            upload("add.py", b"def PRIVATE(): pass"),
            upload("calc.py", b"import add"), upload("cli.py", b"import calc"),
            upload("tests/test_cli.py", b"import cli"), upload("test_add.py", b"import add"),
            upload("bad.py", b"def PRIVATE"), upload("data.json", b'{"PRIVATE": 0}')]
        await self.create()
        suite = dict(self.output, check="unittest", suite="test_add.py")
        await self.post(dict(self.plan, outputs=[suite, dict(self.output, name="calc.py")]))
        url = "/v1/workspace/sum/impact/"
        self.assertEqual((await self.session(False).get(url+"1")).status_code, 403)
        self.assertEqual((await self.client.get(url+"2")).status_code, 409)
        self.assertEqual((await self.client.get("/v1/workspace/unknown/impact/1")).status_code, 409)
        before = (await self.client.get("/v1/management/sum")).json()
        response = await self.client.get(url+"1")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("PRIVATE", response.text)
        self.assertNotIn(self.plan["goal"], response.text)
        report = response.json()
        self.assertEqual(report["base"], self.plan["base"])
        self.assertEqual(report["outside"], ["cli.py"])
        self.assertEqual(report["unplanned"], ["tests/test_cli.py"])
        self.assertEqual(report["gaps"], ["calc.py"])
        self.assertEqual(report["limits"], [dict(path="bad.py", reason="Cannot parse file")])
        self.assertEqual(report["handoffs"], [dict(task="task2", needs="task1", path="calc.py",
                                                   source="add.py", conflict=False)])
        add, calc = report["targets"]
        self.assertEqual(add["consumers"], [dict(path="calc.py", via=[], task="task2"),
                                            dict(path="cli.py", via=["calc.py"], task=None)])
        self.assertEqual(add["tests"], [
            dict(path="test_add.py", via=[], reason="assigned", runner="unittest"),
            dict(path="tests/test_cli.py", via=["calc.py", "cli.py"], reason="import", runner=None)])
        self.assertEqual((await self.client.get("/v1/management/sum")).json(), before)
        updates = {t["id"]: dict(prompt=t["prompt"], depends_on=["task1"] if t["id"] == "task2" else [])
                   for t in before["spec"]["tasks"] if t["files"]}
        await self.post(dict(action="revise", mission="sum", revision=1, job=None, mode="offline", updates=updates),
                        path="/v1/management")
        self.assertEqual((await self.client.get(url+"1")).status_code, 409)
        self.assertEqual((await self.client.get(url+"2")).json()["handoffs"], [])
        (self.root / "state-workspaces/math/add.py").write_text("dirty")
        self.assertEqual((await self.client.get(url+"2")).status_code, 409)
        self.assertFalse((self.root / "planner-input").exists())

    async def test_plan_impact_cycles_and_transitive_prerequisites(self):
        self.project["files"] = [upload("add.py", b"import calc"), upload("calc.py", b"import add"),
                                 upload("app.py", b"import add")]
        await self.create()
        second = dict(self.output, name="calc.py")
        await self.post(dict(self.plan, outputs=[self.output, second]))
        report = (await self.client.get("/v1/workspace/sum/impact/1")).json()
        self.assertEqual(len(report["handoffs"]), 2)
        self.assertTrue(all(h["conflict"] for h in report["handoffs"]))
        self.assertEqual(report["outside"], ["app.py"])
        await self.post(dict(self.plan, name="ordered", outputs=[self.output, dict(second, depends_on=["task1"]),
                             dict(self.output, name="app.py", depends_on=["task2"])]))
        report = (await self.client.get("/v1/workspace/ordered/impact/1")).json()
        self.assertEqual(report["handoffs"], [dict(task="task1", needs="task2", path="add.py",
                                                   source="calc.py", conflict=True)])
        self.assertEqual(report["outside"], [])

    async def test_plan_impact_guided_distinguishes_test_names_examples_and_builds(self):
        self.project["files"] = [upload("test_other.py", b"pass")]
        await self.create()
        tasks = [dict(file=f, role="software", prompt="Prepare this file", after=[])
                 for f in ("add.py", "test_add.py", "app.py", "api.py", "src/main.ts", "lib.py", "guide.md")]
        proposal = dict(title="Math", summary="Plan", tasks=tasks,
                        examples=[dict(entry="app.py", args=["2"], expect="4")],
                        requests=[dict(entry="api.py", method="GET", path="/", body=None, status=200, expect={})])
        (self.root / "proposal.json").write_text(json.dumps(proposal))
        name = (await self.post(self.development_request()))["mission"]
        prompt = (self.root / "planner-input").read_text()
        report = (await self.client.get("/v1/workspace/"+name+"/impact/1")).json()
        files = {f["path"]: f for f in report["targets"]}
        self.assertEqual(files["add.py"]["operation"], "create")
        self.assertEqual(files["add.py"]["tests"], [dict(path="test_add.py", reason="name", via=[], runner="pytest")])
        self.assertEqual(files["test_add.py"]["tests"][0]["reason"], "target")
        self.assertEqual(files["app.py"]["examples"], ["CLI example"])
        self.assertEqual(files["api.py"]["examples"], ["API request"])
        self.assertEqual(report["gaps"], ["src/main.ts", "lib.py"])
        self.assertNotIn("test_other.py", str(report))
        self.assertEqual((self.root / "planner-input").read_text(), prompt)

    async def test_forecast_draft_scope_and_parallel_choices(self):
        from unittest.mock import patch
        self.project["files"].append(upload("app.py", b"import add\n"))
        await self.create()
        await self.post(dict(self.plan, outputs=[self.output, dict(self.output, name="app.py"),
                                                 dict(self.output, name="train.py", role="ai", depends_on=["task1"])]))
        url = "/v1/workspace/sum/forecast/"
        self.assertEqual((await self.session(False).get(url+"1")).status_code, 403)
        self.assertEqual((await self.client.get(url+"2")).status_code, 409)
        before = (await self.client.get("/v1/management/sum")).json()
        with patch("aidc.forecast.config.capacity", return_value=2):
            response = await self.client.get(url+"1")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("PRIVATE", response.text)
        self.assertNotIn(self.plan["goal"], response.text)
        result = response.json()
        self.assertEqual(result["slots"], 1)
        self.assertEqual(result["serial"], [["task1"], ["task2"], ["task3"]])
        self.assertEqual(result["parallel"], [["task1", "task2"], ["task3"]])
        self.assertEqual(result["suggested"], [["task1"], ["task2", "task3"]])
        self.assertEqual(result["usage"]["calls"], 4)
        self.assertEqual(result["usage"]["ceiling"], 8)
        self.assertEqual(result["usage"]["routes"][-1]["model"], "test/reader")
        self.assertIsNone(result["usage"]["tokens"])
        self.assertIsNone(result["usage"]["cost"])
        self.assertEqual(result["recommendations"][-1]["reason"], "AI evaluation")
        self.assertEqual((await self.client.get("/v1/management/sum")).json(), before)
        self.assertFalse((self.root / "planner-input").exists())
        with patch("aidc.forecast.config.resources", return_value=dict(cpu=4, ram=12, disk=.5, available=6)):
            low = (await self.client.get(url+"1")).json()
            self.assertEqual(low["slots"], 0)
            self.assertIn("disk", low["warnings"][0])
        await self.post(dict(action="approve", mission="sum", revision=1, job=None), path="/v1/management")
        self.assertEqual((await self.client.get(url+"1")).status_code, 409)

    async def test_forecast_instructions_and_stale_revisions(self):
        await self.create()
        await self.post(self.plan)
        url = "/v1/workspace/sum/forecast/"
        instruction = (await self.client.get(url+"1")).json()["recommendations"][0]["instruction"]
        plan = (await self.client.get("/v1/management/sum")).json()
        task = plan["spec"]["tasks"][0]
        updates = {task["id"]: dict(prompt=task["prompt"]+"\n\n"+instruction, depends_on=[])}
        await self.post(dict(action="revise", mission="sum", revision=1, job=None, mode="offline", updates=updates),
                        path="/v1/management")
        self.assertEqual((await self.client.get(url+"1")).status_code, 409)
        self.assertEqual((await self.client.get(url+"2")).json()["recommendations"], [])
        revised = (await self.client.get("/v1/management/sum")).json()
        self.assertEqual(plan["spec"]["checks"], revised["spec"]["checks"])
        self.assertEqual(plan["policy"], revised["policy"])
        self.assertEqual(revised["state"], "DRAFT")
        (self.root / "state-workspaces/math/add.py").write_text("dirty")
        self.assertEqual((await self.client.get(url+"2")).status_code, 409)

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_regression_proposals_add_qa_after_worker_only_with_consent(self):
        await self.create()
        tasks = [dict(file="add.py", role="software", prompt="Add numbers", after=[])]
        (self.root/"proposal.json").write_text(json.dumps(dict(title="Sum", summary="Plan", tasks=tasks)))
        req = self.development_request()
        for option in (False, 1, None, {}):
            await self.post(dict(req, regression=option), 409)
        self.assertFalse((self.root/"planner-input").exists())
        plain = (await self.post(req))["mission"]
        self.assertEqual((await self.client.get("/v1/management/"+plain)).json()["behavior"]["suites"], [])
        name = (await self.post(dict(req, turn=1, regression=True)))["mission"]
        draft = (await self.client.get("/v1/management/"+name)).json()
        qa = draft["spec"]["tasks"][1]
        self.assertEqual((qa["role"], qa["files"], qa["depends_on"]), ("qa", ["test_add.py"], ["task1"]))
        self.assertEqual(draft["behavior"]["suites"], ["test_add.py"])
        await self.post(dict(action="baseline", approved=True, mission=name, revision=1, base=req["base"]), 409)
        result = await self.quality_run(dict(mission=name))
        self.assertEqual(result["state"], "AWAITING_ACCEPTANCE", result)
        self.assertEqual(result["evidence"][0]["passed"], 1)
        self.assertIn("test_sum", result["patch"])

    async def test_regression_proposals_skip_linked_suites_and_collisions(self):
        self.project["files"].extend([upload("test_operations.py", b"import add"),
                                      upload("tests/test_other.py", b"pass")])
        await self.create()
        tasks = [dict(file=f, role="software", prompt="Update this file", after=[])
                 for f in ["add.py", "other.py", "nested/fresh.py", "readme.md"]]
        (self.root/"proposal.json").write_text(json.dumps(dict(title="Changes", summary="Plan", tasks=tasks)))
        name = (await self.post(dict(self.development_request(), regression=True)))["mission"]
        result = (await self.client.get("/v1/management/"+name)).json()
        self.assertEqual(result["behavior"]["suites"], ["test_fresh.py","test_operations.py","tests/test_other.py"])
        self.assertEqual(result["spec"]["tasks"][4]["depends_on"], ["task3"])

    async def quality_draft(self, target="add.py", role="software", goal="Repair addition in add.py"):
        await self.create()
        tasks = [dict(file=target, role=role, prompt=goal + ". Preserve existing tests.", after=[])]
        (self.root / "proposal.json").write_text(json.dumps(dict(title="Fix", summary="Check", tasks=tasks)))
        result = await self.post(dict(self.development_request(), request=goal, team=dict(workers=1)))
        return dict(action="baseline", approved=True, mission=result["mission"], revision=1, base=self.plan["base"])

    async def quality_run(self, request):
        name = request["mission"]
        decision = dict(action="approve", mission=name, revision=1, job=None)
        job = (await self.post(decision, path="/v1/management"))["job"]
        self.assertEqual((await self.client.post(f"/v1/jobs/{job}/start")).status_code, 202)
        for _ in range(250):
            await asyncio.sleep(.1)
            data = (await self.client.get("/v1/jobs/" + job)).json()
            if data["state"] in ("PASSED", "FAILED"):
                break
        result = (await self.client.get("/v1/management/"+name)).json()
        self.assertNotIn("PRIVATE", json.dumps(result))
        return result

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_baseline_regression_repair_and_scope(self):
        self.project["files"] = [upload("add.py", b"def add(a,b): return 5\n"),
                                 upload("test_add.py", b"import add\ndef test_PRIVATE(): assert add.add(2,3)==5\n"
                                        b"def test_identity(): assert add.add(4,0)==4\n")]
        (self.root/"retry").touch()
        body = await self.quality_draft()
        for change in (dict(approved=False), dict(approved=1), dict(revision=True), dict(revision=2),
                       dict(base="stale"), dict(suite="../test.py"), dict(mission="other")):
            await self.post(dict(body, **change), 409)
        before = (self.root/"planner-input").read_text()
        baseline = (await self.post(body))["baseline"]
        self.assertEqual(baseline, [dict(entry="test_add.py", total=2, passed=1)])
        self.assertEqual((self.root/"planner-input").read_text(), before)
        self.client = self.session()
        await self.post(body, 409)
        result = await self.quality_run(body)
        self.assertEqual(result["state"], "AWAITING_ACCEPTANCE", result)
        self.assertEqual(result["baseline"], baseline)
        one, two = result["evidence"]
        self.assertEqual(one["passed"], 1)
        self.assertEqual(one["status"], "Regression detected")
        self.assertEqual(one["comparison"], dict(preserved=0, fixed=1, regressed=1, unresolved=0, missing=0, added=0))
        self.assertEqual(two["comparison"], dict(preserved=1, fixed=1, regressed=0, unresolved=0, missing=0, added=0))
        await self.post(body, 409)

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_baseline_limit_and_new_revision(self):
        self.project["files"].append(upload("test_many.py", b"import pytest\n"
            b"@pytest.mark.parametrize('i', range(100))\ndef test_PRIVATE(i): assert i >= 0\n"))
        body = await self.quality_draft()
        stale = self.session()
        path = "/v1/management/" + body["mission"]
        self.assertEqual((await self.post(body))["baseline"], [dict(entry="test_many.py", total=100, passed=100)])
        self.assertEqual((await stale.get(path)).status_code, 409)
        draft = (await self.client.get(path)).json()
        edits = {t["id"]: dict(role=t["role"], prompt="Keep addition exact", depends_on=t["depends_on"])
                 for t in draft["spec"]["tasks"] if t["files"]}
        await self.post(dict(action="revise", mission=body["mission"], revision=1, job=None, mode="offline",
                             updates=edits), path="/v1/management")
        revised = (await self.client.get(path)).json()
        self.assertEqual(revised["revision"], 2)
        self.assertNotIn("baseline", revised)
        await self.post(body, 409)
        self.assertEqual(await self.post(dict(body, revision=2)), dict(baseline=draft["baseline"]))

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_baseline_oversized_suite_is_not_partially_saved(self):
        self.project["files"].extend([upload("test_first.py", b"def test_ok(): pass\n"),
            upload("test_many.py", b"import pytest\n@pytest.mark.parametrize('i', range(101))\n"
                                   b"def test_many(i): pass\n")])
        body = await self.quality_draft()
        await self.post(body, 409)
        self.assertNotIn("baseline", (await self.client.get("/v1/management/"+body["mission"])).json())

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_baseline_disappearing_case_blocks_review(self):
        self.project["files"] = [upload("add.py", b"old=True\n"),
            upload("test_add.py", b"import add\ndef test_main(): pass\nif hasattr(add,'old'):\n def test_old(): pass\n")]
        body = await self.quality_draft()
        await self.post(body)
        result = await self.quality_run(body)
        self.assertEqual(result["state"], "FAILED")
        self.assertEqual(result["evidence"][0]["status"], "Baseline tests missing")
        self.assertEqual(result["evidence"][0]["comparison"]["missing"], 1)
        self.assertNotIn("patch", result)

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_baseline_incomplete_collection_is_not_saved(self):
        self.project["files"].append(upload("test_skip.py", b"import pytest\ndef test_skip(): pytest.skip('PRIVATE')"))
        body = await self.quality_draft()
        error = await self.post(body, 409)
        self.assertNotIn("PRIVATE", str(error))
        self.assertNotIn("baseline", (await self.client.get("/v1/management/"+body["mission"])).json())

    async def quality_project(self, project, module, role, goal, independent, count):
        source = Path(__file__).parents[1]/"examples"/"quality"/project
        path, suite = module+".py", "test_"+module+".py"
        self.project["files"] = [upload(f, (source/f).read_bytes()) for f in [path, suite]]
        body = await self.quality_draft(path, role, goal)
        self.assertEqual((await self.post(body))["baseline"], [dict(entry=suite, total=4, passed=3)])
        result = await self.quality_run(body)
        self.assertEqual(result["state"], "AWAITING_ACCEPTANCE", result)
        self.assertEqual(result["evidence"][-1]["comparison"],
                         dict(preserved=3, fixed=1, regressed=0, unresolved=0, missing=0, added=0))
        name, job = body["mission"], result["job"]
        await self.post(dict(action="accept", mission=name, revision=1, job=job, digest=result["digest"]),
                        path="/v1/management")
        delivery = await self.client.get("/v1/workspace/"+name+"/delivery")
        with zipfile.ZipFile(io.BytesIO(delivery.content)) as archive:
            saved = archive.read("outputs/"+path)
        self.assertNotEqual(saved, (source/path).read_bytes())
        self.assertEqual((self.root/"state-workspaces/math"/path).read_bytes(), (source/path).read_bytes())
        replay = self.root/"replay"
        replay.mkdir()
        (replay/path).write_bytes(saved)
        (replay/"test_holdout.py").write_text(independent)
        outcome, _ = await asyncio.to_thread(studio.runtime.launch, self.home, replay, "test_holdout.py", "pytest", [], {})
        self.assertEqual(outcome["code"], 0, outcome)
        self.assertIn(f"{count} passed", outcome["output"])

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_quality_temperature_delivery(self):
        await self.quality_project("degrees", "temperature", "software",
            "Fix f_to_c in temperature.py to convert Fahrenheit to Celsius without rounding. Preserve c_to_f", """
import pytest
from temperature import c_to_f, f_to_c
@pytest.mark.parametrize('c', [-273.15, -100, -5.5, 0, 5, 36.6, 100, 1000])
def test_round_trip(c):
    assert f_to_c(c_to_f(c)) == pytest.approx(c)
""", 8)

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_quality_classifier_delivery(self):
        await self.quality_project("centroid", "classifier", "ai",
            "Implement one-dimensional nearest centroid prediction in classifier.py. Choose the smallest label "
            "on a tie, raise ValueError for empty training data or lists and keep inputs unchanged", """
import pytest
from classifier import predict
def test_empty_label():
    with pytest.raises(ValueError):
        predict(0, {'x': [], 'y': [1]})
def test_negative():
    assert predict(-4, {'z': [-3, -5], 'a': [1, 3]}) == 'z'
def test_means():
    assert predict(0, {'z': [3, 3], 'a': [0, 10]}) == 'z'
def test_no_mutation():
    groups = {'y': [3, 1], 'a': [8]}
    assert predict(3, groups) == 'y' and groups == {'y': [3, 1], 'a': [8]}
""", 4)

    def development_request(self):
        return dict(action="develop", project="math", base=self.plan["base"], turn=0, context=True,
                    model="test/local", request="Build a command line calculator")

    async def queue_guided_job(self, suite=None, tasks=None, loop=None, team=None):
        if suite:
            self.project["files"].append(upload("tests/test_add.py", suite))
        await self.create()
        (self.root / "retry").touch()
        proposal = dict(title="Math", summary="Add numbers", tasks=tasks or [
            dict(file="add.py", role="software", prompt="Add integers", after=[])])
        (self.root / "proposal.json").write_text(json.dumps(proposal))
        request = self.development_request()
        if loop is not None:
            request["loop"] = loop
        if team is not None:
            request["team"] = team
        mission = (await self.post(request))["mission"]
        path = "/v1/management/" + mission
        draft = (await self.client.get(path)).json()
        if suite:
            self.assertEqual(draft["behavior"], dict(suites=["tests/test_add.py"], examples=[], grouped=True))
        job = (await self.post(dict(action="approve", mission=mission, revision=1, job=None),
                               path="/v1/management"))["job"]
        return job, path

    async def guided_job(self, suite=None, tasks=None, loop=None, team=None):
        job, path = await self.queue_guided_job(suite, tasks, loop, team)
        self.assertEqual((await self.client.post(f"/v1/jobs/{job}/start")).status_code, 202)
        for _ in range(200):
            await asyncio.sleep(.1)
            data = (await self.client.get("/v1/jobs/" + job)).json()
            if data["state"] in ("PASSED", "FAILED", "REPAIR_PENDING"):
                break
        result = (await self.client.get(path)).json()
        self.assertNotIn("PRIVATE", json.dumps(data))
        self.assertNotIn("PRIVATE", json.dumps(result))
        return data, result

    async def test_invalid_loop_never_calls_planner(self):
        await self.create()
        loop = dict(mode="automatic", seconds=600, rounds=1, workers=1)
        for change in (dict(mode="anything"), dict(rounds=True), dict(rounds=2), dict(rounds=-1),
                       dict(seconds=59), dict(seconds=True), dict(seconds=86401), dict(workers=3),
                       dict(token_limit=0), dict(cost_limit_usd=-1), dict(models={"debug": "test/other"})):
            await self.post(dict(self.development_request(), loop=dict(loop, **change)), 409)
        self.assertFalse((self.root/"planner-input").exists())

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_checkpoint_round_survives_restart_and_requires_bound_approval(self):
        loop = dict(mode="checkpoint", seconds=180, rounds=1, workers=1, token_limit=1000, cost_limit_usd=1)
        data, result = await self.guided_job(b"import add\ndef test_sum(): assert add.add(2,3)==5\n", loop=loop)
        self.assertEqual(result["state"], "REPAIR_PENDING", data["attempts"])
        self.assertEqual(data["loop"]["history"], [dict(attempt=1, owners=["task1"], decision="pending")])
        self.assertEqual(result["policy"]["token_limit"], 1000)
        self.assertEqual([a["role"] for a in data["attempts"]], ["software", "gate"])
        key = result["job"]
        path = "/v1/jobs/" + key
        self.assertFalse((self.home/"jobs"/key/"result.patch").exists())
        self.assertEqual((await self.client.post(path+"/resume")).status_code, 409)
        decision = dict(action="approve_repairs", job=key, revision=1, mission=result["name"], attempt=1)
        readonly = self.session(False)
        self.assertEqual((await readonly.post("/v1/management", json=decision)).status_code, 400)
        self.assertEqual((await readonly.post(path+"/resume")).status_code, 403)
        self.client = self.session()
        for change in (dict(job="other"), dict(revision=2), dict(attempt=True), dict(attempt=2), dict(rounds=3)):
            await self.post(dict(decision, **change), 409, path="/v1/management")
        self.assertEqual((await self.client.get(path)).json()["loop"]["used"], data["loop"]["used"])
        await self.post(decision, path="/v1/management")
        await self.post(decision, 409, path="/v1/management")
        self.assertEqual((await self.client.post(path+"/resume")).status_code, 202)
        for _ in range(150):
            await asyncio.sleep(.1)
            final = (await self.client.get(path)).json()
            if final["state"] in {"PASSED", "FAILED"}:
                break
        self.assertEqual(final["state"], "PASSED", final["events"])
        self.assertEqual([a["role"] for a in final["attempts"]], ["software", "gate", "debug", "gate", "review"])
        self.assertEqual(final["loop"]["history"][0]["decision"], "approved")
        self.assertGreater(final["loop"]["used"], data["loop"]["used"])
        self.assertEqual((await self.client.get("/v1/workspace/"+result["name"]+"/delivery")).status_code, 409)
        self.assertEqual((self.root/"state-workspaces/math/add.py").read_text(), "pass\n")

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_checkpoint_cancel_preserves_original(self):
        data, result = await self.guided_job(b"def test_failure(): assert False\n",
            loop=dict(mode="checkpoint", seconds=120, rounds=1, workers=1))
        decision = dict(action="cancel_repairs", job=data["id"], revision=1, mission=result["name"], attempt=1)
        await self.post(decision, path="/v1/management")
        await self.post(dict(decision, action="approve_repairs"), 409, path="/v1/management")
        final = (await self.client.get("/v1/jobs/"+data["id"])).json()
        self.assertEqual(final["state"], "CANCELLED")
        self.assertEqual(final["loop"]["history"][0]["decision"], "cancelled")
        self.assertEqual((self.root/"state-workspaces/math/add.py").read_text(), "pass\n")

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_zero_rounds_blocks_debugger(self):
        data, result = await self.guided_job(b"def test_failure(): assert False\n",
            loop=dict(mode="automatic", seconds=120, rounds=0, workers=1))
        self.assertEqual(result["state"], "FAILED")
        self.assertEqual(data["attempts"][-1]["reason"], "REPAIR_LIMIT")
        self.assertEqual(data["loop"]["history"], [])

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_spent_loop_budget_stops_before_requesting_repairs(self):
        data, result = await self.guided_job(b"def test_failure(): assert False\n",
            loop=dict(mode="checkpoint", seconds=120, rounds=1, workers=1, cost_limit_usd=0.01))
        self.assertEqual(result["state"], "FAILED")
        self.assertEqual(data["attempts"][-1]["reason"], "COST_LIMIT")
        self.assertEqual(data["events"][-1]["note"], "COST_LIMIT")
        self.assertEqual(data["loop"]["history"], [])
        self.assertEqual([a["role"] for a in data["attempts"]], ["software", "gate"])

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_behavior_two_repairs_share_one_gate_retry(self):
        (self.root/"pair").touch()
        tasks = [dict(file=f"{name}.py", role="software", prompt="Implement operation", after=[])
                 for name in ("add", "product")]
        tasks.extend(dict(file=f"test_{name}.py", role="qa", prompt="Exercise operation", after=[f"{name}.py"])
                     for name in ("add", "product"))
        data, result = await self.guided_job(tasks=tasks,
            loop=dict(mode="automatic", seconds=180, rounds=1, workers=1))
        self.assertEqual(data["loop"]["history"], [dict(attempt=1, owners=["task1", "task2"], decision="automatic")])
        self.assertEqual(result["state"], "AWAITING_ACCEPTANCE", data["attempts"])
        self.assertEqual([a["task"] for a in data["attempts"] if a["role"] == "debug"], ["task1", "task2"])
        self.assertEqual([r["passed"] for r in result["evidence"]], [0, 0, 1, 1])
        self.assertIn("return a+b", result["patch"])
        self.assertIn("return a*b", result["patch"])
        self.assertNotIn("return a-b", result["patch"])

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_behavior_repairs_before_review(self):
        data, result = await self.guided_job(b"import add\ndef test_sum(): assert add.add(1,2)==3, 'PRIVATE'\n")
        self.assertEqual(result["state"], "AWAITING_ACCEPTANCE", data["attempts"])
        self.assertEqual([a["role"] for a in data["attempts"]], ["software", "gate", "debug", "gate", "review"])
        self.assertEqual(data["attempts"][1]["behavior"], [
            dict(kind="pytest", step=1, total=1, passed=0, status="Test failure")])
        self.assertEqual(data["attempts"][3]["behavior"][0]["status"], "Passed")
        self.assertEqual([(e["attempt"], e["passed"], e["total"]) for e in result["evidence"]],
                         [(1, 0, 1), (2, 1, 1)])
        self.assertIn("return a+b", result["patch"])
        self.assertNotIn("return a-b", result["patch"])
        self.assertNotIn("test_add.py", result["patch"])

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_behavior_exhaustion_blocks_delivery(self):
        data, result = await self.guided_job(b"def test_impossible(): assert False, 'PRIVATE'\n")
        self.assertEqual(result["state"], "FAILED", data["attempts"])
        self.assertEqual([a["role"] for a in data["attempts"]], ["software", "gate", "debug", "gate"])
        self.assertEqual([r["status"] for r in result["evidence"]], ["Test failure"] * 2)
        self.assertNotIn("patch", result)
        self.assertFalse((self.home/"jobs"/result["job"]/"result.patch").exists())

    async def test_development_conversation_and_draft(self):
        await self.create()
        body = self.development_request()
        path = "/v1/workspace/math/conversation"
        self.assertEqual((await self.session(False).get(path)).status_code, 403)
        fixture = self.root / "proposal.json"
        fixture.write_text(json.dumps(dict(question="What operation should it support?")))
        first = await self.post(body)
        self.assertIsNone(first["mission"])
        self.assertEqual((await self.client.get("/v1/missions")).json(), [])
        await self.post(body, 409)
        tasks = [dict(file="add.py", role="software", prompt="Add integers", after=[]),
                 dict(file="usage.md", role="documents", prompt="Document the command", after=["add.py"])]
        fixture.write_text(json.dumps(dict(title="Addition", summary="Try two integers", tasks=tasks)))
        second = await self.post(dict(body, turn=1, request="Addition"))
        prompt = (self.root / "planner-input").read_text()
        self.assertIn("What operation", prompt)
        for target in ("relative data files", "FastAPI", "src/main.ts", "app-root", "test_*.py"):
            self.assertIn(target, prompt)
        self.assertIn("notes.md", prompt)
        self.assertNotIn("PRIVATE", prompt)
        client = self.session()
        self.assertEqual((await client.get(path)).json()["turns"], [first, second])
        result = (await client.get("/v1/management/" + second["mission"])).json()
        self.assertEqual(result["state"], "DRAFT")
        self.assertIsNone(result["job"])
        spec = result["spec"]
        self.assertEqual([t["role"] for t in spec["tasks"]], ["software", "documents", "gate", "review"])
        self.assertEqual(spec["tasks"][1]["depends_on"], ["task1"])
        self.assertEqual([argv[-2] for argv in spec["checks"]], ["python", "text"])
        await self.post(dict(body, turn=2, request="Different task", context=False))
        self.assertNotIn("What operation", (self.root / "planner-input").read_text())

    async def test_development_rejects_untrusted_plans(self):
        self.project["files"].append(upload("test_add.py"))
        await self.create()
        body = self.development_request()
        for change in (dict(turn=True), dict(project="other"), dict(request=" "), dict(context=1),
                       dict(model="test/reader"), dict(base="stale"), dict(outputs=[])):
            await self.post(dict(body, **change), 409)
        self.assertFalse((self.root / "planner-input").exists())
        item = dict(file="main.py", role="software", prompt="Build the calculator", after=[])
        for change in (dict(file="test_add.py"), dict(file="../app.py"), dict(file="opencode.json"),
                       dict(role="review"), dict(after=["main.py"]), dict(command=["true"]), dict(role=[])):
            data = dict(title="Math", summary="Simple calculator", tasks=[dict(item, **change)])
            (self.root / "proposal.json").write_text(json.dumps(data))
            await self.post(body, 409)
        self.assertEqual((await self.client.get("/v1/missions")).json(), [])
        self.assertEqual((await self.client.get("/v1/workspace/math/conversation")).json()["turns"], [])

    async def test_edit_snapshot_preserves_project_and_approvals(self):
        self.project["files"].extend([upload("src/lib.py", b"a=1"), upload("large", b"a"*32769)])
        await self.create()
        await self.post(self.plan)
        body = dict(action="edit_file", parent="math", project="edit", base=self.plan["base"],
                    file="src/lib.py", text="a=2\n")
        for change in (dict(parent="missing"), dict(base="stale"), dict(file="../notes.md"),
                       dict(file="large"), dict(file="new"), dict(text="a=1"), dict(text=""),
                       dict(text="\0"), dict(text="a"*32769), dict(project="math")):
            await self.post(dict(body, **change), 409)
        await self.post(body)
        copy, original = (await self.session().get("/v1/workspace")).json()
        self.assertEqual(copy["edit"]["file"], "src/lib.py")
        self.assertEqual(copy["missions"], [])
        self.assertEqual(original["missions"], ["sum"])
        root = self.root / "state-workspaces"
        self.assertEqual((root / "edit/src/lib.py").read_text(), "a=2\n")
        self.assertEqual((root / "math/src/lib.py").read_text(), "a=1")
        self.assertEqual(workspace.git(root / "edit", "rev-parse", "HEAD^").decode().strip(), original["base"])
        self.assertEqual(workspace.git(root / "edit", "remote"), b"")
        self.assertFalse((self.root / "planner-input").exists())

    async def test_discussion_shares_only_confirmed_files_and_never_drafts(self):
        self.project["files"].append(upload("big.txt", b"a"*32768))
        await self.create()
        body = dict(self.development_request(), action="discuss", request="What is implemented?",
                    share=dict(approved=True, files=["add.py"]))
        for change in (dict(share=None), dict(share=dict(approved=False, files=["add.py"])),
                       dict(share=dict(approved=1, files=[])), dict(action="develop"), dict(base="stale")):
            await self.post(dict(body, **change), 409)
        for paths in (["../other"], ["add.py"]*2, ["big.txt", "add.py"], [None], "add.py"):
            await self.post(dict(body, share=dict(approved=True, files=paths)), 409)
        prompt = self.root / "planner-input"
        self.assertFalse(prompt.exists())
        fixture = self.root / "proposal.json"
        fixture.write_text(json.dumps(dict(title="Wrong", summary="Plan", tasks=[])))
        await self.post(body, 409)
        fixture.write_text(json.dumps(dict(answer="Only a placeholder.")))
        reply = await self.post(body)
        self.assertIsNone(reply["mission"])
        self.assertEqual(reply["reply"], "Only a placeholder.")
        self.assertEqual(json.loads(prompt.read_text().splitlines()[-1])["attachments"], {"add.py": "pass\n"})
        self.assertNotIn("PRIVATE", prompt.read_text())
        await self.post(dict(body, turn=1, context=False, share=dict(approved=True, files=[])))
        self.assertNotIn("placeholder", prompt.read_text())
        self.assertEqual(json.loads(prompt.read_text().splitlines()[-1])["attachments"], {})
        self.assertEqual((await self.client.get("/v1/missions")).json(), [])
        history = (await self.client.get("/v1/workspace/math/conversation")).json()
        self.assertEqual(history["turns"][0], reply)
        self.assertNotIn("pass", str(history))

    async def test_atomic_edit_set_and_review(self):
        await self.create()
        origin = dict(parent="math", base=self.plan["base"])
        changes = [dict(file="add.py", text="def add(a,b): return a+b\n"),
                   dict(file="docs/usage.md", text="Add two integers.\n", create=True)]
        review = dict(action="review_changes", origin=origin, changes=changes, suite=None)
        save = dict(action="save_changes", origin=origin, changes=changes, project="updated")
        for change in (dict(origin=dict(origin, base="stale")), dict(changes=[]), dict(changes=changes*2),
                       dict(changes=[*changes, dict(file="other", text="no")]),
                       dict(changes=[dict(changes[0], create=True)]),
                       dict(changes=[dict(changes[1], file="add.py/x")]),
                       dict(changes=[dict(changes[1], file="../other")]),
                       dict(changes=[dict(changes[1], file=".env")]),
                       dict(changes=[dict(changes[1], text="a"*32769)]),
                       dict(changes=[dict(changes[1], file=str(i)) for i in range(13)])):
            await self.post(dict(save, **change), 409)
        for change in (dict(suite="add.py"), dict(suite="test_missing.py"), dict(command="git")):
            await self.post(dict(review, **change), 409)
        root = self.root / "state-workspaces"
        result = await self.post(review)
        self.assertIn("+def add", result["patch"])
        self.assertIn("+Add two integers.", result["patch"])
        self.assertIsNone(result["result"])
        self.assertEqual(list(root.iterdir()), [root / "math"])
        await self.post(save)
        self.assertEqual((root / "math/add.py").read_text(), "pass\n")
        self.assertEqual((root / "updated/docs/usage.md").read_text(), changes[1]["text"])
        self.assertEqual(workspace.git(root/"updated", "rev-parse", "HEAD^").decode().strip(), origin["base"])
        self.assertEqual(workspace.git(root/"updated", "diff", "--binary", "--full-index", "--no-renames",
                                       "HEAD^", "HEAD").decode(), result["patch"])
        self.assertFalse((self.root / "planner-input").exists())

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_iterative_checks_on_unsaved_edits(self):
        await self.create()
        suite = "tests/test_add.py"
        edits = [dict(file="add.py", text="def add(a,b): return a-b\n"),
                 dict(file=suite, create=True, text="import add, pathlib\ndef test_add():\n"
                      "    assert not pathlib.Path('/work/.git').exists()\n    assert add.add(2,3) == 5\n")]
        command = dict(action="review_changes", origin=dict(parent="math", base=self.plan["base"]),
                       changes=edits, suite=suite)
        first = await self.post(command)
        self.assertEqual(first["result"]["code"], 1, first)
        edits[0]["text"] = "def add(a,b): return a+b\n"
        second = await self.post(command)
        self.assertEqual(second["result"]["code"], 0, second)
        self.assertIn("1 passed", second["result"]["output"])
        self.assertNotEqual(first["patch"], second["patch"])
        self.assertEqual((self.root/"state-workspaces/math/add.py").read_text(), "pass\n")
        self.assertEqual(len((await self.client.get("/v1/workspace")).json()), 1)

    async def test_project_memory_versioning_and_independent_copies(self):
        await self.create()
        path = "/v1/workspace/math/memory"
        self.assertEqual((await self.session(False).get(path)).status_code, 403)
        self.assertEqual((await self.client.get(path)).json(), dict(notes=[], history=[]))
        add = dict(action="add_note", base=self.plan["base"], project="math", kind="Decision", text="Use SQLite")
        for change in (dict(base="old"), dict(kind="command"), dict(text=" "), dict(text="x"*2001),
                       dict(text="bad\0"), dict(version=0)):
            await self.post(dict(add, **change), 409)
        note = (await self.post(add))["notes"][0]
        self.assertEqual((await self.session().get(path)).json()["notes"], [note])
        edit = dict(add, action="edit_note", id=note["id"], version=1, text="Use local SQLite")
        await self.post(dict(edit, version=True), 409)
        updated = (await self.post(edit))["notes"][0]
        self.assertEqual(updated["version"], 2)
        await self.post(edit, 409)
        await self.post(dict(action="edit_file", parent="math", project="child", file="add.py",
                             base=add["base"], text="def add(a,b): return a+b\n"))
        child = (await self.client.get("/v1/workspace/child/memory")).json()
        self.assertEqual(child["history"], [dict(parent="math", project="child", edited="add.py")])
        copy = child["notes"][0]
        self.assertNotEqual(copy["id"], note["id"])
        self.assertEqual(copy["inherited"], "math")
        self.assertEqual(copy["text"], updated["text"])
        delete = dict(action="delete_note", project="math", base=add["base"], id=note["id"], version=2)
        await self.post(dict(delete, version=1), 409)
        await self.post(dict(delete, id=copy["id"], version=1), 409)
        self.assertEqual((await self.post(delete))["notes"], [])
        self.assertEqual((await self.client.get("/v1/workspace/child/memory")).json(), child)
        self.assertNotEqual((await self.post(add))["notes"][0]["id"], note["id"])
        self.assertFalse((self.root / "planner-input").exists())

    async def test_project_memory_requires_explicit_current_selection(self):
        await self.create()
        add = dict(action="add_note", base=self.plan["base"], project="math", kind="Goal", text="Add signed values")
        note = (await self.post(add))["notes"][0]
        await self.post(dict(add, kind="Issue", text="PRIVATE"))
        request = self.development_request()
        ref = dict(id=note["id"], version=1)
        selection = dict(approved=True, notes=[ref])
        for change in (dict(approved=False), dict(approved=1), dict(notes=[]), dict(notes=[ref,ref]),
                       dict(notes=[dict(ref, version=2)]), dict(notes=[dict(ref, id=True)]),
                       dict(notes=[dict(ref, text="forged")]), dict(notes=[ref]*9)):
            await self.post(dict(request, memory=dict(selection, **change)), 409)
        await self.post(dict(self.project, project="sibling"))
        sibling = (await self.client.get("/v1/workspace")).json()[0]
        await self.post(dict(request, project="sibling", base=sibling["base"], memory=selection), 409)
        prompt = self.root / "planner-input"
        self.assertFalse(prompt.exists())
        fixture = self.root / "proposal.json"
        fixture.write_text(json.dumps(dict(question="Which operation?")))
        await self.post(request)
        self.assertNotIn("Add signed values", prompt.read_text())
        fixture.write_text(json.dumps(dict(answer="An integer sum.")))
        await self.post(dict(request, action="discuss", turn=1, memory=selection,
                             share=dict(approved=True, files=[])))
        self.assertIn("Add signed values", prompt.read_text())
        fixture.write_text(json.dumps(dict(title="Math", summary="Sum",
            tasks=[dict(file="add.py", role="software", prompt="Add integers", after=[])])))
        draft = await self.post(dict(request, turn=2, memory=selection))
        name = draft["mission"]
        self.assertEqual(json.loads(prompt.read_text().splitlines()[-1])["project_notes"], ["Goal · Add signed values"])
        await self.post(dict(add, action="edit_note", **ref, text="Updated text"))
        await self.post(dict(request, turn=3, memory=selection), 409)
        view = (await self.session().get("/v1/management/"+name)).json()
        self.assertEqual(view["project_notes"], [dict(ref, text="Goal · Add signed values")])
        self.assertNotIn("Add signed values", (await self.client.get("/v1/missions")).text)
        self.assertNotIn("PRIVATE", str(view))
        job = (await self.post(dict(action="approve", mission=name, revision=1, job=None),
                               path="/v1/management"))["job"]
        self.assertEqual((await self.client.post(f"/v1/jobs/{job}/start")).status_code, 202)
        for _ in range(150):
            await asyncio.sleep(.1)
            data = (await self.client.get("/v1/jobs/"+job)).json()
            if data["state"] in ("PASSED", "FAILED"):
                break
        self.assertEqual(data["state"], "PASSED")
        self.assertNotIn("Add signed values", str(data))
        handoff = json.loads((self.home/"jobs"/job/"task1/1/handoff.json").read_text())
        self.assertEqual(handoff["background_data_only"], ["Goal · Add signed values"])

    async def test_project_memory_checks_encoded_size_before_planning(self):
        await self.create()
        add = dict(action="add_note", base=self.plan["base"], project="math", kind="Goal")
        notes = (await self.post(dict(add, text="数"*1400)))["notes"]
        first = dict(id=notes[0]["id"], version=1)
        notes = (await self.post(dict(add, text="字"*1400)))["notes"]
        second = dict(id=notes[0]["id"], version=1)
        request = self.development_request()
        error = await self.post(dict(request, memory=dict(approved=True, notes=[first, second])), 409)
        self.assertIn("8 KiB", str(error))
        self.assertFalse((self.root / "planner-input").exists())

    async def test_dynamic_team_parallel_execution_and_debug_handoff(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from aidc import missions
        from aidc.__main__ import prepare
        from aidc.dashboard import record
        from aidc.engine import Supervisor
        from aidc.store import exclusive

        (self.root / "dynamic-team").touch()
        cfg = config.load_config(self.home)
        cfg["workers"] = 2
        (self.home / "config.json").write_text(json.dumps(cfg))
        tasks = [dict(file=f, role="software", prompt="Prepare the assigned file", after=[])
                 for f in ("add.py", "train.py", "dataset.csv")]
        job, path = await self.queue_guided_job(tasks=tasks, team=dict(workers=2))
        # A separate dashboard supervisor cannot see this process's two-slot fixture.
        with exclusive(self.home), record(self.home, job) as run:
            exe, sandbox = prepare(self.home, SimpleNamespace(live=True, service=False), cfg, run)
            self.assertTrue(run.leave_queue())
            with patch("aidc.engine.capacity", return_value=2):
                await Supervisor(run, cfg, exe, sandbox=sandbox).execute()
            missions.finished(self.home, run)
        data = (await self.client.get("/v1/jobs/" + job)).json()
        result = (await self.client.get(path)).json()
        self.assertEqual(data["state"], "PASSED", data["attempts"])
        self.assertEqual(result["team"]["levels"], [["task3", "task1"], ["task2"]])
        self.assertEqual([a["role"] for a in data["attempts"]],
                         ["data", "software", "debug", "ai", "gate", "review"])
        self.assertEqual(data["attempts"][0]["reason"], "NO_CHANGE")
        self.assertLess(data["attempts"][1]["start"], data["attempts"][0]["end"])
        folder = self.home / "jobs" / result["job"]
        retry = json.loads((folder/"task3/2/handoff.json").read_text())
        self.assertEqual((retry["previous_role"], retry["reason"]), ("data", "NO_CHANGE"))
        handoff = json.loads((folder/"task2/1/handoff.json").read_text())
        self.assertEqual(handoff["verified_inputs"], [dict(role="debug", task="task3", files=["dataset.csv"])])
        graph = (await self.client.get("/v1/missions")).json()[0]["tasks"]
        self.assertEqual(next(t["assigned"] for t in graph if t["id"] == "task3"), "debug")

    async def test_dynamic_team_revisions_and_replanning(self):
        await self.create()
        request = dict(self.development_request(), team=dict(workers=1))
        for team in (None, {}, dict(workers=True), dict(workers=3), dict(workers=1, models={})):
            await self.post(dict(request, team=team), 409)
        await self.post(dict(request, loop=dict(mode="automatic", seconds=120, rounds=1, workers=2)), 409)
        await self.post(dict(request, action="discuss", share=dict(approved=True, files=[])), 409)
        self.assertFalse((self.root/"planner-input").exists())
        fixture = self.root / "proposal.json"
        tasks = [dict(file=f, role="software", prompt="Make changes", after=[])
                 for f in ("test_add.py", "README.md", "add.py", "design.md")]
        fixture.write_text(json.dumps(dict(title="Math", summary="Plan", tasks=tasks, team={})))
        await self.post(request, 409)
        fixture.write_text(json.dumps(dict(title="Math", summary="Plan", tasks=tasks)))
        name = (await self.post(request))["mission"]
        path = "/v1/management/" + name
        draft = (await self.client.get(path)).json()
        self.assertEqual(draft["team"], dict(levels=[["task4"], ["task3"], ["task1", "task2"]],
                                            roles=["architect", "software", "qa", "documents"]))
        edits = {t["id"]: dict(role=t["role"], prompt=t["prompt"], depends_on=t["depends_on"])
                 for t in draft["spec"]["tasks"] if t["files"]}
        update = dict(action="revise", mission=name, revision=1, job=None, mode="offline", updates=edits)
        for key, role in (("task1", "software"), ("task3", "review"), ("task3", "gate"), ("task3", [])):
            bad = dict(edits, **{key: dict(edits[key], role=role)})
            await self.post(dict(update, updates=bad), 409, "/v1/management")
        edits["task3"]["role"] = "ai"
        await self.post(update, path="/v1/management")
        await self.post(update, 409, "/v1/management")
        client = self.session()
        revised = (await client.get(path)).json()
        self.assertEqual(revised["revision"], 2)
        self.assertIn("ai", revised["team"]["roles"])
        self.assertEqual(revised["spec"]["checks"], draft["spec"]["checks"])
        await self.post(dict(action="reject", mission=name, revision=2, job=None, reason="Replan"),
                        path="/v1/management")
        fixture.write_text(json.dumps([dict(id=t["id"], files=t["files"], prompt=t["prompt"], depends_on=[])
                                        for t in revised["spec"]["tasks"] if t["files"]]))
        await self.post(dict(update, revision=2, mode="live", updates={}), path="/v1/management")
        replanned = (await self.client.get(path)).json()
        self.assertEqual(replanned["team"], revised["team"])
        self.assertEqual(replanned["revision"], 3)

    async def test_dynamic_team_preserves_explicit_edges_and_avoids_cycles(self):
        await self.create()
        tasks = [dict(file=f, role="software", prompt="Prepare this file", after=after)
                 for f, after in (("app.py", []), ("design.md", ["app.py"]),
                                  ("deploy.sh", []), ("test_app.py", []), ("guide.md", ["app.py"]))]
        fixture = self.root / "proposal.json"
        fixture.write_text(json.dumps(dict(title="Project", summary="Plan", tasks=tasks)))
        draft = await self.post(dict(self.development_request(), team=dict(workers=1)))
        plan = (await self.client.get("/v1/management/" + draft["mission"])).json()
        graph = {t["id"]: t["depends_on"] for t in plan["spec"]["tasks"] if t["files"]}
        self.assertEqual(graph, dict(task1=[], task2=["task1"], task3=["task2"], task4=["task1"], task5=["task1"]))
        plain = await self.post(dict(self.development_request(), turn=1))
        legacy = (await self.client.get("/v1/management/" + plain["mission"])).json()
        self.assertNotIn("team", legacy)
        workers = [t for t in legacy["spec"]["tasks"] if t["files"]]
        self.assertTrue(all(t["role"] == "software" for t in workers))
        edits = {t["id"]: dict(role="ai", prompt=t["prompt"], depends_on=t["depends_on"]) for t in workers}
        await self.post(dict(action="revise", mission=plain["mission"], revision=1, job=None,
                             mode="offline", updates=edits), 409, "/v1/management")

    def roadmap_save(self, mode="step"):
        return dict(action="save_roadmap", project="math", base=self.plan["base"], version=0, mode=mode,
                    items=[dict(milestone="Basics", request="Add numbers"),
                           dict(milestone="Release", request="PRIVATE future request")])

    async def test_roadmap_proposal_validation_and_persistence(self):
        await self.create()
        path = "/v1/workspace/math/roadmap"
        self.assertEqual((await self.session(False).get(path)).status_code, 403)
        save = self.roadmap_save()
        for change in (dict(version=True), dict(items=save["items"]*13), dict(mode="always"),
                       dict(base="stale"), dict(items=[dict(milestone="a", request=" ")]),
                       dict(items=[dict(save["items"][0], mission="forged")])):
            await self.post(dict(save, **change), 409)
        proposal = dict(action="propose_roadmap", project="math", base=save["base"], version=0,
                        approved=True, model="test/local", goal="Plan a calculator")
        for change in (dict(approved=1), dict(model="test/reader"), dict(goal=""), dict(files=[])):
            await self.post(dict(proposal, **change), 409)
        self.assertFalse((self.root/"planner-input").exists())
        fixture = self.root/"proposal.json"
        fixture.write_text(json.dumps([dict(save["items"][0], command="forged")]))
        await self.post(proposal, 409)
        fixture.write_text(json.dumps(save["items"][:1]))
        self.assertEqual((await self.post(proposal))["items"], save["items"][:1])
        prompt = (self.root/"planner-input").read_text()
        self.assertEqual(json.loads(prompt.splitlines()[-1]), {"goal": proposal["goal"]})
        self.assertNotIn("add.py", prompt)
        self.assertEqual((await self.client.get(path)).json()["version"], 0)
        board = await self.post(save)
        self.assertEqual(board["pending"], save["items"])
        self.assertEqual((await self.session().get(path)).json(), board)
        await self.post(save, 409)
        await self.post(proposal, 409)
        self.assertNotIn("PRIVATE", (await self.client.get("/v1/workspace")).text)
        self.assertFalse((await self.client.get("/v1/missions")).json())

    async def test_roadmap_clarification_rejection_and_release(self):
        await self.create()
        save = self.roadmap_save()
        await self.post(save)
        request = dict(self.development_request(), roadmap=1, request="Add numbers")
        for change in (dict(roadmap=True), dict(roadmap=2), dict(request="Other"),
                       dict(action="discuss", share=dict(approved=True, files=[]))):
            await self.post(dict(request, **change), 409)
        self.assertFalse((self.root/"planner-input").exists())
        fixture = self.root/"proposal.json"
        fixture.write_text(json.dumps(dict(question="Which type?")))
        self.assertIsNone((await self.post(request))["mission"])
        fixture.write_text(json.dumps(dict(title="Math", summary="Plan", tasks=[
            dict(file="add.py", role="software", prompt="Add integers", after=[])])))
        name = (await self.post(dict(request, turn=1, request="Add numbers\nSigned integers")))["mission"]
        path = "/v1/workspace/math/roadmap"
        self.assertEqual((await self.session().get(path)).json()["active"]["mission"], name)
        await self.post(dict(save, version=2), 409)
        await self.post(dict(request, turn=2, roadmap=2), 409)
        release = dict(action="release_roadmap", project="math", base=save["base"], version=2,
                       mission=name, revision=1, job=None)
        await self.post(release, 409)
        await self.post(dict(action="reject", mission=name, revision=1, job=None, reason="Revise"),
                        path="/v1/management")
        await self.post(dict(release, revision=2), 409)
        board = await self.post(release)
        self.assertIsNone(board["active"])
        self.assertEqual(board["version"], 3)
        self.assertEqual(board["pending"], save["items"])
        self.assertEqual(board["completed"], [])

    async def roadmap_result(self, mode, same=False):
        await self.create()
        save = self.roadmap_save(mode)
        if same:
            save["items"][1]["milestone"] = "Basics"
        await self.post(save)
        (self.root/"proposal.json").write_text(json.dumps(dict(title="Math", summary="Plan", tasks=[
            dict(file="add.py", role="software", prompt="Add integers", after=[])])))
        request = dict(self.development_request(), roadmap=1, request="Add numbers")
        name = (await self.post(request))["mission"]
        self.assertNotIn("PRIVATE", (self.root/"planner-input").read_text())
        approval = dict(action="approve", mission=name, revision=1, job=None)
        job = (await self.post(approval, path="/v1/management"))["job"]
        self.assertEqual((await self.client.post(f"/v1/jobs/{job}/start")).status_code, 202)
        for _ in range(150):
            await asyncio.sleep(.1)
            view = (await self.client.get("/v1/management/"+name)).json()
            if view["state"] in ("AWAITING_ACCEPTANCE", "FAILED"):
                break
        self.assertEqual(view["state"], "AWAITING_ACCEPTANCE")
        self.assertEqual(view["roadmap"], dict(milestone="Basics", position=1, mode=mode))
        advance = dict(action="advance_roadmap", project="math", base=save["base"], version=2,
                       mission=name, revision=1, job=job)
        await self.post(advance, 409)
        decision = dict(approval, action="accept", digest=view["digest"], job=job)
        return decision, advance

    async def test_roadmap_milestone_boundary_and_verified_advance(self):
        decision, advance = await self.roadmap_result("milestone")
        result = await self.post(decision, path="/v1/management")
        self.assertTrue(result["roadmap"]["paused"])
        for change in (dict(mission="other"), dict(job="old"), dict(revision=True), dict(version=1)):
            await self.post(dict(advance, **change), 409)
        child = (await self.post(advance))["project"]
        await self.post(advance, 409)
        parent = (await self.client.get("/v1/workspace/math/roadmap")).json()
        self.assertEqual(parent["successor"], child)
        await self.post(dict(self.roadmap_save(), version=parent["version"]), 409)
        saved = (await self.session().get(f"/v1/workspace/{child}/roadmap")).json()
        self.assertEqual(saved["completed"][0]["job"], decision["job"])
        self.assertEqual(saved["pending"], self.roadmap_save()["items"][1:])
        self.assertIsNone(saved["active"])
        self.assertIn("return a+b", (self.root/"state-workspaces"/child/"add.py").read_text())
        self.assertEqual((self.root/"state-workspaces/math/add.py").read_text(), "pass\n")

    async def test_roadmap_auto_advance_within_milestone(self):
        decision, advance = await self.roadmap_result("milestone", same=True)
        result = await self.post(decision, path="/v1/management")
        child = result["roadmap"]["project"]
        self.assertNotEqual(child, "math")
        await self.post(advance, 409)
        self.assertEqual(len((await self.client.get("/v1/missions")).json()), 1)
        self.assertNotIn("PRIVATE", (self.root/"planner-input").read_text())

    async def test_roadmap_auto_advance_failure_keeps_acceptance(self):
        from unittest.mock import patch
        decision, advance = await self.roadmap_result("automatic")
        with patch.object(studio.Studio, "new_project", side_effect=OSError("disk")):
            result = await self.post(decision, path="/v1/management")
        self.assertTrue(result["roadmap"]["retry"])
        board = (await self.client.get("/v1/workspace/math/roadmap")).json()
        self.assertFalse(board["successor"])
        self.assertEqual(board["active"]["state"], "ACCEPTED")
        self.assertNotEqual((await self.post(advance))["project"], "math")

    async def milestone_request(self):
        await self.create()
        for marker in ("milestone", "roadmap"):
            (self.root/marker).touch()
        (self.root/"proposal.json").write_text(json.dumps(dict(title="Math", summary="Plan", tasks=[
            dict(file="add.py", role="software", prompt="Add integers", after=[])])))
        save = self.roadmap_save()
        save["items"].insert(1, dict(milestone="Basics", request="Document the sum"))
        board = await self.post(save)
        return dict(action="run_milestone", project="math", base=save["base"], version=board["version"],
                    items=save["items"][:2], model="test/local", approved=True, approval="milestone",
                    limits=dict(token_limit=2000, cost_limit_usd=1, mode="automatic", seconds=120, workers=1, rounds=1))

    async def milestone_status(self, run_id):
        for _ in range(300):
            data = (await self.client.get("/v1/workspace/math/roadmap")).json()["run"]
            self.assertEqual(data["id"], run_id)
            if data["state"] != "RUNNING":
                return data
            await asyncio.sleep(.1)
        self.fail("Milestone did not finish")

    async def test_milestone_requires_explicit_pinned_scope(self):
        request = await self.milestone_request()
        cross = [*request["items"], self.roadmap_save()["items"][1]]
        for change in (dict(approved=1), dict(approved=False), dict(project="other"), dict(version=True),
                       dict(version=0), dict(base="stale"), dict(model="test/reader"), dict(approval="other"),
                       dict(items=[]), dict(items=cross), dict(items=request["items"][1:]), dict(approval="review"),
                       dict(items=[dict(request["items"][0], request="Replace")]), dict(memory=[])):
            await self.post(dict(request, **change), 409)
        for limits in (dict(mode="checkpoint"), dict(seconds=1), dict(workers=3), dict(token_limit=0),
                       dict(rounds=2), dict(cost_limit_usd=-1), dict(models={"software":"test/reader"})):
            await self.post(dict(request, limits=dict(request["limits"], **limits)), 409)
        self.assertFalse((self.root/"planner-input").exists())
        self.assertFalse((await self.client.get("/v1/missions")).json())

    async def test_milestone_runs_exact_prefix_and_persists_usage(self):
        request = await self.milestone_request()
        start = await self.post(request)
        await self.post(request, 409)
        data = await self.milestone_status(start["id"])
        self.assertEqual(data["state"], "COMPLETE", data)
        self.assertEqual((data["accepted"], data["tokens"]), (2, 780))
        self.assertAlmostEqual(data["cost"], .06)
        child = data["project"]
        board = (await self.session().get(f"/v1/workspace/{child}/roadmap")).json()
        self.assertEqual(board["run"], data)
        self.assertEqual(board["pending"], self.roadmap_save()["items"][1:])
        self.assertEqual(len(board["completed"]), 2)
        self.assertNotIn("PRIVATE", str(data))
        self.assertEqual([x["state"] for x in (await self.client.get("/v1/missions")).json()],
                         ["ACCEPTED", "ACCEPTED"])
        second = data["history"][1]
        review = (await self.client.get("/v1/management/"+second["mission"])).json()
        self.assertEqual(review["policy"]["token_limit"], 1480)
        self.assertAlmostEqual(review["policy"]["cost_limit_usd"], .96)
        self.assertIn("Call add", (self.root/"state-workspaces"/child/"README.md").read_text())
        self.assertEqual((self.root/"state-workspaces/math/add.py").read_text(), "pass\n")
        await self.post(request, 409)

    async def test_milestone_cost_stop_after_planning(self):
        request = await self.milestone_request()
        request["limits"]["cost_limit_usd"] = .01
        data = await self.milestone_status((await self.post(request))["id"])
        self.assertEqual(data["reason"], "Cost limit reached")
        self.assertEqual(data["tokens"], 130)
        self.assertEqual(data["history"], [])
        self.assertEqual((await self.client.get("/v1/missions")).json(), [])
        await self.post(request, 409)

    async def test_milestone_token_stop_before_review(self):
        request = await self.milestone_request()
        request["limits"]["token_limit"] = 260
        data = await self.milestone_status((await self.post(request))["id"])
        self.assertEqual(data["reason"], "Token limit reached")
        self.assertEqual((data["tokens"], data["accepted"]), (260, 0))
        job = (await self.client.get("/v1/jobs/"+data["history"][0]["job"])).json()
        self.assertNotIn("review", [a["role"] for a in job["attempts"]])

    async def test_milestone_review_waits_for_operator(self):
        request = await self.milestone_request()
        request.update(approval="review", items=request["items"][:1])
        data = await self.milestone_status((await self.post(request))["id"])
        self.assertEqual(data["accepted"], 0)
        self.assertEqual(data["state"], "PAUSED")
        board = (await self.client.get("/v1/workspace/math/roadmap")).json()
        self.assertEqual(board["active"]["state"], "AWAITING_ACCEPTANCE")
        self.assertFalse(board["successor"])

    async def test_milestone_unmetered_planning_and_clarification(self):
        request = await self.milestone_request()
        (self.root/"unmetered").touch()
        data = await self.milestone_status((await self.post(request))["id"])
        self.assertEqual(data["reason"], "Planner usage unavailable")
        (self.root/"unmetered").unlink()
        request["version"] += 1
        (self.root/"proposal.json").write_text(json.dumps(dict(question="What type?")))
        data = await self.milestone_status((await self.post(request))["id"])
        self.assertIn("clarification", data["reason"])
        self.assertFalse((await self.client.get("/v1/missions")).json())

    async def test_milestone_stop_interrupts_and_prevents_next_plan(self):
        request = await self.milestone_request()
        (self.root/"hold").touch()
        started = await self.post(request)
        for _ in range(150):
            if (self.root/"running").exists():
                break
            await asyncio.sleep(.1)
        stop = dict(action="stop_milestone", project="math", id=started["id"])
        await self.post(dict(stop, id="unknown"), 409)
        await self.post(stop)
        result = await self.milestone_status(started["id"])
        self.assertEqual(result["reason"], "Stop requested")
        self.assertEqual(result["accepted"], 0)
        self.assertEqual(len(result["history"]), 1)
        self.assertEqual((await self.client.get("/v1/missions")).json()[0]["state"], "INTERRUPTED")
        await self.post(stop, 409)

    async def test_milestone_reviewer_rejection_blocks_next_item(self):
        request = await self.milestone_request()
        (self.root/"reject-review").touch()
        data = await self.milestone_status((await self.post(request))["id"])
        self.assertEqual(data["state"], "PAUSED")
        self.assertEqual((len(data["history"]), data["accepted"]), (1, 0))
        job = (await self.client.get("/v1/jobs/"+data["history"][0]["job"])).json()
        self.assertEqual(job["attempts"][-1]["reason"], "REVIEW_REJECTED")
        self.assertEqual(len((await self.client.get("/v1/workspace")).json()), 1)

    @unittest.skipUnless((studio.runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_milestone_repairs_and_charges_the_shared_budget(self):
        self.project["files"].append(upload("test_add.py", b"import add\ndef test_sum(): assert add.add(1,2)==3\n"))
        request = await self.milestone_request()
        request.update(items=request["items"][:1])
        (self.root/"retry").touch()
        data = await self.milestone_status((await self.post(request))["id"])
        self.assertEqual(data["state"], "COMPLETE", data)
        self.assertEqual(data["tokens"], 520)
        review = (await self.client.get("/v1/management/"+data["history"][0]["mission"])).json()
        self.assertEqual(review["roadmap"]["supervision"], "milestone")
        self.assertEqual([x["passed"] for x in review["evidence"]], [0, 1])

    async def test_milestone_deadline_and_abandoned_record(self):
        from unittest.mock import patch
        from aidc import milestones, missions
        request = await self.milestone_request()
        original = milestones.Runner.authorize

        def expired(runner, db):
            original(runner, db)
            runner.deadline = 0

        with patch.object(milestones.Runner, "authorize", expired):
            data = await self.milestone_status((await self.post(request))["id"])
        self.assertEqual(data["reason"], "Time limit reached")
        self.assertFalse((self.root/"planner-input").exists())
        data["state"] = "RUNNING"
        with missions.database(self.home, write=True) as db:
            db.execute("UPDATE milestone_runs SET state='RUNNING',summary=?", (json.dumps(data),))
        board = (await self.session().get("/v1/workspace/math/roadmap")).json()
        self.assertEqual(board["run"]["state"], "INTERRUPTED")
        self.assertFalse((self.root/"planner-input").exists())
