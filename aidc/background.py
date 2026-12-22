"""Start one supervisor in a fresh session. No daemon or privileged service required."""
import os
import subprocess
import sys


def start(argv):
    # The worker does all preflight and takes the ordinary state lock itself.
    # Its stdout pipe closes once both streams move to the job log.
    proc = subprocess.Popen([sys.executable, "-m", "aidc.background", *argv],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, start_new_session=True)
    with proc.stdout:
        output = proc.stdout.read().decode(errors="replace")
    if output.endswith("Background supervisor ready\n"):
        print(output, end="")
        return 0
    print(output, file=sys.stderr, end="")
    return proc.wait() or 2


def redirect(run):
    path = run.path / "supervisor.log"
    with path.open("ab", buffering=0) as log:
        print("Job", run.path.name)
        print("Log", path)
        print("Background supervisor ready", flush=True)
        sys.stderr.flush()
        for fd in (1, 2):
            os.dup2(log.fileno(), fd)


if __name__ == "__main__":
    from .__main__ import entry
    entry(worker=True)
