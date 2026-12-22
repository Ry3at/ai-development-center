"""Offline demo subprocess. It deliberately reproduces two failure modes."""
from pathlib import Path
import json
import sys
import time


def emit(kind, text):
    print(json.dumps({"type": kind, "part": {"text": text}}), flush=True)


if __name__ == "__main__":
    task, n = sys.argv[1:]
    emit("step_start", "")
    time.sleep(.25)
    if task == "addition" and n == "1":
        emit("text", '<tool_call>{"name":"edit","arguments":{}}</tool_call>')
        sys.exit(0)
    if task == "multiplication" and n == "1":
        Path("multiply.py").write_text("def multiply(a, b):\n    return a + b\n")
    else:
        changes = {
            "addition": ("add.py", "def add(a, b):\n    return a + b\n"),
            "multiplication": ("multiply.py", "def multiply(a, b):\n    return a * b\n"),
            "total": ("total.py", "from add import add\nfrom multiply import multiply\n\n"
                     "def total(a, b, c):\n    return add(multiply(a, b), c)\n")}
        name, code = changes[task]
        Path(name).write_text(code)
    emit("tool_use", "edit")
    emit("text", "Done")
    emit("step_finish", "")
