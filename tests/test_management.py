"""Management is limited to the launch snapshot and drafts created through that session."""
import asyncio
import json
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest

from aidc import config, missions
from aidc.__main__ import main
from aidc.demo import sample
from aidc.dashboard import record
from aidc.store import exclusive

try:
    import httpx
    from aidc.api import create_app
except ModuleNotFoundError as e:
    if e.name not in ("httpx", "fastapi"):
        raise
    httpx = None


@unittest.skipUnless(httpx, "requires requirements-dashboard.txt")
class ManagementTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.home = root / "state"
        self.repo, spec = sample(root, True)
        exe = root / "fake"
        exe.write_bytes(Path(__file__).with_name("fixtures").joinpath("management_worker.py").read_bytes())
        exe.chmod(0o700)
        cfg = dict(config.load_config(self.home), opencode=str(exe), model="test/local")
        (self.home / "config.json").write_text(json.dumps(cfg))
        brief = root / "brief"
        brief.write_text(json.dumps(dict(title="Math", goal="Implement add", targets={"add.py":spec["checks"]},
                                         checks=spec["checks"])))
        self.raw = root / "proposal.json"
        self.raw.write_text(json.dumps([{k:v for k,v in spec["tasks"][0].items() if k != "checks"}]))
        policy = root / "policy"
        policy.write_text(json.dumps(dict(workers=1, token_limit=5000, cost_limit_usd=1)))
        for name in ("math", "other"):
            self.cli("create", name, self.repo, brief, "--policy", policy, "--from-opencode", self.raw)
        self.cli("note", "math", "PRIVATE")
        # Keep ASGI thread completions responsive on hosts that restrict socketpair wakeups.
        async def tick():
            while True:
                await asyncio.sleep(.01)
        ticker = asyncio.create_task(tick())
        self.addCleanup(ticker.cancel)
        self.client = self.session("math")
        self.draft = dict(action="create", mission="math", revision=1, mode="offline", name="child",
                          title="New math", goal="Support negative inputs", prompts={"addition":"Add two integers"},
                          assignments={"addition":"debug"}, policy=dict(models={"review":"test/reader"},
                          workers=1, token_limit=2000, cost_limit_usd=0.25))
        self.approve = dict(action="approve", mission="math", revision=1, job=None)

    def cli(self, *args):
        self.assertEqual(main(["--home", str(self.home), "mission", *map(str, args)]), 0)

    def session(self, name=None):
        app = create_app(self.home, "test", 8888, manage=name, allow_models=["test/reader"] if name else [])
        client = httpx.AsyncClient(base_url="http://127.0.0.1:8888", headers={"Authorization":"Bearer test"},
                                   transport=httpx.ASGITransport(app=app))
        self.addAsyncCleanup(client.aclose)
        return client

    async def post(self, payload, expected=200):
        response = await self.client.post("/v1/management", json=payload)
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    async def test_scope_and_protocol(self):
        path = "/v1/management"
        default = self.session()
        self.assertIsNone((await default.get(path)).json())
        self.assertEqual((await default.get(path+"/math")).status_code, 403)
        self.assertNotEqual((await default.post(path, json=self.approve)).status_code, 200)
        self.assertEqual((await self.client.get(path+"/other")).status_code, 403)
        self.assertEqual((await self.client.get(path+"/math", headers={"Authorization":""})).status_code, 401)
        self.assertEqual((await self.client.post(path, json=self.draft, headers={"Origin":"http://bad"})).status_code, 403)
        self.assertEqual((await self.client.post(path+"?x=1", json=self.draft)).status_code, 400)
        for data in [b'{"mission":"math","mission":"other"}', b'[]', b'{' + b'x'*524288]:
            res = await self.client.post(path, content=data, headers={"Content-Type":"application/json"})
            self.assertEqual(res.status_code, 400)
        await self.post(dict(self.approve, mission="other"), 403)
        inspected = (await self.client.get(path+"/math")).text
        self.assertIn("unittest", inspected)
        for secret in ("PRIVATE", str(self.home.parent)):
            self.assertNotIn(secret, inspected)
        self.assertNotIn("unittest", (await self.client.get("/v1/missions")).text)
        self.cli("approve", "other", "1", "--live")
        job = next(m["job"] for m in missions.catalog(self.home) if m["name"] == "other")
        for action in ("cancel", "start", "resume", "stop"):
            self.assertEqual((await self.client.post(f"/v1/jobs/{job}/{action}")).status_code, 403)

    async def test_draft_restrictions_and_snapshot(self):
        self.assertRaises(config.Problem, create_app, self.home, "test", 8888, manage="math",
                          allow_models=["other/provider"])
        for patch in [dict(checks=[["true"]]), dict(repo="/tmp"), dict(files=["elsewhere"]),
                      dict(revision=True), dict(assignments=dict(addition="gate")), dict(mode="live"),
                      dict(prompts={"wrong":"test"}), dict(name="../bad"), dict(title="")]:
            await self.post(dict(self.draft, **patch), 409)
        for override in [dict(workers=2), dict(token_limit=9999), dict(cost_limit_usd=2),
                         dict(models=dict(debug="test/extra")), dict(recover_abandoned=True)]:
            await self.post(dict(self.draft, policy=dict(self.draft["policy"], **override)), 409)
        await self.post(dict(self.draft, policy=dict(workers=1)), 409)
        self.assertFalse((self.home.parent / "planner-input").exists())
        await self.post(self.draft)
        await self.post(self.draft, 409)
        self.assertEqual((await self.session("math").get("/v1/management/child")).status_code, 403)
        view = (await self.client.get("/v1/management/child")).json()
        self.assertEqual([t["role"] for t in view["spec"]["tasks"]], ["debug", "gate", "review"])
        self.assertEqual(view["spec"]["tasks"][0]["prompt"], "Add two integers")
        self.assertEqual(view["spec"]["tasks"][0]["checks"], view["spec"]["checks"])
        self.assertEqual(view["state"], "DRAFT")
        self.assertIsNone(view["job"])
        await self.post(dict(self.approve, mission="child", action="reject", reason="Needs work"))
        self.assertEqual((await self.client.get("/v1/management/child")).json()["state"], "REJECTED")

    async def test_stale_session_and_dirty_checkout(self):
        dirty = self.repo / "dirty"
        dirty.touch()
        await self.post(self.approve, 409)
        await self.post(self.draft, 409)
        dirty.unlink()
        self.cli("reject", "math", "1", "Needs work")
        self.cli("replan", "math", "1", "--from-opencode", self.raw)
        self.assertEqual((await self.client.get("/v1/management/math")).status_code, 409)
        await self.post(dict(self.approve, revision=2), 409)

    async def test_planner_dispatch_and_patch_acceptance(self):
        await self.post(dict(self.draft, mode="live", prompts={}))
        self.assertIn(self.draft["goal"], (self.home.parent / "planner-input").read_text())
        approval = dict(self.approve, mission="child")
        job = (await self.post(approval))["job"]
        await self.post(approval, 409)
        route = f"/v1/jobs/{job}"
        self.assertEqual((await self.client.post(route+"/start")).status_code, 202)
        for _ in range(150):
            await asyncio.sleep(.05)
            view = await self.client.get("/v1/management/child")
            if view.status_code == 200 and view.json()["state"] == "AWAITING_ACCEPTANCE":
                break
        data = view.json()
        self.assertIn("return a+b", data["patch"])
        decision = dict(approval, action="accept", digest=data["digest"], job=job)
        await self.post(dict(decision, job="wrong"), 409)
        await self.post(dict(decision, digest="wrong"), 409)
        with record(self.home, job) as run:
            patch = run.path / "result.patch"
            original = patch.read_bytes()
            patch.write_text("changed")
            await self.post(decision, 409)
            patch.write_bytes(original)
        await self.post(decision)
        self.assertEqual((await self.client.get("/v1/management/child")).json()["state"], "ACCEPTED")

    async def test_stop_and_resume_only_the_authorized_job(self):
        root = self.home.parent
        self.cli("create", "retry", self.repo, root / "brief", "--from-opencode", self.raw)
        control = self.session("retry")
        result = await control.post("/v1/management", json=dict(self.approve, mission="retry"))
        job = result.json()["job"]
        route = f"/v1/jobs/{job}"
        hold = root / "hold"
        hold.touch()
        self.assertEqual((await control.post(route+"/start")).status_code, 202)
        for _ in range(150):
            if (root / "running").exists():
                break
            await asyncio.sleep(.05)
        self.assertTrue((root / "running").exists())
        self.assertEqual((await self.client.post(route+"/stop")).status_code, 403)
        self.assertEqual((await control.post(route+"/stop")).status_code, 202)
        hold.unlink()

        async def wait_for(state):
            for _ in range(200):
                await asyncio.sleep(.05)
                try:
                    with exclusive(self.home), record(self.home, job) as run:
                        if run.state() == state:
                            return run.rows()["addition"]["tries"]
                except config.Problem:
                    continue
            self.fail(f"Job never reached {state}")

        self.assertEqual(await wait_for("INTERRUPTED"), 1)
        self.assertEqual((await self.client.post(route+"/resume")).status_code, 403)
        self.assertEqual((await control.post(route+"/resume")).status_code, 202)
        self.assertEqual(await wait_for("PASSED"), 2)
        self.assertEqual((await control.post(route+"/resume")).status_code, 409)

    async def test_history_and_revision_scope(self):
        path = "/v1/management/math/history"
        self.assertEqual((await self.session().get(path)).status_code, 403)
        self.assertEqual((await self.client.get("/v1/management/other/history")).status_code, 403)
        old = self.session("math")
        edit = dict(prompt="Support large integers", depends_on=[])
        change = dict(self.approve, action="revise", mode="offline", updates=dict(addition=edit))
        for bad in [dict(edit, files=["outside"]), dict(edit, role="debug"), dict(edit, checks=[["true"]]),
                    dict(edit, depends_on=["mission-review"]), dict(edit, depends_on=["addition"])]:
            await self.post(dict(change, updates=dict(addition=bad)), 409)
        self.assertEqual((await self.client.get(path)).json()["revisions"][0]["state"], "DRAFT")
        await self.post(change)
        await self.post(change, 409)
        self.assertEqual((await old.get(path)).status_code, 409)
        self.assertEqual((await old.post("/v1/management", json=dict(self.approve, revision=2))).status_code, 409)
        history = (await self.client.get(path)).json()
        self.assertEqual([r["state"] for r in history["revisions"]], ["DRAFT", "SUPERSEDED"])
        self.assertEqual(history["changes"][0]["field"], "prompt")
        self.assertEqual(history["changes"][0]["after"], edit["prompt"])
        self.assertEqual(history["base"], 1)
        self.assertNotIn("PRIVATE", json.dumps(history))
        await self.post(dict(self.approve, revision=2, action="reject", reason="PRIVATE"))
        await self.post(dict(change, revision=2, mode="live", updates={}))
        request = (self.home.parent / "planner-input").read_text()
        self.assertIn("REJECTED", request)
        self.assertNotIn("PRIVATE", request)
        latest = (await self.client.get(path)).json()
        self.assertEqual(latest["revision"], 3)
        self.assertEqual(latest["base"], 2)
        self.assertEqual(latest["changes"][0]["before"], edit["prompt"])
        self.assertNotIn("PRIVATE", json.dumps(latest))
        self.assertEqual((await self.client.get(path+"?base=1")).json()["changes"], [])
        self.assertEqual((await self.client.get(path+"?base=3")).status_code, 409)
        self.assertEqual((await self.client.get(path+"?base=0")).status_code, 409)
        self.assertEqual((await self.client.get("/v1/management/math")).json()["policy"]["token_limit"], 5000)

    async def test_replan_requires_terminal_or_rejected_revision(self):
        change = dict(self.approve, action="revise", mode="live", updates={})
        await self.post(change, 409)
        job = (await self.post(self.approve))["job"]
        await self.post(dict(change, job=job), 409)
        self.assertFalse((self.home.parent / "planner-input").exists())
        self.assertEqual((await self.client.post(f"/v1/jobs/{job}/cancel")).status_code, 202)
        await self.post(change, 409)
        await self.post(dict(change, job=job))
        history = (await self.client.get("/v1/management/math/history")).json()
        self.assertEqual(history["revisions"][1]["job"], job)
        self.assertEqual(history["revisions"][1]["state"], "CANCELLED")
        self.assertIsNone(history["revisions"][0]["job"])
        self.assertEqual(history["revisions"][0]["state"], "DRAFT")

    async def test_dependency_changes_rebuild_local_gate(self):
        from aidc.demo import EXAMPLES
        data = json.loads((EXAMPLES / "job.json").read_text())
        self.raw.write_text(json.dumps([{k:v for k,v in t.items() if k != "checks"} for t in data["tasks"]]))
        self.cli("create", "full", self.repo, EXAMPLES / "brief.json", "--from-opencode", self.raw)
        control = self.session("full")
        edits = {t["id"]:dict(prompt=t["prompt"], depends_on=t["depends_on"]) for t in data["tasks"]}
        change = dict(action="revise", mission="full", revision=1, job=None, mode="offline", updates=edits)
        edits["addition"]["depends_on"] = ["total"]
        self.assertEqual((await control.post("/v1/management", json=change)).status_code, 409)
        edits["addition"]["depends_on"] = []
        edits["total"]["depends_on"] = ["addition"]
        self.assertEqual((await control.post("/v1/management", json=change)).status_code, 200)
        result = (await control.get("/v1/management/full/history")).json()
        self.assertEqual({c["task"] for c in result["changes"]}, {"total", "mission-check"})
        plan = (await control.get("/v1/management/full")).json()
        self.assertEqual(set(plan["spec"]["tasks"][-2]["depends_on"]), {"multiplication", "total"})

    async def test_cancel_and_control_authorization(self):
        job = (await self.post(self.approve))["job"]
        route = f"/v1/jobs/{job}"
        self.assertEqual((await self.session().post(route+"/start")).status_code, 403)
        self.assertEqual((await self.client.post(route+"/resume")).status_code, 409)
        self.assertEqual((await self.client.post(route+"/cancel")).status_code, 202)
        self.assertEqual((await self.client.post(route+"/start")).status_code, 409)

    async def test_daily_budget_combines_planning_and_jobs(self):
        from aidc.usage import daily
        path = self.home / "config.json"
        cfg = dict(config.load_config(self.home), daily_cost_limit_usd=.02)
        path.write_text(json.dumps(cfg))
        await self.post(dict(self.draft, mode="live", prompts={}))
        job = (await self.post(self.approve))["job"]
        other = (await self.post(dict(self.approve, mission="child")))["job"]
        batch = subprocess.run([sys.executable, "-m", "aidc", "--home", str(self.home), "work", "--live"],
                               capture_output=True, timeout=30)
        self.assertEqual(batch.returncode, 2, batch.stderr)
        with record(self.home, job) as run:
            self.assertEqual(run.state(), "INTERRUPTED")
            self.assertEqual(run.rows()["mission-check"]["state"], "PASSED")
            self.assertEqual(run.rows()["mission-review"]["tries"], 0)
        with record(self.home, other) as run:
            self.assertEqual(run.state(), "QUEUED")
        self.assertIn("Daily reported cost", daily(self.home, cfg)["stop"])
        self.assertEqual(daily(self.home, cfg)["tokens"], 260)
        await self.post(dict(self.draft, name="late", mode="live", prompts={}), 409)
        self.assertEqual(len(list((self.home / "plans").iterdir())), 1)
        path.write_text(json.dumps(dict(cfg, daily_cost_limit_usd=.04)))
        self.assertEqual((await self.client.post(f"/v1/jobs/{job}/resume")).status_code, 202)
        for _ in range(160):
            await asyncio.sleep(.05)
            with record(self.home, job) as run:
                if run.state() == "PASSED":
                    break
        self.assertEqual(daily(self.home, cfg)["tokens"], 390)
        with record(self.home, job) as run:
            self.assertEqual(run.state(), "PASSED")
            self.assertEqual(run.rows()["addition"]["tries"], 1)

    async def test_operations_batch_enforces_selection_and_scope(self):
        other = self.session("other")
        job = (await self.post(self.approve))["job"]
        outside = (await other.post("/v1/management", json=dict(self.approve, mission="other"))).json()["job"]
        await self.post(self.draft)
        child = (await self.post(dict(self.approve, mission="child")))["job"]
        path = "/v1/operations"
        self.assertEqual((await self.client.get(path, headers={"Authorization":""})).status_code, 401)
        self.assertTrue(all(j["pick"] is None for j in (await self.session().get(path)).json()["jobs"]))
        combined = (await self.session(["math", "other"]).get(path)).json()
        self.assertEqual([j["pick"] for j in combined["jobs"]], [job, outside, None])
        view = (await self.client.get(path)).json()
        self.assertEqual([j["pick"] for j in view["jobs"]], [job, None, child])
        self.assertEqual(sum(r["ready"] for r in view["roles"]), 3)
        self.assertEqual(sum(r["waiting"] for r in view["roles"]), 6)
        for text in ["PRIVATE", "unittest", str(self.home.parent), "Add two integers"]:
            self.assertNotIn(text, json.dumps(view))
        for picks in [[], None, [job, job], [child, outside], [job, "recover:"+child], [job, {}]]:
            await self.post(dict(action="batch", picks=picks), 409)
        self.assertEqual((await self.post(dict(action="batch", picks=[child, job]))), {"accepted":True})
        for _ in range(240):
            await asyncio.sleep(.05)
            with record(self.home, job) as run:
                if run.state() == "PASSED":
                    break
        view = (await self.client.get(path)).json()
        self.assertEqual([j["id"] for j in view["jobs"]], [outside])
        self.assertEqual(view["today"]["tokens"], 520)
        self.assertEqual(view["jobs"][0]["state"], "QUEUED")
        with record(self.home, child) as first, record(self.home, job) as second:
            self.assertLess(first.db.execute("SELECT max(end) FROM attempts").fetchone()[0],
                            second.db.execute("SELECT min(start) FROM attempts").fetchone()[0])
        await self.post(dict(action="batch", picks=[child, job]), 409)

    async def test_selected_recovery_requires_opt_in_and_explicit_pick(self):
        root = self.home.parent
        (root / "policy").write_text(json.dumps(dict(recover_abandoned=True)))
        self.cli("create", "retry", self.repo, root / "brief", "--from-opencode", self.raw,
                 "--policy", root / "policy")
        self.client = self.session(["math", "retry"])
        keys = []
        for name in ("math", "retry"):
            key = (await self.post(dict(self.approve, mission=name)))["job"]
            keys.append(key)
            with record(self.home, key) as run:
                run.leave_queue()
        view = (await self.client.get("/v1/operations")).json()
        self.assertEqual([j["pick"] for j in view["jobs"]], [None, "recover:"+keys[1]])
        await self.post(dict(action="batch", picks=["recover:"+keys[0]]), 409)
        await self.post(dict(action="batch", picks=[keys[1]]), 409)
        await self.post(dict(action="batch", picks=["recover:"+keys[1]]))
        for _ in range(200):
            await asyncio.sleep(.05)
            with record(self.home, keys[1]) as run:
                if run.state() == "PASSED":
                    break
        with record(self.home, keys[1]) as run:
            self.assertEqual(run.state(), "PASSED")
        with record(self.home, keys[0]) as run:
            self.assertEqual(run.state(), "PENDING")

    async def test_schedule_scope_versions_and_dispatch_holds(self):
        path = "/v1/operations"
        data = (await self.client.get(path)).json()
        self.assertEqual({d["name"] for d in data["decisions"]}, {"math", "other"})
        self.assertEqual(data["schedules"], [])
        job = (await self.post(self.approve))["job"]
        item = dict(self.approve, action="schedule", job=job, version=0, priority=90, due=4070908800)
        for edit in [dict(mission="other"), dict(job="bad"), dict(priority=True), dict(due=1.5),
                     dict(version=None), dict(revision=2), dict(runs=12)]:
            await self.post(dict(item, **edit), 403 if "mission" in edit else 409)
        await self.post(item)
        await self.post(item, 409)
        other = self.session("other")
        self.assertEqual((await other.post("/v1/management", json=item)).status_code, 403)
        current = (await self.client.get(path)).json()
        self.assertEqual(current["schedules"][0]["priority"], 90)
        self.assertIsNone(current["jobs"][0]["pick"])
        self.assertIn("Scheduled", (await self.client.get("/v1/jobs/"+job)).json()["hold"])
        self.assertEqual((await self.client.post("/v1/jobs/"+job+"/start")).status_code, 409)
        await self.post(dict(action="batch", picks=[job]), 409)
        toggle = dict(self.approve, job=job, action="pause_schedule", version=1)
        await self.post(toggle)
        await self.post(dict(item, due=1, version=2))
        self.assertEqual((await self.client.get(path)).json()["schedules"][0]["state"], "PAUSED")
        await self.post(dict(toggle, action="resume_schedule", version=3))
        self.assertEqual((await self.client.get(path)).json()["jobs"][0]["pick"], job)
        with record(self.home, job) as run:
            self.assertEqual(run.state(), "QUEUED")
            self.assertEqual(run.rows()["addition"]["tries"], 0)

    async def test_project_series_bound_to_launch_registration(self):
        from aidc import projects
        from aidc.demo import EXAMPLES
        cfg = config.load_config(self.home)
        plan = projects.register(self.home, cfg, "test", self.repo, EXAMPLES / "job.json")
        other = projects.register(self.home, cfg, "more", self.repo, EXAMPLES / "job.json")
        app = create_app(self.home, "test", 8888, live_project="test")
        body = dict(action="series", registration=plan["registration"], priority=12, due=1, minutes=60, runs=3)
        path = "/v1/management"
        await self.post(body, 403)
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8888", headers={"Authorization":"Bearer test"},
                                     transport=httpx.ASGITransport(app=app)) as client:
            self.assertEqual((await client.post(path, json=body)).status_code, 400)
            client.headers["Idempotency-Key"] = "project-schedule-command"
            bad = dict(body, registration=other["registration"])
            self.assertEqual((await client.post(path, json=bad)).status_code, 403)
            for edit in [dict(runs=False), dict(minutes=0), dict(checks=[]), dict(priority=101)]:
                self.assertEqual((await client.post(path, json=dict(body, **edit))).status_code, 409)
            key = (await client.post(path, json=body)).json()["id"]
            self.assertEqual((await client.post(path, json=body)).json()["id"], key)
            view = (await client.get("/v1/operations")).json()
            self.assertTrue(view["schedules"][0]["editable"])
            self.assertFalse((await self.client.get("/v1/operations")).json()["schedules"][0]["editable"])
            toggle = dict(action="pause_series", registration=plan["registration"], id=key, version=1)
            self.assertEqual((await client.post(path, json=toggle)).status_code, 200)
            self.assertEqual((await client.post(path, json=toggle)).status_code, 409)
            projects.remove(self.home, "test")
            projects.register(self.home, cfg, "test", self.repo, EXAMPLES / "job.json")
            resume = dict(toggle, action="resume_series", version=2)
            self.assertEqual((await client.post(path, json=resume)).status_code, 409)
            view = (await client.get("/v1/operations")).json()
            self.assertEqual(view["schedules"][0]["state"], "STALE")
            self.assertFalse(view["schedules"][0]["editable"])
            self.assertFalse((self.home / "jobs").exists())
