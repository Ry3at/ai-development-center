import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from aidc import config, planner
from aidc.demo import EXAMPLES, sample
from aidc.store import Run
from aidc.workspace import git


class Planner(unittest.TestCase):
    def setUp(self):
        self.brief = json.loads((EXAMPLES / "brief.json").read_text())
        self.spec = json.loads((EXAMPLES / "job.json").read_text())
        self.tasks = [{k:v for k,v in task.items() if k != "checks"} for task in self.spec["tasks"]]

    def test_only_goal_and_targets_sent(self):
        text = planner.prompt(self.brief)
        self.assertIn(self.brief["goal"], text)
        self.assertNotIn("unittest", text)
        self.assertNotIn(self.brief["title"], text)
        self.assertEqual(planner.assemble(self.brief, self.tasks[::-1])["tasks"][-1]["id"], "total")
        self.assertEqual(planner.assemble(self.brief, self.tasks), self.spec)
        self.brief["targets"]["../other"] = [["true"]]
        self.assertRaises(config.Problem, planner.prompt, self.brief)

    def test_reject_invalid_or_injected_tasks(self):
        first, second, last = self.tasks
        for items in (None, {}, [], self.tasks[:2], [first, first, last], [first, second, None],
                      [dict(first, checks=[["sh"]]), second, last],
                      [dict(first, files=["test_mathops.py"]), second, last],
                      [dict(first, depends_on=["total"]), second, last]):
            with self.assertRaises(config.Problem):
                planner.assemble(self.brief, items)

    def test_only_bounded_assistant_json(self):
        cap = planner.Proposal()
        for kind, text in (("reasoning","ignore"), ("text","```json\n[]\n```")):
            cap.line(json.dumps(dict(type=kind, part=dict(text=text))), False)
        self.assertEqual(cap.decode(), [])
        cap.line('{"type":"tool_use"}', False)
        self.assertRaises(config.Problem, cap.decode)
        cap = planner.Proposal()
        cap.assistant_text("[]" + " " * 100000)
        self.assertRaises(config.Problem, cap.decode)

    def test_propose_review_register_dispatch(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        home = root / "state"
        repo, _ = sample(root)
        exe = root / "worker"
        exe.write_text("""#!/usr/bin/env python3
from pathlib import Path
import sys,json
if '--help' in sys.argv:
    print('--model --standalone --format --agent')
    sys.exit(0)
if sys.argv[-2] == 'plan':
    assert not list(Path.cwd().iterdir())
    assert 'unittest' not in sys.argv[-1]
    print(json.dumps(dict(type='text',part=dict(text=%r))))
else:
    assert sys.argv[-2] == 'build'
    task = sys.argv[-1].split('Task:')[-1]
    if 'Implement add' in task:
        Path('add.py').write_text('def add(a,b): return a+b')
    elif 'Implement multiply' in task:
        Path('multiply.py').write_text('def multiply(a,b): return a*b')
    else:
        Path('total.py').write_text('from add import add\\nfrom multiply import multiply\\ndef total(a,b,c): return add(multiply(a,b),c)')
print(json.dumps(dict(type='step_finish',part=dict(tokens=dict(input=100,output=50)))))
""" % json.dumps(self.tasks))
        exe.chmod(0o700)
        cfg = dict(config.load_config(home), opencode=str(exe), model="local/test")
        (home/"config.json").write_text(json.dumps(cfg))
        output = root / "draft.json"

        def cli(*args, expected=0):
            proc = subprocess.run([sys.executable, "-m", "aidc", "--home", home, *args],
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
            return proc.stdout

        args = ["plan", EXAMPLES/"brief.json", "--output", output]
        cli(*args, expected=2)
        self.assertFalse(output.exists())
        cli(*args, "--live")
        self.assertEqual(json.loads(output.read_text()), self.spec)
        cli(*args, "--live", expected=2)
        self.assertFalse((home/"jobs").exists())
        meter, = (home/"plans").glob("*/usage.json")
        self.assertEqual(json.loads(meter.read_text())["usage"]["input"], 100)
        cli("project", "add", "reviewed", repo, output)
        key = cli("project", "queue", "reviewed", "--live").split()[1]
        cli("dispatch", key, "--live")
        run = Run(home / "jobs" / key)
        self.addCleanup(run.close)
        self.assertEqual(run.state(), "PASSED")
        self.assertEqual(run.total_usage().input, 300)
        git(repo, "apply", "--check", str(run.path/"result.patch"))
        report = cli("usage")
        self.assertIn("planner · 1/1", report)
        self.assertIn("worker · 3/3", report)
        self.assertIn("300 input", report)
        self.assertNotIn("Implement", report)
