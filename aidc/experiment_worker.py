"""Single-use local evaluator. Read CSV text from stdin, never load user modules or credentials."""
import json
import os
from pathlib import Path
import resource
import sys
import time


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from aidc import evaluation, gpu
    from aidc.config import Problem
    from aidc.spec import require

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    resource.setrlimit(resource.RLIMIT_CPU, (20, 21))
    started = time.monotonic()
    request = json.load(sys.stdin)
    # GPU drivers reserve large virtual address ranges even for small buffers.
    if request["device"] == "cpu":
        resource.setrlimit(resource.RLIMIT_AS, (512*1024**2, 512*1024**2))
    try:
        profile, train, test = evaluation.prepare(**request["data"])
        report = dict(profile=profile)
        if request["split"] is not None:
            require(profile["split"] == request["split"], "The split changed. Validate the dataset again")
            scorer = gpu.Scorer() if request["device"] == "gpu" else None
            report["model"], report["scores"] = evaluation.evaluate(train, test, scorer, request["variance_floor"])
        stats = resource.getrusage(resource.RUSAGE_SELF)
        report["usage"] = dict(seconds=round(time.monotonic()-started, 5), cpu_seconds=round(
            stats.ru_utime+stats.ru_stime, 5), peak_mib=round(stats.ru_maxrss/1024, 2))
        print(json.dumps(report, allow_nan=False))
    except Problem as exc:
        print(json.dumps({"error": str(exc)}))


if __name__ == "__main__":
    main()
