"""Opt-in Bubblewrap execution for task and integration checks on Ubuntu."""
from pathlib import Path
import shutil
import subprocess
import tempfile

from .config import Problem
from .process import environment


def check_command(executable, worktree, argv):
    # Ubuntu's merged /usr layout supplies the system toolchain. Do not mount
    # the user's home, credentials, host /tmp, runtime sockets or AIDC state.
    return [
        executable, "--unshare-all", "--unshare-net", "--die-with-parent",
        "--cap-drop", "ALL", "--clearenv", "--ro-bind", "/usr", "/usr",
        "--symlink", "usr/bin", "/bin", "--symlink", "usr/sbin", "/sbin",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--dir", "/home/check",
        "--setenv", "HOME", "/home/check", "--setenv", "PATH", "/usr/bin:/bin",
        "--setenv", "LC_ALL", "C.UTF-8", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
        "--bind", str(worktree), "/work", "--chdir", "/work", "--", *argv,
    ]


def probe(home):
    executable = shutil.which("bwrap")
    if not executable:
        raise Problem("Isolated checks require Bubblewrap. No check was run on the host.")
    with tempfile.TemporaryDirectory(dir=home, prefix="isolation-probe-") as tmp:
        path = Path(tmp).resolve()
        test = ("import os, pathlib; assert os.getcwd() == '/work'; "
                "assert os.environ['HOME'] == '/home/check'; "
                "pathlib.Path('probe').write_text('ok')")
        command = check_command(executable, path, ["/usr/bin/python3", "-I", "-S", "-c", test])
        try:
            result = subprocess.run(command, cwd=path, env=environment(), stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Problem("Bubblewrap probe could not start. No host fallback.") from exc
        if result.returncode or not (path / "probe").is_file() or (path / "probe").read_bytes() != b"ok":
            raise Problem("Isolated checks unavailable. Bubblewrap could not start the Ubuntu test "
                          "environment. Check namespace support. No host fallback.")
    return executable
