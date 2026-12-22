"""Project approval and dispatch with isolated state and a local stand-in worker."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from aidc import projects, workspace
from aidc.config import Problem, load_config
from aidc.demo import sample
from aidc.store import Run, exclusive


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="aidc plans ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "state"
        self.repo, self.spec = sample(self.root)
        self.manifest = self.root / "reviewed.json"
        self.manifest.write_text(json.dumps(self.spec))
        self.worker = self.root / "local worker"
        self.worker.write_text("""#!/usr/bin/env python3
from pathlib import Path
import sys
if '--help' in sys.argv:
    print('--model --agent --format --standalone')
    sys.exit(0)
assert sys.argv[sys.argv.index('--model')+1]=='local/test'
prompt = sys.argv[-1].split('Task:')[-1]
if 'Implement add' in prompt:
    Path('add.py').write_text('def add(a,b): return a+b')
elif 'Implement multiply' in prompt:
    Path('multiply.py').write_text('def multiply(a,b): return a*b')
else:
    Path('total.py').write_text('from add import add\\nfrom multiply import multiply\\ndef total(a,b,c): return add(multiply(a,b),c)')
print('{"type":"step_finish"}')
""")
        self.worker.chmod(0o700)
        self.cfg = dict(load_config(self.home), opencode=str(self.worker), model="local/test")
        (self.home / "config.json").write_text(json.dumps(self.cfg))

    def cli(self, *args, expected=0):
        proc = subprocess.run([sys.executable, "-m", "aidc", "--home", str(self.home), *args],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc.stdout + proc.stderr

    def add(self, name="math"):
        return projects.register(self.home, self.cfg, name, self.repo, self.manifest)

    def job(self, key):
        run = Run(self.home / "jobs" / key, quiet=True)
        self.addCleanup(run.close)
        return run

    def test_graph_order_and_privacy(self):
        self.spec["tasks"].reverse()
        self.manifest.write_text(json.dumps(self.spec))
        self.add()
        plan, = projects.catalog(self.home)
        self.assertFalse(plan["enabled"])
        self.assertEqual([n["level"] for n in plan["tasks"]], [0, 0, 1])
        self.assertEqual(plan["tasks"][-1]["depends"], ["addition", "multiplication"])
        self.assertNotIn(str(self.repo), json.dumps(plan))
        self.assertNotIn("Implement", json.dumps(plan))
        self.assertNotIn("unittest", json.dumps(plan))
        self.assertNotIn(str(self.worker), json.dumps(plan))

    def test_invalid_registration_and_conflicts(self):
        self.assertRaises(Problem, self.add, "../outside")
        self.add()
        self.assertRaises(Problem, self.add)
        self.spec["tasks"][0]["depends_on"] = ["total"]
        self.manifest.write_text(json.dumps(self.spec))
        self.assertRaises(Problem, self.add, "bad")
        with exclusive(self.home):
            self.assertRaises(Problem, projects.remove, self.home, "math")
        self.assertEqual(len(projects.catalog(self.home)), 1)

    def test_modified_revision_and_worker_block_dispatch(self):
        plan = self.add()
        key = projects.enqueue(self.home, self.cfg, plan)
        job = self.job(key)
        (self.repo / "dirty").write_text("dirty")
        self.assertRaises(Problem, projects.enqueue, self.home, self.cfg, plan)
        self.cli("dispatch", key, "--live", expected=2)
        (self.repo / "dirty").unlink()
        for change in ({"model":"other/model"}, {"opencode":"/bin/false"}):
            self.assertRaises(Problem, projects.verify, self.home, job.meta(), self.cfg | change)
        workspace.git(self.repo, "commit", "--allow-empty", "-qm", "change")
        self.assertIn("checkout changed", self.cli("work", "--live", expected=2))
        self.assertEqual(job.state(), "QUEUED")
        self.assertFalse(any(t["tries"] for t in job.rows().values()))

    def test_revocation_invalidates_pending_job(self):
        plan = self.add()
        key = projects.enqueue(self.home, self.cfg, plan)
        self.cli("project", "remove", "math")
        self.assertFalse(projects.catalog(self.home))
        self.cli("dispatch", key, "--live", expected=2)
        replacement = self.add()
        self.assertNotEqual(plan["registration"], replacement["registration"])
        self.assertIn("registration changed", self.cli("dispatch", key, "--live", expected=2))
        self.cli("cancel", key)
        self.assertEqual(self.job(key).state(), "CANCELLED")

    def test_exact_dispatch_and_frozen_manifest(self):
        self.cli("project", "add", "math", self.repo, self.manifest)
        self.assertIn("Stage 2 total", self.cli("project", "list"))
        self.manifest.write_text("invalid after review")
        self.cli("project", "queue", "math", expected=2)
        first, second = [self.cli("project", "queue", "math", "--live").split()[1] for _ in range(2)]
        self.cli("dispatch", second, expected=2)
        self.cli("dispatch", second, "--live")
        self.cli("dispatch", second, "--live", expected=2)
        self.assertEqual(self.job(first).state(), "QUEUED")
        job = self.job(second)
        self.assertEqual(job.state(), "PASSED")
        workspace.git(self.repo, "apply", "--check", "-", data=(job.path / "result.patch").read_bytes())
        self.assertEqual(workspace.revision(self.repo), job.meta()["base"])

    def test_dashboard_scope_and_background_dispatch(self):
        try:
            import httpx
            from aidc.api import create_app
        except ModuleNotFoundError:
            self.skipTest("dashboard dependencies unavailable")
        import asyncio
        plan = self.add()
        other = self.add("other")
        route = "/v1/projects/" + plan["registration"] + "/jobs"
        headers = {"Authorization":"Bearer test", "Idempotency-Key":"a-test-submission"}

        async def tick():
            while True:
                await asyncio.sleep(.01)

        async def check():
            timer = asyncio.create_task(tick())
            def client(name=None):
                app = create_app(self.home, "test", 8888, live_project=name)
                return httpx.AsyncClient(base_url="http://127.0.0.1:8888", headers=headers,
                                         transport=httpx.ASGITransport(app=app))
            async with client() as c:
                self.assertEqual((await c.post(route)).status_code, 403)
            async with client("math") as c:
                catalog = (await c.get("/v1/projects")).json()
                self.assertEqual([p["enabled"] for p in catalog], [True, False])
                self.assertEqual((await c.post(route, json={"repo":"untrusted"})).status_code, 400)
                self.assertEqual((await c.post("/v1/projects/"+other["registration"]+"/jobs")).status_code, 403)
                another = projects.enqueue(self.home, self.cfg, other)
                self.assertEqual((await c.post("/v1/jobs/"+another+"/start")).status_code,403)
                key = (await c.post(route)).json()["id"]
                self.assertEqual(key, (await c.post(route)).json()["id"])
                start = "/v1/jobs/"+key+"/start"
                async with client() as readonly:
                    self.assertEqual((await readonly.post(start)).status_code,403)
                self.assertEqual((await c.post(start)).status_code,202)
                job = self.job(key)
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    if job.state() == "PASSED":
                        try:
                            with exclusive(self.home):
                                break
                        except Problem:
                            pass
                    await asyncio.sleep(.05)
                self.assertEqual(job.state(),"PASSED")
                self.assertEqual(self.job(another).state(),"QUEUED")
                self.assertEqual((await c.post(start)).status_code,409)
                projects.remove(self.home, "math")
                self.add()
                self.assertEqual((await c.post(route, headers={"Idempotency-Key":"another-submission"})).status_code,409)
                self.assertFalse(any(p["enabled"] for p in (await c.get("/v1/projects")).json()))
            timer.cancel()
        asyncio.run(check())
