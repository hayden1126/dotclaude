"""Host facts the setup tests share, for the places a real Mac differs from Linux.

A test env's PATH of /usr/bin:/bin finds bash 3.2 and Apple's python3 (3.9, no tomllib) on a
Mac, where Linux finds bash 5 and a python3 of 3.11 or newer. The scripts under test refuse an
older bash, and lanelib (which the hooks load) needs tomllib, so a test that pins PATH there
links the host's own interpreter in front of it instead of loosening what it checks.
"""
import os
import shutil
import subprocess
import sys
import unittest

DARWIN = sys.platform == "darwin"


def host_bash():
    """The host's bash 5 or newer, the first on the real PATH: the scripts refuse an older one,
    and a real Mac's /bin/bash is 3.2 (Homebrew's sits in /opt/homebrew/bin)."""
    for d in os.environ.get("PATH", "").split(os.pathsep):
        path = os.path.join(d, "bash")
        if d and os.access(path, os.X_OK):
            p = subprocess.run([path, "-c", 'echo "${BASH_VERSINFO[0]}"'], capture_output=True,
                               text=True, timeout=10)
            if p.stdout.strip().isdigit() and int(p.stdout) >= 5:
                return path
    return None


def host_timeout():
    """The host's timeout, else Homebrew's gtimeout (macOS), on the real PATH: /usr/bin:/bin has
    none on a Mac, and the scripts' bounded calls run only through one."""
    return shutil.which("timeout") or shutil.which("gtimeout")


def host_flock():
    """The host's flock on the real PATH: util-linux has it on Linux; a Mac has none in
    /usr/bin:/bin, and setup-tmux.sh requires Homebrew's there."""
    return shutil.which("flock")


def _can_bind_localhost():
    """Whether a TCP socket binds 127.0.0.1 here: Claude Code's macOS sandbox refuses it (its
    local binding is off), so a case that serves on localhost skips there and runs outside."""
    import socket
    try:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
    except PermissionError:
        return False
    return True


LOCAL_BIND = _can_bind_localhost()
NO_BIND = "this sandbox refuses binding 127.0.0.1 (local binding off); runs outside it"


def _process_pool_runs():
    """Whether a ProcessPoolExecutor starts here: it first asks for a semaphore limit, which
    Claude Code's macOS sandbox refuses."""
    try:
        os.sysconf("SC_SEM_NSEMS_MAX")
    except PermissionError:
        return False
    except (AttributeError, ValueError):   # no such limit: the pool goes on without it
        pass
    return True


PROCESS_POOL = _process_pool_runs()
NEEDS_POOL = unittest.skipUnless(PROCESS_POOL, "this sandbox refuses the semaphore limit "
                                 "a process pool asks for; runs outside it")


def _system_python_too_old():
    """Whether the python3 that PATH=/usr/bin:/bin finds lacks tomllib (3.11+): Apple's 3.9."""
    py = shutil.which("python3", path="/usr/bin:/bin")
    if py is None:
        return True
    p = subprocess.run([py, "-I", "-c", "import tomllib"], capture_output=True, timeout=30)
    return p.returncode != 0


SYSTEM_PYTHON_OLD = _system_python_too_old()


def python_dir(parent):
    """A dir under parent holding only `python3`, a link to the interpreter running the tests,
    for a test PATH to put first when SYSTEM_PYTHON_OLD."""
    d = os.path.join(parent, "pybin")
    os.makedirs(d, exist_ok=True)
    link = os.path.join(d, "python3")
    if not os.path.lexists(link):
        os.symlink(sys.executable, link)
    return d


def bash_on(path):
    """The bash a test env's PATH finds, else /bin/bash: macOS keeps bash in /bin only, so a
    PATH of /usr/bin alone finds none there."""
    return shutil.which("bash", path=path) or "/bin/bash"
