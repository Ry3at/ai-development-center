"""In-process HTTP requests use a disposable state folder and never open TCP."""
import asyncio
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest

from aidc import dashboard
from aidc.demo import sample
from aidc.store import Run, exclusive
from aidc.config import Problem

try:
    import httpx
    from aidc.api import create_app
except ModuleNotFoundError as e:
    if e.name not in ("httpx", "fastapi"):
        raise
    httpx = None


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def test_projection_excludes_prompts_and_paths(self):
        repo, spec = sample(self.home)
        spec["title"] = "</script><b>escaped</b>"
        spec["tasks"][0]["prompt"] = "PRIVATE_PROMPT"
        meta = dict(source=str(repo), spec=spec, mode="demo", base="123", model="unused")
        with closing(Run.create(self.home, meta, queued=True, quiet=True)) as run:
            data = dashboard.details(run)
            self.assertNotIn("PRIVATE_PROMPT", json.dumps(data))
            self.assertNotIn(str(repo), json.dumps(data))
            with self.assertRaises(Problem):
                dashboard.patch_view(run)
        with closing(Run.create(self.home, dict(meta, mode="run"), quiet=True)) as run:
            self.assertEqual(len(dashboard.board(self.home, demos=True)["jobs"]), 1)
            if (dashboard.DIST / "app.js").is_file():
                html = dashboard.export(self.home).read_text()
                self.assertNotIn(run.path.name, html)
                self.assertNotIn("PRIVATE_PROMPT", html)
                self.assertNotIn("</script><b>", html)
                self.assertIn(r"\u003c/script>", html)
                self.assertNotIn('src="/app.js"', html)
                self.assertIn('id="snapshot"', html)

    def test_patch_size_and_links(self):
        _, spec = sample(self.home)
        with closing(Run.create(self.home, {"spec":spec}, quiet=True)) as run:
            run.job("PASSED")
            patch = run.path / "result.patch"
            patch.write_bytes(b"A" * (dashboard.PATCH_LIMIT + 5))
            result = dashboard.patch_view(run)
            self.assertEqual(len(result["text"]), dashboard.PATCH_LIMIT)
            self.assertTrue(result["truncated"])
            patch.unlink()
            patch.symlink_to(run.path / "run.db")
            with self.assertRaises(Problem):
                dashboard.patch_view(run)


@unittest.skipUnless(httpx, "requires requirements-dashboard.txt")
class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.app = app = create_app(self.home, "test-secret", 8765)
        self.client = httpx.AsyncClient(base_url="http://127.0.0.1:8765",
                                       transport=httpx.ASGITransport(app=app),
                                       headers={"Authorization":"Bearer test-secret"})
        self.addAsyncCleanup(self.client.aclose)
        # Some restricted hosts allow socketpair creation but block cross-thread wakeups.
        async def tick():
            while True:
                await asyncio.sleep(.01)
        self.ticker = asyncio.create_task(tick())
        self.addCleanup(self.ticker.cancel)

    async def submit(self, n=1):
        res = await self.client.post("/v1/jobs", headers={"Idempotency-Key":f"test-submission-{n}"})
        self.assertEqual(res.status_code, 202, res.text)
        return res.json()["id"]

    async def test_role_catalog_is_scoped(self):
        from aidc.agents import ROLES
        res = await self.client.get("/v1/agents", headers={"Authorization":""})
        self.assertEqual(res.status_code, 401)
        roles = (await self.client.get("/v1/agents")).json()
        self.assertEqual(set(roles), ROLES)
        self.assertNotIn("planner", roles)
        self.assertNotIn(str(self.home), json.dumps(roles))

    async def test_missions_are_private_and_read_only(self):
        from aidc import missions
        _, spec = sample(self.home, True)
        spec["tasks"][0]["prompt"] = "PRIVATE_PROMPT"
        with missions.database(self.home, write=True) as db:
            policy = dict(source=str(self.home), model="test/local", lessons=[dict(id=1, text="PRIVATE_LESSON")],
                          policy=dict(workers=1, models=dict(review="test/reader")))
            db.execute("INSERT INTO missions VALUES(?,?,?)", ("example", "PRIVATE_GOAL", json.dumps(policy)))
            db.execute("INSERT INTO plans(name,n,spec,origin) VALUES(?,?,?,?)",
                       ("example", 1, json.dumps(spec), "import"))
            missions.remember(db, "example", 1, "NOTE", "PRIVATE_NOTE")
        path = "/v1/missions"
        self.assertEqual((await self.client.get(path, headers={"Authorization":""})).status_code, 401)
        self.assertEqual((await self.client.post(path)).status_code, 405)
        data = (await self.client.get(path)).json()
        self.assertEqual(data[0]["state"], "DRAFT")
        self.assertEqual(data[0]["lesson_count"], 1)
        self.assertEqual(data[0]["policy"]["models"]["review"], "test/reader")
        self.assertEqual(data[0]["tasks"][0]["files"], ["add.py"])
        for secret in ["PRIVATE", "unittest", str(self.home)]:
            self.assertNotIn(secret, json.dumps(data))

    async def test_access_controls(self):
        for headers, status in [({"Authorization":""},401),({"Host":"untrusted.local"},403),
                                ({"Origin":"https://other.invalid"},403)]:
            self.assertEqual((await self.client.get("/v1/jobs",headers=headers)).status_code, status)
        self.assertEqual((await self.client.post("/v1/jobs",json={"live":True})).status_code,400)
        self.assertEqual((await self.client.post("/v1/jobs?mode=run")).status_code,400)
        self.assertEqual((await self.client.post("/v1/jobs")).status_code,400)
        self.assertEqual((await self.client.get("/v1/jobs/config.json")).status_code,409)
        self.assertEqual((await self.client.get("/v1/jobs")).json()["jobs"],[])
        if (dashboard.DIST / "index.html").is_file():
            index = await self.client.get("/")
            self.assertNotIn("test-secret",index.text)
            self.assertIn("frame-ancestors 'none'",index.headers["content-security-policy"])
            self.assertEqual(index.headers["cache-control"],"no-store")
            self.assertIn("aidc-app",index.text)

    async def test_submit_deduplicate_cancel_and_replay(self):
        key = await self.submit()
        self.assertEqual(key, await self.submit())
        self.assertEqual(len((await self.client.get("/v1/jobs")).json()["jobs"]),1)
        route = "/v1/jobs/"+key
        first = (await self.client.get(route)).json()
        self.assertEqual(first["state"],"QUEUED")
        self.assertEqual((await self.client.get(route+"/patch")).status_code,409)
        self.assertEqual((await self.client.post(route+"/cancel")).status_code,202)
        self.assertEqual((await self.client.post(route+"/cancel")).status_code,409)
        events = (await self.client.get(route+"?after=1")).json()["events"]
        self.assertEqual([e["state"] for e in events],["CANCELLED"])
        self.assertEqual((await self.client.get(route+"?after=-1")).status_code,400)
        self.assertEqual((await self.client.post("/v1/work")).status_code,409)

    async def test_provider_is_read_only(self):
        _, spec = sample(self.home)
        with closing(Run.create(self.home,dict(mode="run",spec=spec,model="fake/test",base="abc"),
                                queued=True,quiet=True)) as run:
            route = "/v1/jobs/"+run.path.name
            self.assertEqual((await self.client.post(route+"/cancel")).status_code,403)
            self.assertEqual((await self.client.post("/v1/work")).status_code,409)
            self.assertEqual(run.state(),"QUEUED")

    async def test_real_background_one_job_and_patch(self):
        a,b = await self.submit(),await self.submit(2)
        route = "/v1/jobs/"+a
        with exclusive(self.home):
            self.assertEqual((await self.client.post("/v1/work")).status_code,409)
        self.assertEqual((await self.client.post("/v1/work")).status_code,202)
        for _ in range(120):
            await asyncio.sleep(.12)
            detail = (await self.client.get(route)).json()
            if detail["state"] == "PASSED":
                try:
                    with exclusive(self.home):
                        break
                except Problem:
                    pass
        else:
            self.fail(str(detail))
        self.assertEqual(len(detail["attempts"]),5)
        self.assertTrue(all("last_activity" in a for a in detail["attempts"]))
        self.assertEqual(detail["passed"],3)
        self.assertEqual((await self.client.get("/v1/jobs/"+b)).json()["state"],"QUEUED")
        patch = (await self.client.get(route+"/patch")).json()
        self.assertIn("+def add",patch["text"])
        self.assertFalse(patch["truncated"])

    async def test_shutdown_closes_queued_event_stream_without_cancelling_job(self):
        path = "/v1/jobs/" + await self.submit()
        started = asyncio.Event()
        def stopping():
            if started.is_set():
                return True
            started.set()
            return False
        self.app.state.stopping = stopping
        response = await asyncio.wait_for(self.client.get(path+"/events"), timeout=3)
        self.assertIn("QUEUED", response.text)
        self.assertEqual((await self.client.get(path)).json()["state"], "QUEUED")

    async def test_event_stream_replay_and_resource_privacy(self):
        path = "/v1/jobs/" + await self.submit() + "/events"
        self.assertEqual((await self.client.get(path, headers={"Authorization":""})).status_code,401)
        self.assertEqual((await self.client.get(path+"?after=-1")).status_code,400)
        self.assertEqual((await self.client.get(path, headers={"Last-Event-ID":"x"})).status_code,400)
        self.assertEqual((await self.client.post(path.replace("/events","/cancel"))).status_code,202)
        res = await self.client.get(path, headers={"Last-Event-ID":"1"})
        self.assertIn("text/event-stream", res.headers["content-type"])
        self.assertIn("id: 2", res.text)
        self.assertIn("CANCELLED", res.text)
        self.assertNotIn("QUEUED", res.text)
        self.assertEqual((await self.client.get(path+"?after=2")).text, "")
        profile = (await self.client.get("/v1/resources")).json()
        self.assertIn(profile["slots"], (0,1,2))
        self.assertNotIn("opencode", profile)
        self.assertNotIn("model", profile)
