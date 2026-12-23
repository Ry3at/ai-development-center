import asyncio
import contextlib
import io
import copy
import json
from pathlib import Path
import tempfile
import unittest

from aidc import files, compose, config, missions, planner, projects, workspace
from aidc.demo import EXAMPLES
from aidc.engine import Supervisor
from aidc.spec import validate
from aidc.store import Run

TEAM = EXAMPLES / "team"


class Team(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "state"
        self.cfg = config.load_config(self.home)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        (self.repo / "verify.py").write_bytes((TEAM / "inputs/verify.py").read_bytes())
        workspace.git(self.repo, "init", "-q")
        workspace.git(self.repo, "add", ".")
        workspace.git(self.repo, "commit", "-qm", "Start")
        self.spec = compose.compose(TEAM / "workflow.json")

    def test_graph_joins_and_role_validation(self):
        nodes = projects.graph(self.spec)
        self.assertEqual([n["level"] for n in nodes], [0,0,1,2,3,4,5])
        self.assertEqual(nodes[3]["role"], "gate")
        self.assertEqual(nodes[4]["depends"], ["gate-ml"])
        for index, fields in [(0, dict(role="arbitrary")), (0, dict(role=[])), (0, dict(role="gate")),
                              (-1, dict(files=["audit.py"])), (-1, dict(depends_on=[]))]:
            bad = copy.deepcopy(self.spec)
            bad["tasks"][index].update(fields)
            self.assertRaises(config.Problem, validate, bad)

    def test_cross_stream_cycles_and_ownership(self):
        for other, deps in [("publication", ["docs"]), ("experiment", [])]:
            data = json.loads((TEAM / "workflow.json").read_text())
            data["streams"][0]["depends_on"] = deps
            data["streams"][1]["manifest"] = other + ".json"
            for stream in data["streams"]:
                path = stream["manifest"]
                (self.root / path).write_bytes((TEAM / path).read_bytes())
            source = self.root / "workflow.json"
            source.write_text(json.dumps(data))
            self.assertRaises(config.Problem, compose.compose, source)

    def test_unknown_stream_cannot_match_generated_task_name(self):
        data = json.loads((TEAM / "workflow.json").read_text())
        data["streams"][0]["id"] = "gate"
        data["streams"][1]["depends_on"] = ["model"]
        for stream in data["streams"]:
            path = stream["manifest"]
            (self.root / path).write_bytes((TEAM / path).read_bytes())
        source = self.root / "workflow.json"
        source.write_text(json.dumps(data))
        with self.assertRaisesRegex(config.Problem, "Unknown stream"):
            compose.compose(source)

    def test_reject_ambiguous_model_output(self):
        capture = planner.Proposal()
        capture.assistant_text('{"verdict":"reject","verdict":"approve","reason":"conflicting"}')
        with self.assertRaisesRegex(config.Problem, "Duplicate"):
            capture.decode()

    def test_local_roles_cannot_be_chosen_by_planner(self):
        brief = json.loads((TEAM / "brief.json").read_text())
        self.assertIn("roles", planner.prompt(brief))
        items = [dict(id="item"+str(i), prompt="do it", files=[name], depends_on=[])
                 for i,name in enumerate(brief["targets"])]
        self.assertEqual([t["role"] for t in planner.assemble(brief,items)["tasks"]], list(brief["roles"].values()))
        self.assertRaises(config.Problem, planner.assemble, brief, [dict(items[0], role="build"),*items[1:]])
        items[0]["files"] += items[1]["files"]
        self.assertRaises(config.Problem, planner.assemble, brief, [items[0],*items[2:]])
        brief["roles"]["train.csv"] = "review"
        self.assertRaises(config.Problem, planner.prompt, brief)

    def fixture(self, verdict="approve"):
        exe = self.root / "fake"
        exe.write_text("""#!/usr/bin/env python3
import sys, json
from pathlib import Path
if '--help' in sys.argv:
    print('--model --standalone --format --agent')
    sys.exit(0)
role = sys.argv[-2]
profile = Path.cwd().parent / '.opencode' / 'agents' / (role+'.md')
assert profile.is_file()
if role == 'aidc-ai':
    assert not Path('train.csv').exists()
    Path('classifier.py').write_text('''def predict(rows,x):
    means = {}
    for label in set(label for _,label in rows):
        values = [v for v,l in rows if l==label]
        means[label] = sum(values)/len(values)
    return min(means,key=lambda k:(abs(means[k]-x),k))
''')
elif role == 'aidc-data':
    Path('train.csv').write_text('value,label\\n0,low\\n2,low\\n8,high\\n10,high\\n')
elif role == 'aidc-software':
    assert Path('classifier.py').exists() and Path('train.csv').exists()
    Path('metrics.json').write_text('{"correct":4,"count":4}')
elif role == 'aidc-documents':
    assert Path('metrics.json').exists()
    Path('model-card.md').write_text('# Model\\nSynthetic nearest centroid 4/4. Limitation: toy data only.')
elif role == 'aidc-review':
    assert not list(Path.cwd().iterdir())
    assert 'model-card.md' in sys.argv[-1] and 'classifier.py' in sys.argv[-1]
    result = dict(verdict=%r, reason='Inspected data and implementation')
    print(json.dumps(dict(type='text',part=dict(text=json.dumps(result)))))
else:
    raise AssertionError(role)
print(json.dumps(dict(type='step_finish')))
""" % verdict)
        exe.chmod(0o700)
        return exe

    def execute(self, verdict="approve"):
        exe = self.fixture(verdict)
        meta = dict(mode="run", source=str(self.repo), base=workspace.revision(self.repo),
                    spec=self.spec, model="test/local", attempts=2)
        run = Run.create(self.home, meta, quiet=True)
        self.addCleanup(run.close)
        asyncio.run(Supervisor(run, self.cfg, str(exe)).execute())
        return run

    def test_experiment_mission(self):
        from aidc.__main__ import main
        self.cfg.update(opencode=str(self.fixture()), model="test/local")
        (self.home / "config.json").write_text(json.dumps(self.cfg))
        def cli(*args):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--home", str(self.home), *map(str, args)]), 0)

        cli("mission", "create", "lab", self.repo, TEAM / "brief.json", "--from-opencode", TEAM / "proposal.json")
        cli("mission", "approve", "lab", "1", "--live")
        job = missions.catalog(self.home)[0]["job"]
        cli("dispatch", job, "--live")
        self.assertEqual(missions.catalog(self.home)[0]["state"], "AWAITING_ACCEPTANCE")
        folder = self.home / "jobs" / job
        handoff = json.loads((folder / "card/1/handoff.json").read_text())
        self.assertEqual([i["role"] for i in handoff["verified_inputs"]], ["data", "ai", "software"])
        cli("mission", "accept", "lab", job)
        cli("deliver", job, self.root / "output")
        self.assertIn("4/4", (self.root / "output/model-card.md").read_text())

    def test_multi_stream_handoff(self):
        run = self.execute()
        self.assertEqual(run.state(), "PASSED")
        self.assertEqual(len(list(run.path.glob("*/*/agent.json"))), 5)
        self.assertIsNone(run.patch("gate-ml"))
        self.assertIsNone(run.patch("final-review"))
        self.assertFalse((self.repo / ".opencode").exists())
        workspace.git(self.repo, "apply", "--check", str(run.path/"result.patch"))
        self.assertEqual(len(list(run.path.glob("*/*/candidate.patch"))), 4)

    def test_delivery_matches_verified_patches(self):
        run = self.execute()
        root = self.root / "output"
        with contextlib.redirect_stdout(io.StringIO()):
            files.deliver(run, root)
        self.assertEqual({p.name for p in root.iterdir()}, {"model-card.md","train.csv","metrics.json","classifier.py"})
        self.assertEqual(json.loads((root / "metrics.json").read_text())["correct"], 4)
        self.assertRaises(config.Problem, files.deliver, run, root)
        moved = self.root / "moved"
        self.repo.rename(moved)
        self.assertRaises(config.Problem, files.deliver, run, self.root / "retry")
        with contextlib.redirect_stdout(io.StringIO()):
            files.deliver(run, self.root / "retry", moved)
        self.assertEqual((root / "metrics.json").read_bytes(), (self.root / "retry/metrics.json").read_bytes())
        moved.rename(self.repo)
        (run.path / "result.patch").write_text("tampered")
        self.assertRaises(config.Problem, files.deliver, run, self.root / "changed")
        self.assertFalse((self.root / "changed").exists())

    def test_gate_failure_blocks_next_stream(self):
        self.spec["tasks"][3]["checks"] = [["false"]]
        run = self.execute()
        self.assertEqual(run.state(), "FAILED")
        self.assertEqual(run.rows()["docs-card"]["state"], "BLOCKED")
        self.assertRaises(config.Problem, files.deliver, run, self.root / "bad")
        self.assertFalse((run.path / "result.patch").exists())

    def test_review_rejects_without_shopping_for_approval(self):
        run = self.execute("reject")
        self.assertEqual(run.state(), "FAILED")
        self.assertEqual(run.rows()["final-review"]["tries"], 1)
        self.assertFalse((run.path / "result.patch").exists())
        self.assertIn("reject", (run.path / "final-review/1/review.json").read_text())
