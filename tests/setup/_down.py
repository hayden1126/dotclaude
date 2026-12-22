"""A guard that can't run, each way it can fail, for the fail-closed tests of delete-guard,
overwrite-guard (tests/setup) and lane-guard (tests/lanes, which loads this file by path).

run() copies the shim into a fresh dir per failure, breaks it there, and fires every event at
every copy side by side, since the timeout case takes the shim's whole 4 s."""
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = ("bash", "readlink", "timeout", "gtimeout", "python3", "grep", "sed", "date", "mkdir")
# failure -> (the module's text or None for no module, the tools left off PATH)
FAILURES = {
    "missing module": (None, ()),
    "crash": ("raise RuntimeError('broken')\n", ()),
    "killed": ("import os; os.kill(os.getpid(), 9)\n", ()),
    "bad output": ("import sys; sys.stdin.read(); print('not json')\n", ()),
    "timeout": ("import time; time.sleep(60)\n", ()),
    "missing python3": ("", ("python3",)),
    "missing timeout": ("", ("timeout", "gtimeout")),
    "missing readlink": ("", ("readlink",)),
    "missing python3 and grep": ("", ("python3", "grep")),
}
# What a missing grep can't rule out is denied, so only some pass cases hold there.
NO_GREP = "missing python3 and grep"


def tools_dir(path, without=()):
    os.makedirs(path)
    for name in TOOLS:
        found = sys.executable if name == "python3" else shutil.which(name)
        if found and name not in without:
            os.symlink(found, os.path.join(path, name))
    return path


def run(tmp, shim, events, env, failures=None):
    """{(failure, event name): (exit code, the hook's output dict or None, seconds)}, for
    events {name: event}."""
    import time
    module = shim.replace("-", "_").replace(".sh", ".py")
    jobs = {}
    for k, failure in enumerate(failures or FAILURES):
        text, without = FAILURES[failure]
        d = os.path.join(tmp, f"down-{k}")
        os.makedirs(d)
        shutil.copy(os.path.join(REPO, "hooks", shim), d)
        if text is not None:
            with open(os.path.join(d, module), "w") as f:
                f.write(text)
        path = tools_dir(os.path.join(d, "tools"), without)
        for name, event in events.items():
            jobs[failure, name] = (os.path.join(d, shim), event, dict(env, PATH=path))

    def fire(job):
        script, event, e = job
        start = time.monotonic()
        p = subprocess.run([shutil.which("bash"), script], input=json.dumps(event),
                           capture_output=True, text=True, env=e, timeout=30)
        out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None
        return p.returncode, out, time.monotonic() - start

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        return dict(zip(jobs, pool.map(fire, jobs.values())))


def check(case, results, denied, unseen=()):
    """Assert each result against denied {event name: whether a broken guard must deny it}. The
    unseen events are ones the shim can't recognise without grep."""
    for (failure, name), (rc, out, _) in results.items():
        if failure == NO_GREP and (not denied[name] or name in unseen):
            continue
        with case.subTest(failure=failure, event=name):
            case.assertEqual(rc, 0)
            if denied[name]:
                case.assertIsNotNone(out, "expected a deny")
                case.assertEqual(out["permissionDecision"], "deny")
                case.assertIn("could not judge", out["permissionDecisionReason"])
            else:
                case.assertIsNone(out)
