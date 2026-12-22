"""Start one supervisor in a fresh session. No daemon or privileged service required."""
import os
import subprocess
import sys


READY = b"Background supervisor ready\n"


def start(argv, *, command=None, unit=None, env=None):
    # systemd-run --pipe holds a write end for the unit lifetime. Acknowledge
    # admission explicitly instead of waiting for that pipe to reach EOF.
    if command is None:
        command = [sys.executable, "-m", "aidc.background", *argv]
    proc = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, start_new_session=True)
    output = []
    with proc.stdout:
        for line in proc.stdout:
            output.append(line.decode(errors="replace"))
            if line == READY:
                if unit:
                    print("User service", unit)
                print("".join(output), end="")
                return 0
    print("".join(output), file=sys.stderr, end="")
    return proc.wait() or 2


def redirect(run):
    path = run.path / "supervisor.log"
    with path.open("ab", buffering=0) as log:
        print("Job", run.path.name)
        print("Log", path, flush=True)
        sys.stderr.flush()
        with os.fdopen(os.dup(1), "wb", buffering=0) as reply:
            for fd in (1, 2):
                os.dup2(log.fileno(), fd)
            reply.write(READY)


if __name__ == "__main__":
    from .__main__ import entry
    entry(worker=True)
