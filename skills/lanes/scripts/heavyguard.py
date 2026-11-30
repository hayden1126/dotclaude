#!/usr/bin/python3 -I
"""lane-heavy-guard: refuse a heavy run that doesn't hold the lock its repo names for it.

guard/node, guard/npm, guard/npx, guard/tsc and guard/systemd-run link here. In a lane session of
a repo that opts in (`lane init --heavy LOCK:PATTERNS`), the lane-identity hook puts guard/ first
on PATH and names the lanes config in LANE_GUARD, through CLAUDE_ENV_FILE, so every Bash call of
the session and its subagents runs these first (docs/lanes.md, "Heavy-run guard and lock
tickets"). Each one names the run from its real arguments, and when a config pattern matches it,
execs the real program
only while a `lane lock` above it holds the pattern's lock (LANE_LOCKS_HELD, its entry's process
an ancestor of this one, as `lane`'s own re-entrant check reads it), or the run is a short one:
it names an existing file and runs under `timeout N` with N at most the config's `short-run`.
Otherwise it exits REFUSED and prints the locked form.

An accident stop, not a boundary: an absolute path to the real program, a hand-set
LANE_LOCKS_HELD, or a PATH reset skip it, as does a shell string inside a systemd-run service
unit (that unit starts from the manager's PATH, so only the command right after systemd-run's
options is checked).

The first line of this docstring is the marker that tells a guard copy from a real program on
PATH (real_program): two guards would exec each other forever.
"""
# macOS: /usr/bin/python3 is Apple's 3.9, too old for this script, so re-run it under Homebrew's
# python. The same block heads every script with this shebang (tests/setup/test_python_preamble.py).
import sys
if sys.platform == "darwin" and sys.version_info < (3, 12):
    import os
    if "dotclaude-reexec" not in sys._xoptions:
        for _py in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3"):
            if os.access(_py, os.X_OK):
                os.execv(_py, [_py, "-I", "-X", "dotclaude-reexec", *sys.argv])
    sys.exit(f"{sys.argv[0]}: needs python3 3.12 or newer (brew install python)")

import os
import re
import shlex
import signal
import sys

MARK = b"lane-heavy-guard"
REFUSED = 126
CONFIG_ENV = "LANE_GUARD"
LOCKS_HELD = "LANE_LOCKS_HELD"  # the lane CLI's LOCKS_HELD
HEAVY_PREFIX = "heavy-"
SHORT_RUN = "short-run"
DOC = 'docs/lanes.md, "Heavy-run guard and lock tickets"'
# A pattern's first word: a program or script name, never a path or an option.
NAME_RE = re.compile(r"[A-Za-z0-9_@][A-Za-z0-9._@+-]*")
CONFIG_KEY_RE = re.compile(r"-([0-9a-f]{12})\.toml$")
DURATION_RE = re.compile(r"([0-9]+(?:\.[0-9]*)?|\.[0-9]+)([smhd]?)")
UNIT = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}

# Options that take a value as the next word, per program (a `--opt=value` spelling is one
# word anyway). systemd 255's `systemd-run --help`, plus 256's --capsule, --json, --background.
SYSTEMD_RUN_VALUE = {"-H", "--host", "-M", "--machine", "-C", "--capsule", "-u", "--unit", "-p",
                     "--property", "--description", "--slice", "--expand-environment",
                     "--service-type", "--uid", "--gid", "--nice", "--working-directory", "-E",
                     "--setenv", "--path-property", "--socket-property", "--on-active",
                     "--on-boot", "--on-startup", "--on-unit-active", "--on-unit-inactive",
                     "--on-calendar", "--timer-property", "--json", "--background"}
NODE_VALUE = {"-r", "--require", "--import", "--loader", "--experimental-loader", "-C",
              "--conditions", "--input-type", "--test-reporter", "--test-reporter-destination",
              "--test-name-pattern", "--test-skip-pattern", "--env-file", "--inspect-port",
              "--title"}
NODE_CODE = {"-e", "--eval", "-p", "--print"}  # node runs code from argv: no script to name
ENV_VALUE = {"-u", "--unset", "-C", "--chdir"}
TIMEOUT_VALUE = {"-s", "--signal", "-k", "--kill-after"}
TIMEOUTS = {"timeout", "gtimeout"}  # coreutils' timeout, and Homebrew's g-prefixed name on macOS
NICE_VALUE = {"-n", "--adjustment"}


class ConfigError(Exception):
    pass


def parse_patterns(spec: str) -> list[list[str]]:
    """`npm test|tsc` -> [["npm", "test"], ["tsc"]]. Each pattern is words split on whitespace;
    the first names the program (or the script node runs), with no path. ValueError says why."""
    out = []
    for raw in str(spec).split("|"):
        words = raw.split()
        if not words:
            raise ValueError(f"an empty pattern in {spec!r}")
        if not NAME_RE.fullmatch(words[0]):
            raise ValueError(f"pattern {raw.strip()!r}: its first word must be a program name "
                             "(letters, digits, . _ @ + -), not a path or an option")
        if any(not w.isprintable() for w in words):
            raise ValueError(f"pattern {raw.strip()!r} holds a control character")
        out.append(words)
    return out


def read_config(path: str) -> tuple[str, list[tuple[str, list[str]]], int, list[str]] | None:
    """(repo key, [(lock, pattern)], short-run seconds, the repo's dirs) from the lanes config at
    path; None when there is no file (the repo opted out since the session started).
    ConfigError otherwise. The dirs are the main checkout (from the `# repo: <common dir>` line
    `lane init` writes) and the lanes root: a `lane lock` run outside them can't find the repo."""
    import tomllib
    try:
        with open(path, "rb") as f:
            raw = f.read()
        cfg = tomllib.loads(raw.decode())
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:  # TOMLDecodeError and UnicodeDecodeError are ValueErrors
        raise ConfigError(f"can't read the lanes config {path}: {e}")
    dirs = [cfg["root"]] if isinstance(cfg.get("root"), str) else []
    for line in raw.decode().splitlines()[:5]:
        if line.startswith("# repo: "):
            common = line[len("# repo: "):].strip()
            dirs.append(os.path.dirname(common) if os.path.basename(common) == ".git" else common)
    m = CONFIG_KEY_RE.search(os.path.basename(path))
    if not m:
        raise ConfigError(f"{path} is not named as a lanes config (<repo>-<key>.toml)")
    rules = []
    for key, value in cfg.items():
        if key.startswith(HEAVY_PREFIX):
            try:
                rules += [(key[len(HEAVY_PREFIX):], p) for p in parse_patterns(value)]
            except ValueError as e:
                raise ConfigError(f"{path}: {key}: {e}")
    short = cfg.get(SHORT_RUN, 0)
    if type(short) is not int or short < 0:
        raise ConfigError(f"{path}: {SHORT_RUN} must be a whole number of seconds")
    return m.group(1), rules, short, [d for d in dirs if os.path.isabs(d)]


def inside_any(path: str, dirs: list[str]) -> bool:
    real = os.path.realpath(path)
    return any(real == (r := os.path.realpath(d)) or real.startswith(r.rstrip("/") + "/")
               for d in dirs)


def matches(pattern: list[str], run: list[str]) -> bool:
    """The run's name is the pattern's first word, and the pattern's other words appear among
    the run's arguments in order (options between them are skipped)."""
    if not run or run[0] != pattern[0]:
        return False
    rest = iter(run[1:])
    return all(any(w == a for a in rest) for w in pattern[1:])


def node_script(args: list[str]) -> list[str] | None:
    """node's args -> [script, *its args], or None when node runs no script file. The script is
    the first word past node's options that names an existing file: node takes a value as the
    next word for options NODE_VALUE doesn't list (`--disable-warning X`, `--test-concurrency
    1`), and such a value is rarely a file."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            rest = args[i + 1:]
            return rest if rest and os.path.isfile(rest[0]) else None
        if a in NODE_CODE or a.split("=", 1)[0] in NODE_CODE:
            return None
        if a.startswith("-") and a != "-":
            i += 2 if a in NODE_VALUE else 1
            continue
        if os.path.isfile(a):
            return args[i:]
        i += 1
    return None


def runs_of(argv: list[str]) -> list[list[str]]:
    """The names a run goes by: [basename, *args], and for node running a script, the
    script's basename with its args (a `node_modules/.bin/tsc` shebang lands as node)."""
    if not argv:
        return []
    name = os.path.basename(argv[0])
    runs = [[name, *argv[1:]]]
    if name == "node" and (script := node_script(argv[1:])):
        runs.append([os.path.basename(script[0]), *script[1:]])
    return runs


def duration(word: str) -> float | None:
    m = DURATION_RE.fullmatch(word)
    return float(m.group(1)) * UNIT[m.group(2)] if m else None


def parse_timeout(argv: list[str]) -> tuple[float, list[str]] | None:
    """`timeout [opts] DURATION cmd...` -> (seconds, cmd); None when argv isn't one. GNU
    coreutils from Homebrew on macOS installs it as `gtimeout`, which reads the same."""
    if not argv or os.path.basename(argv[0]) not in TIMEOUTS:
        return None
    i = 1
    while i < len(argv) and argv[i].startswith("-") and argv[i] != "-":
        if argv[i] == "--":
            i += 1
            break
        if argv[i] in ("--help", "--version"):
            return None
        i += 2 if argv[i] in TIMEOUT_VALUE else 1
    if i >= len(argv) or (secs := duration(argv[i])) is None:
        return None
    return secs, argv[i + 1:]


def timeout_seconds(argv: list[str]) -> float | None:
    t = parse_timeout(argv)
    return t[0] if t else None


def skip_options(argv: list[str], value_opts: set[str], start: int = 1,
                 assignments: bool = False) -> list[str]:
    """argv after its options (and, with assignments, env's NAME=VALUE words), from start."""
    i = start
    while i < len(argv):
        a = argv[i]
        if a == "--":
            return argv[i + 1:]
        if assignments and "=" in a and not a.startswith("-"):
            i += 1
            continue
        if not a.startswith("-") or a == "-":
            break
        if a.startswith("--"):
            i += 2 if a in value_opts else 1
            continue
        # a short bundle (-qp X, -qpX): the first letter that takes a value takes the rest of
        # the word, or the next word when nothing is left
        i += 1
        for j, ch in enumerate(a[1:], 1):
            if f"-{ch}" in value_opts:
                if j == len(a) - 1:
                    i += 1
                break
    return argv[i:]


def systemd_command(argv: list[str]) -> list[str]:
    """The command after systemd-run's options ([] when none)."""
    return skip_options(argv, SYSTEMD_RUN_VALUE)


def unwrap(cmd: list[str]) -> tuple[list[str], list[float]]:
    """cmd with env, setsid, nice and timeout prefixes taken off, and each timeout's seconds."""
    timeouts = []
    while cmd:
        name = os.path.basename(cmd[0])
        if name == "env":
            cmd = skip_options(cmd, ENV_VALUE, assignments=True)
        elif name == "setsid":
            cmd = skip_options(cmd, set())
        elif name == "nice":
            cmd = skip_options(cmd, NICE_VALUE)
        elif (t := parse_timeout(cmd)) is not None:
            timeouts.append(t[0])
            cmd = t[1]
        else:
            break
    return cmd, timeouts


def _lanelib():
    if sys.path[:1] != [here := os.path.dirname(os.path.realpath(__file__))]:
        sys.path.insert(0, here)
    import lanelib
    return lanelib


def ancestors() -> list[tuple[int, int]]:
    """(pid, start) of this process's ancestors (lanelib.ancestry). [] when macOS can't tell
    (lanelib.CantTell): no lock is then proved held, so a matched run is refused unless its own
    argv shows a short timeout."""
    lanelib = _lanelib()
    try:
        return lanelib.ancestry(os.getpid())
    except lanelib.CantTell:
        return []


def held(key: str, lock: str, lineage: list[tuple[int, int]]) -> bool:
    """Whether a `lane lock` above this process holds lock of the repo with key."""
    want, holders = f"{key}/{lock}@", set()
    for entry in os.environ.get(LOCKS_HELD, "").split(","):
        pid, _, start = entry.removeprefix(want).partition(":")
        if entry.startswith(want) and pid.isdigit() and start.isdigit():
            holders.add((int(pid), int(start)))
    return any(a in holders for a in lineage)


def cmdline(pid: int) -> list[str]:
    """pid's argv through lanelib.proc_cmdline (procmac on macOS), or [] when it can't be read
    or macOS can't tell (lanelib.CantTell): no timeout is then found above."""
    lanelib = _lanelib()
    try:
        return lanelib.proc_cmdline(pid) or []
    except lanelib.CantTell:
        return []


def short_run(limit: int, run: list[str], timeouts: list[float],
              lineage: list[tuple[int, int]]) -> bool:
    """A named-file run under a timeout of at most limit seconds (0 never: it means no limit)."""
    if limit <= 0 or not any(not a.startswith("-") and os.path.isfile(a) for a in run[1:]):
        return False
    secs = timeouts + [s for pid, _ in lineage if (s := timeout_seconds(cmdline(pid)))]
    return any(0 < s <= limit for s in secs)


def is_guard(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return MARK in f.read(4096)
    except OSError:
        return False


def real_program(name: str) -> str | None:
    """The first `name` on PATH that is no guard copy. Relative and empty entries (the cwd) are
    skipped: the cwd is the lane, which a session writes."""
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if not os.path.isabs(d):
            continue
        cand = os.path.join(d, name)
        if os.path.isfile(cand) and os.access(cand, os.X_OK) and not is_guard(cand):
            return cand
    return None


def refusal(lock: str, pattern: list[str], argv: list[str], limit: int,
            dirs: list[str]) -> str:
    cmd = shlex.join(argv)
    lines = [f"lane guard: `{cmd}` is a heavy run in this repo (pattern `{' '.join(pattern)}`), "
             f"and it needs lock {lock}."]
    cwd = os.getcwd()
    if dirs and not inside_any(cwd, dirs):
        # `lane lock` finds its repo from the cwd, so it runs from the lane and goes back here
        inner = shlex.join(["sh", "-c", f"cd {shlex.quote(cwd)} && {cmd}"])
        lines.append(f"Run it from the lane as: lane lock {lock} -- {inner}")
    else:
        lines.append(f"Run it as: lane lock {lock} -- {cmd}")
    if limit > 0:
        lines.append(f"or, for a test of named files, under `timeout {limit}` or less.")
    lines.append(f"This is an accident stop, not a boundary ({DOC}).")
    return "\n".join(lines)


def verdict(argv: list[str]) -> str | None:
    """None when argv may run, else the refusal text."""
    path = os.environ.get(CONFIG_ENV)
    if not path:
        return None
    try:
        conf = read_config(path)
    except ConfigError as e:
        return f"lane guard: {e}; refusing every guarded run until `lane init` rewrites it ({DOC})."
    if conf is None:
        return None
    key, rules, limit, dirs = conf
    timeouts = []
    candidates = runs_of(argv)
    if os.path.basename(argv[0]) == "systemd-run":
        inner, timeouts = unwrap(systemd_command(argv))
        candidates += runs_of(inner)
    hits = [(lock, p, run) for lock, p in rules for run in candidates if matches(p, run)]
    if not hits:
        return None
    lineage = ancestors()
    for lock, p, run in hits:
        if not held(key, lock, lineage) and not short_run(limit, run, timeouts, lineage):
            return refusal(lock, p, argv, limit, dirs)
    return None


def main() -> int:
    name = os.path.basename(sys.argv[0])
    argv = [name, *sys.argv[1:]]
    if (why := verdict(argv)) is not None:
        print(why, file=sys.stderr, flush=True)
        return REFUSED
    real = real_program(name)
    if real is None:
        print(f"lane guard: no {name} on PATH besides the guard", file=sys.stderr, flush=True)
        return 127
    # Python starts with SIGPIPE and SIGXFSZ ignored, and an ignored signal survives exec: put
    # both back, or `cmd | head` in a shell the run starts gets EPIPE errors.
    for sig in (signal.SIGPIPE, signal.SIGXFSZ):
        signal.signal(sig, signal.SIG_DFL)
    os.execv(real, [sys.argv[0], *sys.argv[1:]])


if __name__ == "__main__":
    sys.exit(main())
