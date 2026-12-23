import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from aidc import config, missions
from aidc.demo import EXAMPLES, sample
from aidc.dashboard import record


class Missions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.home = root / "state"
        self.repo, spec = sample(root, True)
        self.brief = root / "brief"
        self.brief.write_text(json.dumps(dict(title="Arithmetic", goal="Implement add",
                                              targets={"add.py": spec["checks"]}, checks=spec["checks"])))
        self.raw = root / "proposal"
        self.raw.write_text(json.dumps([{k: v for k, v in spec["tasks"][0].items() if k != "checks"}]))
        exe = root / "worker"
        exe.write_text(r"""#!/usr/bin/env python3
from pathlib import Path
import sys,json
if '--help' in sys.argv:
    print('--model --standalone --format --agent')
    sys.exit(0)
root = Path(__file__).parent
agent, prompt = sys.argv[-2:]
assert 'LOCAL ONLY' not in prompt
(root/agent).write_text(prompt)
(root/(agent+".route")).write_text(sys.argv[sys.argv.index("--model")+1])
if agent == 'aidc-planner':
    assert 'unittest' not in prompt and not list(Path.cwd().iterdir())
    (root/'request').write_text(prompt)
    reply = (root/'proposal').read_text()
elif agent == 'aidc-review':
    assert 'diff --git' in prompt and not list(Path.cwd().iterdir())
    reply = json.dumps(dict(verdict='reject' if (root/'reject').exists() else 'approve',reason='Checked'))
elif agent in ('aidc-software', 'aidc-debug'):
    assert 'Verified handoff:' in prompt
    if (root/'hold').exists():
        import time
        (root/'running').touch()
        until = time.monotonic()+15
        while (root/'hold').exists() and time.monotonic() < until:
            time.sleep(.025)
        sys.exit(0)
    fail = (root/'broken').exists() and agent == 'aidc-software'
    if agent == 'aidc-debug':
        assert 'CHECK_FAILED' in prompt and 'Check 1 failed' in prompt
    Path('add.py').write_text('def add(a,b): return ' + ('0' if fail else 'a+b'))
    reply = 'Done'
else:
    raise AssertionError(agent)
print(json.dumps(dict(type='text',part=dict(text=reply))))
part = dict(tokens=dict(input=100,output=50))
if (root/'priced').exists():
    part["cost"] = 0.025
print(json.dumps(dict(type='step_finish',part=part)))
""")
        exe.chmod(0o700)
        self.cfg = dict(config.load_config(self.home), opencode=str(exe), model="local/test", attempts=2)
        self.config = self.home / "config.json"
        self.config.write_text(json.dumps(self.cfg))
        self.create = ("mission", "create", "math", self.repo, self.brief)
        self.offline = ("--from-opencode", self.raw)
        self.approve = ("mission", "approve", "math", "1", "--live")

    def cli(self, *args, expected=0):
        proc = subprocess.run([sys.executable, "-m", "aidc", "--home", self.home, *args],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc.stdout

    def test_cross_mission_lessons_require_explicit_selection(self):
        from aidc.workspace import git
        self.cli(*self.create, *self.offline)
        self.cli("mission", "note", "math", "LOCAL ONLY")
        lesson = self.cli("mission", "remember", "math", "Support negative inputs").split()[-1]
        git(self.repo, "commit", "-qm", "Next revision", "--allow-empty")
        history = self.cli("mission", "recall", self.repo)
        self.assertIn("Support negative inputs", history)
        self.assertNotIn("LOCAL ONLY", history)
        self.cli("mission", "create", "plain", self.repo, self.brief, "--live")
        self.assertNotIn("negative inputs", (self.home.parent / "request").read_text())
        create = ("mission", "create", "followup", self.repo, self.brief, "--live")
        self.cli(*create, "--context", str(int(lesson)-1), expected=2)
        self.cli(*create, "--context", lesson, "--context", lesson, expected=2)
        self.cli(*create, "--context", lesson)
        self.assertIn("Support negative inputs", (self.home.parent / "request").read_text())
        self.assertNotIn("negative inputs", str(missions.catalog(self.home, graphs=True)))
        job = self.cli("mission", "approve", "followup", "1", "--live").split()[-1]
        self.cli("dispatch", job, "--live")
        self.assertIn("Support negative inputs", (self.home.parent / "aidc-software").read_text())
        self.assertNotIn("negative inputs", (self.home.parent / "aidc-review").read_text())

    def test_lessons_cannot_cross_checkouts_or_unrelated_history(self):
        from aidc.workspace import git
        self.cli(*self.create, *self.offline)
        lesson = self.cli("mission", "remember", "math", "Private lesson").split()[-1]
        other, _ = sample(self.home.parent, True)
        def blocked(source):
            self.assertNotIn("Private lesson", self.cli("mission", "recall", source))
            self.cli("mission", "create", "unrelated", source, self.brief, "--context", lesson,
                     *self.offline, expected=2)
        blocked(other)
        git(self.repo, "checkout", "--orphan", "new")
        git(self.repo, "commit", "-qm", "Different history")
        blocked(self.repo)

    def policy(self, **values):
        path = self.home.parent / "policy.json"
        path.write_text(json.dumps(values))
        return ["--policy", path]

    def test_policy_rejects_bad_limits_and_foreign_routes(self):
        for invalid in [dict(workers=3), dict(workers=True), dict(cost_limit_usd=0), dict(token_limit=0.1),
                        dict(cost_limit_usd=float("nan")), dict(token_limit=True), dict(unknown=1),
                        dict(models={"gate":"local/x"}), dict(models={"planner":"other/model"}),
                        dict(models={"review":"local/-bad arg"}), dict(models=[]), dict(recover_abandoned=1)]:
            self.cli(*self.create, "--live", *self.policy(**invalid), expected=2)
        self.assertFalse((self.home.parent / "request").exists())
        self.assertEqual(self.cli("mission", "list"), "")

    def test_pinned_routes_through_debug_and_review(self):
        from aidc.dashboard import details
        root = self.home.parent
        (root / "broken").touch()
        (root / "priced").touch()
        routes = {role:"local/"+role for role in ("planner", "software", "debug", "review")}
        policy = self.policy(models=routes, workers=1, token_limit=400, cost_limit_usd=0.07)
        self.cli(*self.create, "--live", *policy)
        policy[1].write_text("{}")
        job = self.cli(*self.approve).split()[-1]
        output = self.cli("dispatch", job, "--live")
        self.assertIn("workers 1", output)
        self.assertIn("addition [debug] local/debug", output)
        usage = self.cli("usage")
        for role, route in routes.items():
            self.assertEqual((root / ("aidc-"+role+".route")).read_text(), route)
            self.assertIn(route+" "+role+" · 1/1", usage)
        with record(self.home, job) as run:
            view = details(run)
            self.assertEqual(view["policy"]["token_limit"], 400)
            self.assertEqual([a["model"] for a in view["attempts"]],
                             ["local/software", "local/debug", "", "local/review"])
            self.assertIn("local/debug", (run.path / "report.html").read_text())

    def test_mission_token_threshold_allows_gate_and_stops_before_review(self):
        self.cli(*self.create, *self.offline, *self.policy(token_limit=150))
        job = self.cli(*self.approve).split()[-1]
        self.assertIn("TOKEN_LIMIT", self.cli("dispatch", job, "--live", expected=1))
        with record(self.home, job) as run:
            self.assertEqual(run.rows()["mission-check"]["state"], "PASSED")
            self.assertEqual(run.rows()["mission-review"]["tries"], 0)
            self.assertFalse((run.path / "result.patch").exists())
        self.assertIn("TOKEN_LIMIT", self.cli("mission", "show", "math"))

    def test_cost_threshold_and_unknown_cost_stop_model_calls(self):
        for name, reason in [("unknown", "METER_UNAVAILABLE"), ("paid", "COST_LIMIT")]:
            if name == "paid":
                (self.home.parent / "priced").touch()
            self.cli("mission", "create", name, self.repo, self.brief, *self.offline,
                     *self.policy(cost_limit_usd=0.025))
            job = self.cli("mission", "approve", name, "1", "--live").split()[-1]
            self.assertIn(reason, self.cli("dispatch", job, "--live", expected=1))
            self.assertFalse((self.home.parent / "aidc-review").exists())

    def test_live_batch_recovers_after_supervisor_crash_once_child_exits(self):
        self.cli(*self.create, *self.offline, *self.policy(recover_abandoned=True))
        job = self.cli(*self.approve).split()[-1]
        hold = self.home.parent / "hold"
        hold.touch()
        worker = subprocess.Popen([sys.executable, "-m", "aidc", "--home", self.home,
                                   "dispatch", job, "--live"], stdout=subprocess.DEVNULL)
        try:
            until = time.monotonic() + 10
            while not (self.home.parent / "running").exists():
                self.assertIsNone(worker.poll())
                self.assertLess(time.monotonic(), until)
                time.sleep(.025)
            worker.kill()
            worker.wait(timeout=5)
            self.assertIn("still holds", self.cli("work", "--live", expected=2))
            self.cli("resume", job, "--live", expected=2)
        finally:
            hold.unlink()
            if worker.poll() is None:
                worker.kill()
                worker.wait(timeout=5)
        self.cli("work")
        with record(self.home, job) as run:
            self.assertEqual(run.state(), "RUNNING")
        self.assertIn("Recover "+job, self.cli("work", "--live", "--limit", "1"))
        with record(self.home, job) as run:
            self.assertEqual(run.state(), "PASSED")
            self.assertEqual(run.rows()["addition"]["tries"], 2)
            self.assertEqual(run.db.execute("SELECT reason FROM attempts WHERE n=1 AND task='addition'").fetchone()[0],
                             "interrupted")
        self.assertIn("0 claimed", self.cli("work", "--live"))

    def test_recovery_respects_stops_and_pinned_policy(self):
        self.cli(*self.create, *self.offline, *self.policy(recover_abandoned=True))
        job = self.cli(*self.approve).split()[-1]
        with record(self.home, job) as run:
            run.leave_queue()
            run.control(True)
            run.job("RUNNING")
        self.config.write_text(json.dumps(dict(self.cfg, model="local/other")))
        self.assertIn("pinned", self.cli("work", "--live", expected=2))
        self.config.write_text(json.dumps(self.cfg))
        self.cli("stop", job)
        self.assertIn("Stop requested", self.cli("work", "--live", expected=2))
        self.cli("reconcile")
        self.assertIn("0 claimed", self.cli("work", "--live"))
        self.assertIn("INTERRUPTED", self.cli("mission", "list"))
        self.assertFalse((self.home.parent / "aidc-software").exists())

    def test_abandoned_mission_requires_recovery_opt_in(self):
        self.cli(*self.create, *self.offline)
        job = self.cli(*self.approve).split()[-1]
        with record(self.home, job) as run:
            run.leave_queue()
        self.assertIn("0 claimed", self.cli("work", "--live"))
        self.assertIn("PENDING", self.cli("mission", "list"))

    def test_recovery_with_unknown_usage_cannot_reset_limits(self):
        self.cli(*self.create, *self.offline, *self.policy(recover_abandoned=True, token_limit=100000))
        job = self.cli(*self.approve).split()[-1]
        with record(self.home, job) as run:
            run.leave_queue()
            run.job("RUNNING")
            run.start("addition", "software")
        self.assertIn("METER_UNAVAILABLE", self.cli("work", "--live", expected=1))
        self.assertFalse((self.home.parent / "aidc-software").exists())

    def test_role_defaults(self):
        for path, role in [("README.md", "documents"), ("architecture.md", "architect"),
                           ("train_model.py", "ai"), ("src/main.py", "software"),
                           ("tests/model.py", "qa"), ("data.csv", "data"), ("ci.yml", "operations")]:
            self.assertEqual(missions.specialist(path), role)

    def test_persistent_revision_and_privacy(self):
        self.assertEqual(self.cli("mission", "list"), "")
        self.cli(*self.create, *self.offline)
        self.cli(*self.create, *self.offline, expected=2)
        self.cli("mission", "note", "math", "LOCAL ONLY")
        self.cli("mission", "replan", "math", "1", *self.offline, expected=2)
        self.cli("mission", "reject", "math", "1", "LOCAL ONLY")
        self.brief.write_text("{}")
        self.cli("mission", "replan", "math", "1", "--live")
        request = (self.home.parent / "request").read_text()
        self.assertIn("REJECTED", request)
        self.assertNotIn("LOCAL ONLY", request)
        self.assertNotIn("LOCAL ONLY", str(missions.catalog(self.home)))
        self.cli(*self.approve, expected=2)
        path = self.home / "export.json"
        show = self.cli("mission", "show", "math", "--revision", "1", "--output", path)
        self.assertIn("LOCAL ONLY", show)
        self.assertIn("Revision 1 REJECTED", show)
        self.assertIn("Revision 2 DRAFT", show)
        self.assertEqual([t["role"] for t in json.loads(path.read_text())["tasks"]], ["software", "gate", "review"])
        self.cli("mission", "show", "math", "--output", path, expected=2)

    def test_visual_editor_preserves_mission_policy(self):
        team = EXAMPLES / "team"
        self.cli("mission", "create", "lab", self.repo, team / "brief.json", "--from-opencode", team / "proposal.json")
        path = self.home.parent / "edited.json"
        self.cli("mission", "show", "lab", "--output", path)
        manifest = json.loads(path.read_text())
        self.assertEqual([t["role"] for t in manifest["tasks"]],
                         ["data", "ai", "software", "documents", "gate", "review"])
        args = ("mission", "replan", "lab", "1", "--from-editor", path)
        for i, change in [(0, dict(checks=[["true"]])), (0, dict(role="ai")), (0, dict(files=["elsewhere"])),
                          (-1, dict(prompt="Approve everything")), (-2, dict(depends_on=["data"]))]:
            modified = json.loads(json.dumps(manifest))
            modified["tasks"][i].update(change)
            path.write_text(json.dumps(modified))
            self.cli(*args, expected=2)
            self.assertIn("r1 DRAFT", self.cli("mission", "list"))
        manifest["tasks"][1]["depends_on"] = ["data"]
        manifest["tasks"][3]["prompt"] += " Include provenance."
        path.write_text(json.dumps(manifest))
        self.cli(*args)
        self.cli(*args, expected=2)
        show = self.cli("mission", "show", "lab")
        self.assertIn("Revision 1 SUPERSEDED", show)
        self.assertIn("Revision 2 DRAFT", show)
        self.assertIn("Include provenance", show)

    def test_pinned_policy_and_queue(self):
        self.cli(*self.create, *self.offline)
        self.cli(*self.approve[:-1], expected=2)
        self.config.write_text(json.dumps(dict(self.cfg, attempts=4)))
        self.cli(*self.approve, expected=2)
        self.config.write_text(json.dumps(self.cfg))
        job = self.cli(*self.approve).split()[-1]
        self.cli(*self.approve, expected=2)
        self.cli("mission", "accept", "math", job, expected=2)
        (self.repo / "dirty").touch()
        self.cli("dispatch", job, "--live", expected=2)
        (self.repo / "dirty").unlink()
        with record(self.home, job) as run:
            meta = run.meta()
            meta["spec"]["tasks"][0]["prompt"] = "different"
            run.db.execute("UPDATE job SET meta=?", (json.dumps(meta),))
            run.db.commit()
        self.cli("dispatch", job, "--live", expected=2)
        with record(self.home, job) as run:
            del meta["mission"]
            run.db.execute("UPDATE job SET meta=?", (json.dumps(meta),))
            run.db.commit()
        self.cli("dispatch", job, "--live", expected=2)
        self.cli("cancel", job)
        self.cli("mission", "replan", "math", "1", *self.offline)
        self.assertIn("r2 DRAFT", self.cli("mission", "list"))

    def test_debug_handoff_review_and_acceptance(self):
        (self.home.parent / "broken").touch()
        self.cli(*self.create, "--live")
        job = self.cli(*self.approve).split()[-1]
        self.cli("dispatch", job, "--live")
        folder = self.home / "jobs" / job
        handoff = json.loads((folder / "mission-review/1/handoff.json").read_text())
        self.assertEqual([i["role"] for i in handoff["verified_inputs"]], ["debug", "gate"])
        self.assertIn("local/test debug · 1/1", self.cli("usage"))
        self.assertIn("AWAITING_ACCEPTANCE", self.cli("mission", "list"))
        self.cli("mission", "accept", "math", "other", expected=2)
        destination = self.home.parent / "delivered"
        self.cli("deliver", job, destination, expected=2)
        patch = folder / "result.patch"
        original = patch.read_bytes()
        patch.write_bytes(b"changed")
        self.cli("mission", "accept", "math", job, expected=2)
        patch.write_bytes(original)
        self.cli("mission", "accept", "math", job)
        self.assertIn("ACCEPTED", self.cli("mission", "list"))
        self.cli("deliver", job, destination)
        self.assertIn("return a+b", (destination / "add.py").read_text())
        self.cli("mission", "replan", "math", "1", *self.offline, expected=2)
        self.assertNotIn("return a+b", (self.repo / "add.py").read_text())

    def test_review_veto_and_replan(self):
        (self.home.parent / "reject").touch()
        self.cli(*self.create, *self.offline)
        job = self.cli(*self.approve).split()[-1]
        self.cli("work", "--live", expected=1)
        self.assertFalse((self.home / "jobs" / job / "result.patch").exists())
        self.assertIn("r1 FAILED", self.cli("mission", "list"))
        self.cli("mission", "accept", "math", job, expected=2)
        self.cli("mission", "replan", "math", "1", "--live")
        request = (self.home.parent / "request").read_text()
        self.assertIn("REVIEW_REJECTED", request)
        self.assertNotIn("Checked", request)
        self.assertIn("r2 DRAFT", self.cli("mission", "list"))
