"""PreToolUse(Bash) guard for commands whose effect leaves this machine: a deploy, a write to a
remote database, a published package. hooks/outward-guard.sh runs it.

The test is the effect, not the code. A deploy can be rolled back and a migration reverted, but not
what they did to the people using the app meanwhile, so these ask Hayden each time, whatever the
auto-mode classifier thinks (Hayden, 2026-12-22). Publishing a package is refused: a session has no
reason to, and a published version can't be recalled. docs/delegation.md, "Guard by effect", has
the rule this is one part of; push_guard.py asks for public pushes, and settings.json for the MCP
tools that apply a migration or deploy a function.

Each simple command of the line is read (bash_words.calls), through npx, bunx, `pnpm dlx` and the
like, and the launchers in LAUNCHERS (`uv run`, `python -m`, `dotenv --`, `cross-env A=1`), with a
version suffix dropped (`npx wrangler@4 deploy`). A permission rule can't do this: it matches text
from the start, and would stop `wrangler deploy --dry-run` too, the common use. PROGRAMS lists what
asks. A verb is looked for at the start of the words that aren't options, with each word after an
option read both as its value (`wrangler --config f deploy`) and as the verb (`wrangler --verbose
deploy`). --help, a lone --version and --dry-run pass (but settings.json denies every plain `npm
publish`, a dry run too: `npm pack --dry-run` lists the same files), and so does --local where a
tool has it. npm keeps an option before `--` for itself, so only one after it reaches a script:
`npm run deploy --dry-run` deploys, and asks. psql passes when its host is this machine (no host at
all is a local socket), and asks for any other host and for one it can't read. A verb the shell
expands asks.

Accepted limits (accidents, not an adversary, are the target): a deploy inside a script file, a
Makefile, an alias, xargs, ssh, docker or `npx -c`, a launcher not in LAUNCHERS, or a package
script by a name without `deploy`, isn't seen, and neither is one that a merge or a push sets off
(those have their own prompts); a tool not in PROGRAMS passes; prisma, drizzle-kit and a bare psql
take their database from the environment or a file, which isn't read: the first two always ask, and
psql with no host passes.

judge(event) returns (decision, reason) or None. tests/setup/test_outward_guard.py holds the cases.
"""
import importlib.util
import json
import os
import re
import sys
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.realpath(__file__))
TAG = "[outward]"
CMD_MAX = 64 << 10


def verbs(text):
    """{verb words: the options of which one must be given, or None} from items `a b c` or
    `a b c: --x --y`, one a line or comma-separated."""
    out = {}
    for item in text.replace("\n", ",").split(","):
        verb, colon, needs = item.partition(": ")
        if verb.strip():
            out[tuple(verb.split())] = tuple(needs.split()) if colon else None
    return out


PROGRAMS = {
    "wrangler": verbs("""deploy, publish, rollback, delete, versions deploy, triggers deploy
        pages deploy, pages publish, secret put, secret delete, secret bulk
        versions secret put, versions secret delete, versions secret bulk
        pages secret put, pages secret delete, pages secret bulk
        pages project delete, pages deployment delete, r2 bucket delete, kv namespace delete
        queues delete, vectorize delete, hyperdrive update, hyperdrive delete
        d1 execute: --remote, d1 migrations apply: --remote, d1 delete, d1 time-travel restore
        kv key put: --remote, kv key delete: --remote, kv bulk put: --remote
        kv bulk delete: --remote, r2 object put: --remote, r2 object delete: --remote"""),
    "netlify": verbs("""deploy, env:set, env:unset, env:import, sites:delete, blobs:set
        blobs:delete"""),
    "firebase": verbs("""deploy, hosting:channel:deploy, hosting:clone, hosting:disable
        functions:delete, functions:config:set, functions:config:unset, functions:secrets:set
        functions:secrets:destroy, remoteconfig:rollback, auth:import, database:import
        firestore:delete, database:set, database:update, database:push
        database:remove"""),
    "flyctl": verbs("""deploy, launch, secrets set, secrets unset, secrets deploy, secrets import
        apps destroy, machine run, machine update, machine destroy, machines run, machines update
        machines destroy, scale count, scale vm, scale memory, volumes destroy"""),
    "railway": verbs("up, deploy, redeploy, down, variables: --set"),
    "heroku": verbs("""container:release, rollback, releases:rollback, config:set, config:unset
        pg:push, pg:reset, pg:copy, pg:promote, pg:psql, apps:destroy, pipelines:promote
        ps:scale, maintenance:on, run, run:detached, addons:destroy"""),
    "gcloud": verbs("""run deploy, run services update, run services update-traffic
        run services delete, run services replace, run jobs deploy, run jobs execute, app deploy
        app services set-traffic, app versions delete, functions deploy, functions delete
        builds submit, sql import, sql instances delete"""),
    "eas": verbs("""submit, deploy, update, update:republish, update:rollback
        update:roll-back-to-embedded, update:delete, channel:edit, workflow:run, metadata:push
        env:create, env:update, env:delete, build: --auto-submit --auto-submit-with-profile"""),
    "gh": verbs("""workflow run, release create, release edit, release upload, release delete
        repo delete, repo rename, repo archive, repo edit: --visibility
        repo create: --public"""),
    "supabase": verbs("""db push, db reset: --linked --db-url, migration up: --linked --db-url
        migration down: --linked --db-url, migration repair, functions deploy, functions delete
        secrets set, secrets unset, config push, projects delete, branches delete"""),
    "prisma": verbs("migrate deploy, migrate reset, migrate resolve, db push, db execute"),
    "drizzle-kit": verbs("push, migrate"),
}
ALIASES = {"fly": "flyctl", "ntl": "netlify", "eas-cli": "eas", "firebase-tools": "firebase",
           "netlify-cli": "netlify", "vc": "vercel", "@railway/cli": "railway"}
# vercel deploys on any first word that isn't one of its commands, and on none, so what passes is
# listed.
VERCEL_READS = {"alias ls", "bisect", "build", "certs ls", "dev", "dns ls", "domains inspect",
                "domains ls", "env list", "env ls", "env pull", "help", "init", "inspect", "link",
                "list", "login", "logout", "logs", "ls", "project inspect", "project ls",
                "projects ls", "pull", "switch", "teams ls", "whoami"}
PUBLISH = {"npm": verbs("publish"), "pnpm": verbs("publish"), "bun": verbs("publish"),
           "yarn": verbs("publish, npm publish"), "cargo": verbs("publish"),
           "uv": verbs("publish"), "poetry": verbs("publish"), "twine": verbs("upload"),
           "gem": verbs("push")}
RUNNERS = {"npx", "bunx", "pnpx"}
MANAGERS = {"npm", "pnpm", "yarn", "bun"}
RUN_VERBS = {"npm": {"exec", "x"}, "pnpm": {"dlx", "exec"}, "yarn": {"dlx", "exec"},
             "bun": {"x"}}
# Programs that run the command among their words, and the words that start it where one must.
LAUNCHERS = {"uvx": None, "uv": ("run", "tool"), "pipx": ("run",), "poetry": ("run",),
             "dotenv": None, "dotenv-cli": None, "cross-env": None, "cross-env-shell": None,
             "env-cmd": None, "doppler": ("run",), "infisical": ("run",), "op": ("run",)}
PYTHON = re.compile(r"python[\d.]*")
# vercel's global options that take no value: any other may, so the word after it may be that.
VERCEL_BARE = {"--debug", "-d", "--no-color", "--yes", "-y", "--non-interactive", "--prod"}
HELP = {"--help", "-h"}
DEPLOY_SCRIPT = re.compile(r"(?<![A-Za-z])deploy(?![a-z])")
TOOLS = set(PROGRAMS) | {"vercel"}
NAMED = set(PROGRAMS) | set(ALIASES) | set(PUBLISH) | RUNNERS | {"vercel", "psql"}
HEADS = NAMED | set(LAUNCHERS) | {"python"} | {f"python3{v}" for v in
                                                ("", *(f".{n}" for n in range(8, 20)))}
NAMES = re.compile(r"(?<![\w-])(" + "|".join(sorted(map(re.escape, NAMED), key=len, reverse=True))
                   + r")(?![\w-])")
QUIET = {"--dry-run", "--dry-run=true", "--dryRun"}
ASSIGN = re.compile(r"[A-Za-z_]\w*=")
HERE_HOSTS = re.compile(r"localhost|127(\.\d+){3}|::1|0\.0\.0\.0|/.*|")
EXPANSION = re.compile(r"[$`]|%(?:SUBST|ANSI|ARITH)%")


def bash_words():
    """hooks/bash_words.py, compiled from its source: python3 -I keeps the hooks dir off
    sys.path, and no .pyc is read."""
    path = os.path.join(HERE, "bash_words.py")
    with open(path, encoding="utf-8") as f:
        source = f.read()
    mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location("bash_words",
                                                                                 path))
    exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)
    return mod


def readings(args):
    """The words of args that aren't options, twice: all of them, and without the one after each
    option, which may be its value. Every word after a `--` counts in both."""
    whole, bare, after = [], [], False
    for i, a in enumerate(args):
        if a == "--":
            rest = args[i + 1:]
            return whole + rest, bare + rest
        if a.startswith("-") and len(a) > 1:
            after = "=" not in a
            continue
        whole.append(a)
        if not after:
            bare.append(a)
        after = False
    return whole, bare


def leads(args):
    """Where args' first word may be: each word after an option (its value, or the first word
    itself), up to the first word that follows no option. The last is the likeliest."""
    out = []
    for i, a in enumerate(args):
        if a.startswith("-") and len(a) > 1:
            continue
        out.append(i)
        if not i or not args[i - 1].startswith("-") or "=" in args[i - 1] or args[i - 1] == "--":
            break
    return out


def matched(table, args):
    """The verb of table that args' words start with, or None."""
    flags = {a.split("=", 1)[0] for a in args if a.startswith("-")}
    for i in leads(args):
        for words in readings(args[i:]):
            for verb, needs in table.items():
                if tuple(words[:len(verb)]) == verb and (needs is None or flags & set(needs)):
                    return " ".join(verb)
    return None


def unwrap(name, args):
    """(program, its args) for what a chain of runners and launchers ends in."""
    while True:
        inner = launched(name, args) or run_by(name, args)
        if inner == (name, args):
            return inner
        name, args = inner  # each step drops a word, so this ends


def launched(name, args):
    """(program, its args) for what a launcher runs, or None."""
    if PYTHON.fullmatch(name):
        for i, a in enumerate(args):
            if a == "-m":
                return (program(args[i + 1]), args[i + 2:]) if args[i + 1:] else None
            if not a.startswith("-") and (not i or args[i - 1] not in ("-W", "-X")):
                break  # a script, whose own words follow
        return None
    if name not in LAUNCHERS:
        return None
    if LAUNCHERS[name]:
        start = next((i for i in leads(args) if args[i] in LAUNCHERS[name]), None)
        if start is None:
            return None
        args = args[start + 1 + (args[start:start + 2] == ["tool", "run"]):]
    args = [a for i, a in enumerate(args) if not ASSIGN.match(a) or "--" in args[:i]]
    found = next((i for i in reversed(leads(args)) if program(args[i]) in HEADS), None)
    return None if found is None else (program(args[found]), args[found + 1:])


def run_by(name, args):
    """(program, its args) for what a package manager or runner runs, else (name, args)."""
    if name in RUN_VERBS:
        for i in leads(args):
            word, rest = args[i], args[i + 1:]
            if name == "yarn" and word == "workspace" and rest:
                return name, rest[1:]
            if name == "yarn" and word == "workspaces" and rest[:1] in (["foreach"], ["run"]):
                return name, rest[rest[0] == "foreach":]
            if word in RUN_VERBS[name]:
                args = rest
                break
            # pnpm, yarn and bun run a package's program by its bare name, `run` or not
            if name != "npm" and word == "run":
                found = next((k for k in leads(rest) if program(rest[k]) in TOOLS), None)
                if found is not None:
                    return program(rest[found]), rest[found + 1:]
            if name != "npm" and program(word) in TOOLS:
                return program(word), rest
        else:
            return name, args
    elif name not in RUNNERS:
        return name, args
    # The program is the first word that isn't an option; `-p x` and `--package x` name a package
    # to fetch, so the word after them isn't it.
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in ("-p", "--package", "--prefix", "-w", "--workspace", "--filter",
                              "-F", "-C", "--dir", "--cwd") else 1
    if i >= len(args):
        return name, []
    rest = args[i + 1:]
    if name == "npm" and "--" not in args:  # npm exec keeps every option for itself
        rest = [a for a in rest if not a.startswith("-") or a in HELP]
    return program(args[i]), rest


def script(name, args):
    """The deploy script a package manager's call runs, or ""."""
    for i in leads(args):
        if args[i] in ("run", "run-script"):
            names = [args[i + 1:][k] for k in leads(args[i + 1:])]
        else:  # `pnpm deploy` copies a package to a local folder; npm has no such command
            names = [args[i]] if name in ("yarn", "bun") else []
        for found in names:
            if DEPLOY_SCRIPT.search(found):
                return found
    return ""


def program(word):
    """A package or path word's program name: no version, no scope dir, no path."""
    word = re.sub(r"(?<=.)@[^/]*$", "", word)
    base = os.path.basename(word)
    return ALIASES.get(word) or ALIASES.get(base, base)


def quiet(name, args):
    """Whether args only show help or a version, or make it a dry run."""
    # gcloud's --version names the version it deploys, so it asks for one only when alone.
    if HELP & set(args) or args in (["--version"], ["-v"]):
        return True
    if name == "npm" and script(name, args):
        args = args[args.index("--"):] if "--" in args else []
    return bool(QUIET & set(args))


def judge_call(name, args, prefix):
    """("deny" | "ask", what it does) for one simple command, or None."""
    name, args = unwrap(name, args)
    name = ALIASES.get(name, name)
    if name == "cargo" and args and args[0].startswith("+"):
        args = args[1:]  # the toolchain
    if name == "psql":  # its -h is the host
        where = psql_host(args, dict(prefix))
        return ("ask", f"psql opens a database on {where}") if where else None
    if quiet(name, args):
        return None
    # The texts below name the verb alone: an option or a later word may hold a token.
    if name in PUBLISH and (verb := matched(PUBLISH[name], args)):
        return "deny", f"`{name} {verb}` publishes a package, which can't be recalled"
    if name in MANAGERS:
        found = script(name, args)
        return ("ask", f"`{name} {found}` runs a deploy script") if found else None
    if name not in TOOLS or "--local" in args:
        return None
    if name == "vercel":
        args = [a for a in args if a not in VERCEL_BARE]
    at = leads(args)
    words = readings(args[at[-1]:])[0] if at else []
    if name == "vercel":
        if words and (words[0] in VERCEL_READS or " ".join(words[:2]) in VERCEL_READS):
            return None
        return "ask", "`vercel` deploys or changes a live app"
    if name == "gcloud":
        args = [a for a in args if a not in ("alpha", "beta")]
    verb = matched(PROGRAMS[name], args)
    if verb:
        return "ask", f"`{name} {verb}` changes something live, or publishes it"
    if words and EXPANSION.search(words[0]):
        return "ask", f"`{name}` takes its command from a word the shell expands"
    return None


# psql's options that take a value, short and long (psql 16's --help).
PSQL_SHORT = re.compile(r"-[^hdpUcfvoLFRPT]*([hdpUcfvoLFRPT])(.*)", re.S)
PSQL_LONG = {"--host", "--dbname", "--port", "--username", "--command", "--file", "--set",
             "--variable", "--output", "--log-file", "--field-separator", "--record-separator",
             "--pset", "--table-attr"}


def psql_host(args, env):
    """Where psql connects, when that isn't this machine; else "". Never the whole URL, which may
    hold a password."""
    unread = "a host that can't be read"
    if {"--help", "--version", "-V", "-?"} & set(args):
        return ""
    given, pos, i = {}, [], 0
    while i < len(args):
        a = args[i]
        i += 1
        short = None if a.startswith("--") else PSQL_SHORT.fullmatch(a)
        name, eq, value = a.partition("=")
        if a.startswith("--"):
            taken = name in PSQL_LONG and not eq
        elif short:
            name, value = {"h": "--host", "d": "--dbname"}.get(short[1], short[1]), short[2]
            taken = not value
        else:
            if not a.startswith("-"):
                pos.append(a)
            continue
        if taken:
            value, i = (args[i] if i < len(args) else ""), i + 1
        given[name] = value
    host = given.get("--host", env.get("PGHOST", ""))
    target = given.get("--dbname") or (pos[0] if pos else "")
    if EXPANSION.search(target) or EXPANSION.search(host) or \
            re.search(r"\bservice\s*=", target) or "PGSERVICE" in env:
        return unread
    hosts = []
    if re.match(r"postgres(ql)?://", target):
        try:
            url = urlsplit(target)
            hosts = [url.hostname or "", *parse_qs(url.query).get("host", []),
                     *parse_qs(url.query).get("hostaddr", [])]
        except ValueError:
            return unread
    elif "=" in target:
        hosts = [h.strip("'") for h in re.findall(r"\bhost(?:addr)?\s*=\s*(\S+)", target)]
    hosts = [h for h in hosts if h] or [host]
    # psql tries a list of hosts in order, so each must be this machine.
    return next((h for hs in hosts for h in hs.split(",") if not HERE_HOSTS.fullmatch(h)), "")


def judge(event):
    """("deny" | "ask", reason) for a Bash event, or None to let it run."""
    if event.get("tool_name") not in (None, "Bash"):
        return None
    inp = event.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    if not isinstance(command, str) or not NAMES.search(command):
        return None
    why, found = "", []
    if len(command) > CMD_MAX:
        why = "the command is too long to read"
    else:
        try:
            found = [v for name, args, prefix, _ in bash_words().calls(command, HEADS, None)
                     if (v := judge_call(name, args, prefix))]
        except (ValueError, RecursionError) as e:
            why = f"the command can't be parsed ({type(e).__name__})"
    if why:
        return "ask", (f"{TAG} It names a tool that can deploy, publish or write to a live "
                       f"service, and {why}, so it needs Hayden's ok.")
    denied = [text for kind, text in found if kind == "deny"]
    if denied:
        return "deny", (f"{TAG} {denied[0]}. No session publishes packages: tell Hayden, who can "
                        "run it in his own terminal.")
    if found:
        return "ask", (f"{TAG} " + "; ".join(text for _, text in found) + ". What it does to the "
                       "people using it can't be undone, so it needs Hayden's ok.")
    return None


def main():
    event = json.load(sys.stdin)  # unreadable: raise, and the shim's fallback decides
    verdict = judge(event) if isinstance(event, dict) else None
    if verdict:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": verdict[0],
                                                 "permissionDecisionReason": verdict[1]}}))


if __name__ == "__main__":
    main()
