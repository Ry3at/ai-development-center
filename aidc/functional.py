"""Workspace Python tests. Only fixed isolated commands and structured results cross the boundary."""
import json
import re

from .spec import require

SUITE = re.compile(r"test_[a-zA-Z0-9_]+\.py")
RUNNER = r"""import importlib.util, pathlib, sys, unittest
source, kind, output = sys.argv[1:]
file = pathlib.Path(output)
if file.is_symlink() or not file.is_file() or file.stat().st_size > 8388608:
    sys.exit('Expected a regular Python file up to 8 MiB')
text = file.read_text(encoding='utf-8')
if not text.strip():
    sys.exit('Expected nonempty Python')
compile(text, output, 'exec')
sys.path.insert(0, '/work')
spec = importlib.util.spec_from_file_location('_aidc_tests', source)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
tests = unittest.defaultTestLoader.loadTestsFromModule(module)
result = unittest.TestResult()
tests.run(result)
bad = len(result.failures) + len(result.errors) + len(result.unexpectedSuccesses)
skips = len(result.skipped) + len(result.expectedFailures)
print('\nAIDC_TEST_RESULT', result.testsRun, bad, skips, flush=True)
sys.exit(0 if result.testsRun and not bad and not skips and result.wasSuccessful() else 1)
"""
PREFIX = ["/usr/bin/python3", "-I", "-S", "-B", "-c", RUNNER]


def command(suite, target, imports):
    require(isinstance(suite, str) and SUITE.fullmatch(suite.rsplit("/", 1)[-1]) and suite in imports,
            "Select a trusted test_*.py input from the project")
    require(target.endswith(".py"), "Python tests require a .py output")
    return [*PREFIX, suite, "unittest", target]


def is_suite(argv):
    return argv[:len(PREFIX)] == PREFIX


def summarize(outcome):
    """Treat a clean exit with no completion record as failure. Never relay arbitrary test output."""
    match = re.search(r"(?:^|\n)AIDC_TEST_RESULT (\d{1,9}) (\d{1,9}) (\d{1,9})\s*\Z", outcome.tail)
    if not match:
        outcome.reason = outcome.reason or "INCOMPLETE_TESTS"
        outcome.tail = "Python tests did not complete"
        return dict(total=0, problems=0, skipped=0, passed=False)
    total, bad, skipped = map(int, match.groups())
    if not total or bad or skipped:
        outcome.reason = outcome.reason or "INCOMPLETE_TESTS"
    outcome.tail = f"Python tests run {total}, failures or errors {bad}, skipped or expected failures {skipped}"
    return dict(total=total, problems=bad, skipped=skipped, passed=not outcome.reason)


def evidence(folder, checks):
    """Only serve bounded counts and supervisor verdicts from local check records."""
    results = []
    for index, argv in enumerate(checks, 1):
        if not is_suite(argv):
            continue
        path = folder / f"check-{index}.json"
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 8192:
            continue
        try:
            data = json.loads(path.read_bytes())
        except (ValueError, OSError):
            continue
        counts = data.get("tests") if isinstance(data, dict) else None
        if not isinstance(counts, dict):
            continue
        keys = ("total", "problems", "skipped")
        if all(type(counts.get(k)) is int and 0 <= counts[k] < 10**9 for k in keys):
            results.append(dict({k: counts[k] for k in keys}, passed=counts.get("passed") is True))
    return results
