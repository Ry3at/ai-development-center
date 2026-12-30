#!/usr/bin/env python3
"""Offline OpenCode stand-in used by the API and connected dashboard tests."""
import json
from pathlib import Path
import sys

if "--help" in sys.argv:
    print("--model --standalone --format --agent")
    sys.exit(0)

agent, prompt = sys.argv[-2:]
root = Path(__file__).parent
model = sys.argv[sys.argv.index("--model") + 1]
assert model.startswith("test/")
assert "PRIVATE" not in prompt
if agent == "aidc-planner":
    assert not list(Path.cwd().iterdir()) and "unittest" not in prompt
    (root / "planner-input").write_text(prompt)
    reply = (root / "proposal.json").read_text()
    if (root / "milestone").exists():
        request = json.loads(prompt.splitlines()[-1])
        assert set(request) == {"files", "request"}
        if request["request"] == "Document the sum":
            reply = json.dumps(dict(title="Usage", summary="Document the interface", tasks=[
                dict(file="README.md", role="documents", after=[], prompt="Explain addition")]))
elif agent == "aidc-review":
    assert "diff --git" in prompt and not list(Path.cwd().iterdir())
    reply = json.dumps(dict(verdict="approve", reason="Verified integer addition"))
    if (root/"reject-review").exists():
        reply = json.dumps(dict(verdict="reject", reason="Missing required behavior"))
elif (root / "roadmap").exists() and agent == "aidc-documents":
    assert "return a+b" in Path("add.py").read_text()
    Path("README.md").write_text("Call add(2, 3) to get 5.\n")
    reply = "Done"
elif agent == "aidc-qa" and "Write independent pytest regression tests" in prompt:
    assert "test_add.py" in prompt and "return a+b" in Path("add.py").read_text()
    Path("test_add.py").write_text("import add\ndef test_sum(): assert add.add(2, 5) == 7\n")
    reply = "Done"
elif agent == "aidc-software" and "temperature.py" in prompt:
    target = Path("temperature.py")
    target.write_text(target.read_text().replace("return f", "return (f - 32) * 5 / 9"))
    reply = "Done"
elif agent == "aidc-ai" and "classifier.py" in prompt:
    target = Path("classifier.py")
    target.write_text(target.read_text().replace("return sorted(groups)[0]", """if not all(groups.values()):
        raise ValueError("empty group")
    return min(groups, key=lambda g: (abs(sum(groups[g]) / len(groups[g]) - x), g))"""))
    reply = "Done"
elif (root / "dynamic-team").exists():
    import time
    filename = json.loads(prompt.split("Only edit these files: ")[1].splitlines()[0])[0]
    target = Path(filename)
    if agent in ("aidc-data", "aidc-software"):
        (root / agent).touch()
        peer = "aidc-data" if agent == "aidc-software" else "aidc-software"
        for _ in range(100):
            if (root / peer).exists():
                break
            time.sleep(.05)
        assert (root / peer).exists(), "Expected concurrent dispatch"
        if agent == "aidc-software":
            target.write_text("def add(a,b): return a+b\n")
        # A data worker returns without an edit, exercising the approved fallback.
    elif agent == "aidc-debug":
        assert filename == "dataset.csv" and "NO_CHANGE" in prompt
        target.write_text("x,y\n1,2\n")
    elif agent == "aidc-ai":
        assert Path("dataset.csv").read_text() == "x,y\n1,2\n"
        assert Path("add.py").read_text() == "pass\n"
        target.write_text("def train(): return 1\n")
    else:
        raise AssertionError(agent)
    reply = "Done"
elif (root / "pair").exists():
    filename = json.loads(prompt.split("Only edit these files: ")[1].splitlines()[0])[0]
    target = Path(filename)
    if agent == "aidc-qa":
        name = target.stem[5:]
        expected = 5 if name == "add" else 6
        target.write_text(f"import {name}\ndef test_value(): assert {name}.value(2,3) == {expected}\n")
    else:
        operator = "-"
        if agent == "aidc-debug":
            assert "BEHAVIOR_FAILED" in prompt
            assert Path("test_add.py").exists() and Path("test_product.py").exists()
            assert Path("add.py").exists() and Path("product.py").exists()
            operator = "+" if filename == "add.py" else "*"
        target.write_text(f"def value(a,b): return a{operator}b\n")
    reply = "Done"
elif (root / "cli-team").exists():
    if agent == "aidc-debug":
        assert "BEHAVIOR_FAILED" in prompt
        assert Path("test_add.py").is_file() and not Path("saved.db").exists()
        if "Angular compilation error TS2322" in prompt:
            source = Path("src/main.ts")
            source.write_text(source.read_text().replace("n:number='3'", "n:number=3"))
        elif "Expected FastAPI behavior" in prompt:
            source = Path("api.py")
            source.write_text(source.read_text().replace("sum(numbers)+1", "sum(numbers)"))
        else:
            assert "CLI example failed" in prompt
            source = Path("add.py")
            source.write_text(source.read_text().replace("max(n)", "sum(n)"))
    elif agent == "aidc-software" and "Extend the existing command with subtraction" in prompt:
        assert not Path("saved.db").exists()
        source = Path("add.py")
        source.write_text(source.read_text().replace("    if '--save'", "    if '--subtract' in sys.argv:\n"
                          "        total = int(sys.argv[1])-int(sys.argv[2])\n    if '--save'"))
    elif agent == "aidc-software" and "src/main.ts" in prompt:
        Path("src").mkdir(exist_ok=True)
        Path("src/main.ts").write_text("""import {Component, signal} from '@angular/core';
import {bootstrapApplication} from '@angular/platform-browser';
@Component({selector:'app-root',template:'<button (click)="n=n+1">Total {{n}}</button> <button (click)="load()">Calculate</button><p>{{answer()}}</p>'})
class Panel {
  n:number='3';
  answer=signal('');
  async load(){
    const r=await fetch('/sum',{method:'POST',headers:{'Content-Type':'application/json'},body:'[12,14]'});
    this.answer.set('Server total '+(await r.json()).total);
  }
}
bootstrapApplication(Panel);
""")
    elif agent == "aidc-software" and "api.py" in prompt:
        Path("api.py").write_text("""from fastapi import FastAPI
import sqlite3
app=FastAPI()
@app.get('/ping')
def ping():
    return {'ready':True}
@app.post('/sum')
def total(numbers:list[int]):
    conn=sqlite3.connect('saved.db')
    conn.execute('CREATE TABLE IF NOT EXISTS calculations(value INTEGER)')
    conn.execute('INSERT INTO calculations VALUES (?)', (sum(numbers),))
    conn.commit()
    conn.close()
    return {'total':sum(numbers)+1}
""")
    elif agent == "aidc-software":
        import time
        for _ in range(150):
            if (root/"monitor-ready").exists():
                break
            time.sleep(.1)
        Path("add.py").write_text("""import sys, sqlite3
def add(a,b): return a+b
if __name__ == '__main__':
    total = add(int(sys.argv[1]), int(sys.argv[2]))
    if '--save' in sys.argv:
        conn = sqlite3.connect('saved.db')
        conn.execute('CREATE TABLE IF NOT EXISTS sums(n INTEGER)')
        conn.execute('INSERT INTO sums VALUES (?)', (total,))
        conn.commit()
        total = conn.execute('SELECT max(n) FROM sums').fetchone()[0]
        conn.close()
    print(total)
""")
    else:
        assert agent == "aidc-qa" and Path("add.py").exists()
        Path("test_add.py").write_text("import unittest, add\nclass Test(unittest.TestCase):\n"
                                       " def test_add(self): self.assertEqual(add.add(-2,7), 5)\n")
    reply = "Done"
elif (root / "software-team").exists():
    assert "Add integers" in prompt
    files = {
        "aidc-architect": ("docs/design.md", "The add function takes two integers."),
        "aidc-software": ("src/feature.py", "def add(a,b): return a+b"),
        "aidc-qa": ("tests/test_feature.py", "import unittest\nfrom src.feature import add\n"
                    "class Sum(unittest.TestCase):\n def test_sum(self): self.assertEqual(add(-1,4), 3)"),
        "aidc-documents": ("docs/usage.md", "Call add(-1, 4) to get 3."),
    }
    if agent != "aidc-architect":
        assert "two integers" in Path("docs/design.md").read_text()
    if agent in ("aidc-qa", "aidc-documents"):
        assert "return a+b" in Path("src/feature.py").read_text()
        assert not Path("tests/test_feature.py").exists() and not Path("docs/usage.md").exists()
    filename, content = files[agent]
    assert filename in prompt
    path = Path(filename)
    path.parent.mkdir(exist_ok=True)
    path.write_text(content + "\n")
    reply = "Done"
else:
    assert agent in ("aidc-software", "aidc-debug")
    if (root / "hold").exists():
        import time
        (root / "running").touch()
        time.sleep(12)
    target = Path("src/add.py") if Path("src/add.py").is_file() else Path("add.py")
    if (root / "retry").exists() and agent == "aidc-software":
        target.write_text("def add(a,b): return a-b\n")
    else:
        target.write_text("def add(a,b): return a+b\n")
    reply = "Done"
print(json.dumps(dict(type="text", part=dict(text=reply))))
if not (root/"unmetered").exists():
    print(json.dumps(dict(type="step_finish", part=dict(tokens=dict(input=100, output=30), cost=0.01))))
