"""Opt-in Bubblewrap execution for OpenCode and verification on Ubuntu."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .config import Problem
from .process import environment


def check_command(executable, worktree, argv, *, readonly=False):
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
        "--ro-bind" if readonly else "--bind", str(worktree), "/work", "--chdir", "/work", "--", *argv,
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


def worker_command(worktree, argv, *, profiles=None, offline=False):
    """Expose one disposable worktree and a private OpenCode home to the CLI."""
    wrapper = shutil.which("bwrap")
    if not wrapper:
        raise Problem("Isolated workers require Bubblewrap. No host fallback.")
    exe = Path(argv[0]).resolve(strict=True)
    command = [
        wrapper, "--unshare-all", "--unshare-net" if offline else "--share-net", "--die-with-parent",
        "--cap-drop", "ALL", "--clearenv", "--ro-bind", "/usr", "/usr",
        "--symlink", "usr/bin", "/bin", "--symlink", "usr/sbin", "/sbin",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--dir", "/home/worker",
        "--setenv", "HOME", "/home/worker", "--setenv", "PATH", "/usr/bin:/bin",
        "--setenv", "LC_ALL", "C.UTF-8", "--setenv", "NO_COLOR", "1",
        "--setenv", "OPENCODE_DISABLE_AUTOUPDATE", "true",
        "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
    ]
    target = str(exe)
    if not exe.is_relative_to("/usr"):
        target = "/opt/aidc/opencode"
        command.extend(["--ro-bind", str(exe), target])
    if profiles is not None:
        command.extend(["--ro-bind", str(profiles), "/project/.opencode/agents"])
    if not offline:
        for path in ("/etc/ssl/certs", "/etc/resolv.conf", "/etc/hosts", "/etc/nsswitch.conf"):
            command.extend(["--ro-bind-try", path, path])
        # Only OpenCode opens its standard auth store. Never embed credentials in argv or copy a profile.
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        auth = data / "opencode/auth.json"
        if auth.is_symlink() or (auth.exists() and not auth.is_file()):
            raise Problem("Worker isolation requires a regular OpenCode auth file")
        if auth.is_file():
            command.extend(["--ro-bind", str(auth), "/home/worker/.local/share/opencode/auth.json"])
    return [*command, "--bind", str(worktree), "/project/work", "--chdir", "/project/work",
            "--", target, *argv[1:]]


def probe_worker(home):
    """Check namespace and write boundaries without mounting a real profile or contacting a model."""
    with tempfile.TemporaryDirectory(dir=home, prefix="worker-probe-") as tmp:
        root = Path(tmp)
        work = root / "work"
        work.mkdir()
        (root / "outside").touch()
        test = ("import os, pathlib, sys; assert os.getcwd() == '/project/work'; "
                "assert os.environ['HOME'] == '/home/worker'; "
                "assert not pathlib.Path(sys.argv[1]).exists(); "
                "pathlib.Path('probe').write_text('ok')")
        cmd = worker_command(work, ["/usr/bin/python3", "-I", "-S", "-c", test, str(root / "outside")],
                             offline=True)
        try:
            result = subprocess.run(cmd, cwd=work, env=environment(), stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Problem("Worker isolation probe could not start. No host fallback.") from exc
        if result.returncode or not (work / "probe").is_file() or (work / "probe").read_bytes() != b"ok":
            raise Problem("Worker isolation unavailable. Check Bubblewrap and namespace support. No host fallback.")
