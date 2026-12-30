"""PreToolUse(Bash) guard for commands whose effect leaves this machine (a deploy, a write to a
remote database, a published package) and for password managers' command line tools.
hooks/outward-guard.sh runs it.

The test is the effect, not the code. A deploy can be rolled back and a migration reverted, but not
what they did to the people using the app meanwhile, so these ask Hayden each time, whatever the
auto-mode classifier thinks (Hayden, 2026-12-22). Publishing a package is refused: a session has no
reason to, and a published version can't be recalled. So is every call of a tool in VAULTS, --help
and --version included: an unlocked password manager can answer any process of the same terminal
program, so one approval of his could reach every session (Hayden, 2026-12-29). docs/delegation.md,
"Guard by effect", has the rule this is one part of; push_guard.py asks for public pushes, and
settings.json for the MCP tools that apply a migration or deploy a function.

Each simple command of the line is read (bash_words.calls), through npx, bunx, `pnpm dlx` and the
like, and the launchers in LAUNCHERS (`uv run`, `python -m`, `dotenv --`, `cross-env A=1`), with a
version suffix dropped (`npx wrangler@4 deploy`). A permission rule can't do this: it matches text
from the start, and would stop `wrangler deploy --dry-run` too, the common use.

TOOLS lists what passes for each of its tools, and every other command of it asks, one the tool
gains later included: reads pass whatever their options, but for the few that write (reading
production data changes nothing for its users), and local forms pass unless an option sends them to
a remote (`supabase db query --linked`). An entry passes that command alone, so a longer one asks
(`railway variables set`) unless the entry says that names follow it. Options before the command are
read by the tool's own list, and one not on it asks. gh is the exception: most of its commands are
everyday ones with rules of their own, so GH and api_effect() list what asks, and `gh run rerun`
asks GitHub what set the run off: a pull request's checks pass, and any other event asks, as does
one GitHub doesn't tell. --help, a lone --version and --dry-run pass (but settings.json denies every
plain `npm publish`, a dry run too: `npm pack --dry-run` lists the same files). A package manager's
script with `deploy` in its name asks, but for one that says `dry`. npm keeps an option before `--`
for itself, so only one after it reaches a script: `npm run deploy --dry-run` deploys, and asks.
psql passes when its host is this machine (no host at all is a local socket), and asks for any other
host and for one it can't read.

Accepted limits (accidents, not an adversary, are the target): a call inside a script file, a
Makefile, an alias, xargs, ssh, docker, `npx -c`, a `bash -c` with an expansion or a heredoc into a
shell, a launcher not in LAUNCHERS, a program named by a variable (`$W deploy`), a command given
whole to an option (`doppler run --command`), a commit made through `gh api`, or a package script by
a name without `deploy`, isn't seen, nor is a deploy in an unquoted heredoc's $(...), and neither is
one that a merge or a push sets off (those have their own prompts); a tool not in TOOLS passes;
`wrangler dev` may use live bindings its config names, and a project's own wrangler 3 writes to the
live kv and r2 stores by default; a pull request's workflow that deploys passes; a word behind an
option TOOLS doesn't know is taken for that option's value; an `op` that isn't the command is taken
for the tool behind a wrapper's or a runner's option (`sudo -u op ls`, `sudo -n ls op`, `npx -y
serve op`), first in an array or on a line of one, and in `(( op > 1 ))`; a bare `op` just before a
`)` passes; prisma, drizzle-kit and a bare psql take their database from the environment or a file,
which isn't read, so `prisma migrate dev` and a psql with no host pass wherever that points.

judge(event) returns (decision, reason) or None. tests/setup/test_outward_guard.py holds the cases.
"""
import importlib.util
import json
import os
import re
import sys
import time
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.realpath(__file__))
TAG = "[outward]"
CMD_MAX = 64 << 10
LOOKUP_WAIT = 2.5  # seconds for GitHub to say what a run is; settings.json ends the shim at 4


def verbs(text):
    """{verb words: the options of which one must be given, or None} from items `a b c` or
    `a b c: --x --y`, one a line or comma-separated."""
    out = {}
    for item in text.replace("\n", ",").split(","):
        verb, colon, needs = item.partition(": ")
        if verb.strip():
            out[tuple(verb.split())] = tuple(needs.split()) if colon else None
    return out


# What passes, per tool: "reads", which only show something, log in or link a folder to a project,
# whatever their options but one of "writes", and "local", which act on this machine unless one of
# "remote" is given. Anything else asks, an unknown or new command included. An entry passes that
# command alone: a word more may be a subcommand that writes (`railway variables set`), so it asks.
# A ` *` says that the command has no subcommands and takes names or paths. `x:*` is any word so
# begun, names after it too. "value" and "bare" are options with and without a value: before the
# command another one asks, and after it another one is taken to have the next word for its value.
# From each tool's own docs, read 2026-12-22.
TOOLS = {
    "wrangler": {
        "reads": """whoami, login, logout, docs *, auth list, deployments list, deployments status
            versions list, versions view *, tail *, secret list, versions secret list, d1 list
            d1 info *, d1 insights *, d1 time-travel info *, d1 migrations list *
            kv namespace list, kv key list, kv key get *, kv bulk get *, r2 bucket list
            r2 bucket info *, r2 object get *, pages project list, pages deployment list
            pages deployment tail *, pages secret list, queues list, queues info *
            hyperdrive list, hyperdrive get *, vectorize list, vectorize get *, vectorize info *
            telemetry status""",
        "local": """dev *, pages dev *, build *, types *, d1 execute *, d1 export *
            d1 migrations apply *, d1 migrations create *, kv key put *
            kv key delete *, kv bulk put *, kv bulk delete *
            r2 object put *, r2 object delete *, pages functions build *""",
        "remote": "--remote -r --no-local --local=false --tunnel",
        "value": "--config -c --cwd --env -e --env-file --profile"},
    "vercel": {
        "reads": """list *, ls *, inspect *, logs *, whoami, login *, logout, help *, alias list
            alias ls, env list *, env ls *, domains list, domains ls, domains inspect *
            domains price *, domains check *, dns list *, dns ls *, certs list, certs ls
            project list, project ls, project inspect *, projects ls, projects list, teams list
            teams ls, promote status *, rollback status *, blob list, crons list, bisect""",
        "local": "build, dev *, init *, pull *, link, env pull *, switch *",
        "value": """--cwd --global-config -Q --local-config -A --scope -S --team -T --token -t
            --project""",
        "bare": "--debug -d --no-color --no-retry --non-interactive --yes -y"},
    "netlify": {
        "reads": """status, status:hooks, logs, sites:list, sites:search *, env:list, env:get *
            blobs:list *, blobs:get *, functions:list, teams:list, recipes:list, open, open:admin
            open:site, login, logout, help *""",
        "local": "link, unlink, serve, functions:serve *, functions:build, build, dev",
        "remote": "--live", "value": "--auth --filter", "bare": "--debug"},
    "firebase": {
        "reads": """login, logout *, login:list, help *, open *, projects:list, apps:list *
            apps:sdkconfig *, apphosting:backends:list, apphosting:backends:get *
            firestore:locations, firestore:indexes, firestore:databases:list
            firestore:databases:get *, functions:list, functions:log, functions:config:get *
            ext:list, ext:info *, hosting:sites:list, hosting:sites:get *, hosting:channel:list
            hosting:channel:open *, database:get *, database:profile, database:instances:list
            remoteconfig:get, remoteconfig:versions:list, dataconnect:services:list
            dataconnect:sql:diff *""",
        "local": "use *, serve, emulators:*",
        "value": "--project -P --token --config --account", "bare": "--debug --non-interactive"},
    "flyctl": {
        "reads": """status, logs, version, docs, doctor, dashboard, ping *, dig *, auth whoami
            auth login, auth logout, apps list, machine list, machine status *, machines list
            machines status *, secrets list, volumes list, releases, ips list, certs list
            certs show *, scale show, config show, config validate, image show, services list""",
        "value": "-t --access-token -a --app -c --config", "bare": "--debug --verbose -j --json"},
    "railway": {
        "reads": """login, logout, whoami, list, status, logs *, metrics, open, docs
            deployment list, variable, variable list, variables, variables list, domain list
            domain status *, volume list, bucket list, functions list""",
        "local": "link, unlink", "writes": "--set --set-from-stdin",
        "value": "-s --service -e --environment", "bare": "--json -y --yes -k --kv"},
    "heroku": {
        "reads": """auth:whoami, auth:login, login, access, addons, addons:info *, addons:plans *
            apps, apps:info *, buildpacks, certs, certs:info, ci, ci:info *, config, config:get *
            domains, domains:info *, drains, features, features:info *, keys, labs, logs
            maintenance, members, pg:info *, pg:backups, pg:bloat *, pg:blocking *, pg:locks *
            pg:outliers *, pg:ps *, pg:settings *, pg:table-size *, pipelines, pipelines:info *
            plugins, ps, regions, releases, releases:info *, releases:output *, redis:info *
            spaces, spaces:info *, help *""",
        "value": "-a --app -r --remote -n --num"},
    "eas": {
        "reads": """login, logout, whoami, account:login, account:logout, account:view, branch:list
            branch:view *, build:list, build:view *, build:version:get, channel:list
            channel:view *, config, diagnostics, device:list, device:view *, env:list *, env:get *
            update:list, update:view *, submit:list, submit:view *, project:info, webhook:list
            webhook:view *, workflow:runs *, workflow:view *, workflow:status *, workflow:logs *
            workflow:validate *, help *""",
        # a build reaches no one until it is submitted
        "local": """build, build:download, build:run, build:inspect, env:pull *, metadata:lint
            metadata:pull""",
        "remote": "--auto-submit --auto-submit-with-profile -s"},
    "supabase": {
        "reads": """login, logout, link, whoami, status, services, help *, completion *
            projects list, projects api-keys, orgs list, branches list, branches get *
            backups list, functions list, secrets list, storage ls *, sso list, sso show *
            sso info, domains get, network-bans get, network-restrictions get
            ssl-enforcement get, postgres-config get, snippets list, inspect db *
            inspect report, migration list, migration fetch, db dump, db diff, db lint
            db advisors, functions download *, gen types *""",
        "local": """init, start, stop, unlink, migration new *, migration up, migration down
            migration squash, db start, db reset, db query *, test db *, test new *
            functions new *, functions serve *, gen signing-key, db push: --local
            migration repair *: --local""",
        "remote": "--linked --remote --db-url --project-ref",
        "value": """--agent --dns-resolver --log-level --network-id -o --output --output-format
            --profile --workdir""",
        "bare": "--debug --experimental --yes --create-ticket"},
    # These two take their database from a file or the environment, which isn't read.
    "prisma": {
        "reads": "version, validate, debug, migrate status, migrate diff, help *",
        "local": "init, generate, format, db pull, dev, migrate dev", "remote": "--db --prompt"},
    "drizzle-kit": {"reads": "check, export, help *", "local": "generate, up, pull, introspect"},
    "gcloud": {  # its reads are told by gcloud_reads; these groups act on this machine alone
        "reads": "", "local": "config *, auth *, components *, info, version, help *, topic *",
        "value": """--account --billing-project --configuration --flatten --format --project
            --verbosity --access-token-file --impersonate-service-account --trace-token""",
        "bare": "--quiet -q --log-http --user-output-enabled --no-user-output-enabled"},
}


def entries(text):
    """{command words: (whether names may follow, the options of which one must be given or None)}
    from TOOLS' text."""
    return {tuple(w for w in verb if w != "*"): (verb[-1] == "*" or verb[0].endswith(":*"), needs)
            for verb, needs in verbs(text).items()}


TOOLS = {name: {key: entries(text) if key in ("reads", "local") else set(text.split())
                for key, text in tool.items()} for name, tool in TOOLS.items()}
# gcloud's groups are many, so a read is a read's verb after nothing but words of these: a name
# that looks like one (`run deploy list`) comes after a verb.
GCLOUD_GROUPS = set("""alpha app beta artifacts builds buckets backups compute databases disks
    docker folders functions iam images instances jobs keys logging networks objects operations
    organizations packages projects pubsub repositories revisions roles run schedulers secrets
    service-accounts services sql storage subscriptions tasks topics triggers users versions
    zones regions executions logs container clusters scheduler addresses backend-services
    firewall-rules forwarding-rules instance-groups instance-templates managed snapshots
    ssl-certificates subnets routers url-maps node-pools dns managed-zones record-sets monitoring
    kms keyrings redis workflows eventarc""".split())
GCLOUD_READS = {"list", "describe", "get-iam-policy", "get-value", "read", "ls", "du", "cat",
                "tail", "log"}
# gh's other commands are everyday ones with rules of their own, so what asks is listed.
GH = verbs("""workflow run, release create, release new, release edit, release upload
    release delete, release delete-asset, repo delete, repo rename, repo archive
    repo edit: --visibility, repo create: --public, repo new: --public, gist create: --public -p
    gist new: --public -p""")
GH_API_VALUE = {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header", "--input",
                "-q", "--jq", "-t", "--template", "-p", "--preview", "--cache", "--hostname"}
ALIASES = {"fly": "flyctl", "ntl": "netlify", "eas-cli": "eas", "firebase-tools": "firebase",
           "netlify-cli": "netlify", "vc": "vercel", "@railway/cli": "railway",
           "op.exe": "op", "bw.exe": "bw", "@bitwarden/cli": "bw"}
# Password managers' command line tools, refused whatever they are told to do.
VAULTS = {"op": "1Password", "bw": "Bitwarden"}
PUBLISH = {"npm": verbs("publish, unpublish, deprecate, dist-tag add, dist-tag rm, dist-tags add"),
           "pnpm": verbs("publish, unpublish, deprecate, dist-tag add, dist-tag rm"),
           "bun": verbs("publish"),
           "yarn": verbs("publish, npm publish"), "cargo": verbs("publish, yank"),
           "uv": verbs("publish"), "poetry": verbs("publish"), "twine": verbs("upload"),
           "gem": verbs("push, yank")}
RUNNERS = {"npx", "bunx", "pnpx"}
MANAGERS = {"npm", "pnpm", "yarn", "bun"}
RUN_VERBS = {"npm": {"exec", "x"}, "pnpm": {"dlx", "exec"}, "yarn": {"dlx", "exec"},
             "bun": {"x"}}
# Programs that run the command among their words, and the words that start it where one must.
LAUNCHERS = {"uvx": None, "uv": ("run", "tool"), "pipx": ("run",), "poetry": ("run",),
             "dotenv": None, "dotenv-cli": None, "cross-env": None, "cross-env-shell": None,
             "env-cmd": None, "doppler": ("run",), "infisical": ("run",)}
# The options of a launcher or a runner whose value is no command.
LAUNCHER_VALUE = {"-w", "-p", "--with", "--with-requirements", "--with-editable", "--python",
                  "--extra", "--group", "--env-file", "--project", "--directory", "--package", "--from"}
RUNNER_VALUE = {"-p", "--package", "--prefix", "-w", "--workspace", "--filter", "-F", "-C", "--dir",
                "--cwd"}
OLD_WRANGLER = re.compile(r"wrangler@\D?[0-3](\.|$)")
# `command -v x` looks x up. bash_words reads it as a call of x, and too much else relies on that
# reader to change it for this.
LOOKUP = re.compile(r"""(?<![\w-])command\s+-[pvV]*[vV]\s+[^;&|()<>\n`"']*""")
VAULT = re.compile(r"(?<![\w-])(?:op|bw|@bitwarden/cli)(?![\w-])")
# A bare name just before a `)` or a `()`: a case pattern, one of a regex's choices or a function's
# definition. Only the word itself is passed over, so no call with arguments is.
NAMESAKE = re.compile(r"""(?<![\w-])(?:op|bw)
    (?=["']?\s*(?:\(\s*\)|(?:\|\s*[^\s()|;&<>]+\s*){0,20}\)))""", re.X)
FILL = re.compile(r"\\.|\$\((?!\()|`", re.S)  # what filled_in looks for in a heredoc
# A quoted heredoc on a line that names no shell: text, so a tool it names isn't run.
DOCUMENT = re.compile(r"^(?!.*\b(?:ba|z|da)?sh\b).*<<-?\s*(['\"])(\w+)\1.*\n(?s:.*?)^\s*\2$", re.M)
PYTHON = re.compile(r"python[\d.]*")
# A package manager's options whose value is no command, and its commands that only fetch packages.
MANAGER_VALUE = {"--filter", "-F", "-C", "--dir", "--prefix", "--cwd", "--workspace"}
INSTALLS = {"add", "install", "i", "ci", "remove", "rm", "uninstall", "un", "update", "up",
            "upgrade", "why", "view", "info", "outdated", "audit", "link", "unlink", "list", "ls"}
HELP = {"--help", "-h"}
DEPLOY_SCRIPT = re.compile(r"(?<![A-Za-z])deploy(?![a-z])")
DRY_SCRIPT = re.compile(r"(?<![A-Za-z])dry(?![a-z])")
RUNNABLE = set(TOOLS) | set(VAULTS) | {"gh"}
NAMED = set(TOOLS) | set(VAULTS) | set(ALIASES) | set(PUBLISH) | RUNNERS | {"gh", "psql"}
HEADS = NAMED | set(LAUNCHERS) | {"python"} | {f"python3{v}" for v in
                                                ("", *(f".{n}" for n in range(8, 20)))}
NAMES = re.compile(r"(?<![\w-])(" + "|".join(sorted(map(re.escape, NAMED), key=len, reverse=True))
                   + r")(?![\w-])")
QUIET = {"--dry-run", "--dry-run=true", "--dryRun"}
ASSIGN = re.compile(r"[A-Za-z_]\w*=")
HERE_HOSTS = re.compile(r"localhost|127(\.\d+){3}|::1|0\.0\.0\.0|/.*|")
EXPANSION = re.compile(r"[$`]|%(?:SUBST|ANSI|ARITH)%")


def load(name):
    """hooks/<name>.py, compiled from its source: python3 -I keeps the hooks dir off sys.path, and
    no .pyc is read."""
    path = os.path.join(HERE, name + ".py")
    with open(path, encoding="utf-8") as f:
        source = f.read()
    mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location(name, path))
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


def leads(args, valued=frozenset()):
    """Where args' first word may be: each word after an option (its value, or the first word
    itself), up to the first word that follows no option. The last is the likeliest. valued: the
    options known to take a value, which is no first word."""
    out = []
    for i, a in enumerate(args):
        if a.startswith("-") and len(a) > 1:
            continue
        if i and args[i - 1] in valued:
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


def words_of(tool, args):
    """The words of a tool's call that aren't options or their values, or None when an option not
    known to come before the command does. After the command, a word behind an option the table
    doesn't know is taken for its value."""
    out, i = [], 0
    while i < len(args):
        a, i = args[i], i + 1
        name, eq, _ = a.partition("=")
        if not a.startswith("-"):
            out.append(a)
        elif name in tool.get("value", ()):
            i += not eq
        elif a == "--" or name in tool.get("bare", ()) or eq:
            continue
        elif not out:
            return None
        elif i < len(args) and not args[i].startswith("-"):
            i += 1
    return out


def listed(table, words, flags):
    """Whether table passes the command that words are."""
    for verb, (named, needs) in table.items():
        same = words[0].startswith(verb[0][:-1]) if verb[0].endswith(":*") else \
            tuple(words[:len(verb)]) == verb
        if same and (named or len(words) == len(verb)) and (needs is None or flags & set(needs)):
            return True
    return False


def gcloud_reads(words):
    """Whether gcloud's words are groups and then a verb that only reads."""
    verb = next((w for w in words if w not in GCLOUD_GROUPS), None)
    return verb in GCLOUD_READS


def harmless(name, words, args):
    """Whether a tool's command only reads, or acts on this machine alone."""
    tool = TOOLS[name]
    flags = {f for a in args if a.startswith("-") for f in (a, a.split("=", 1)[0])}
    if not words:
        return words is not None and name != "vercel"  # vercel deploys; the rest print their help
    if flags & tool.get("writes", set()):
        return False
    return listed(tool["reads"], words, flags) or name == "gcloud" and gcloud_reads(words) or \
        listed(tool.get("local", {}), words, flags) and not flags & tool.get("remote", set())


def unwrap(name, args):
    """(program, its args, the variables set for it) for what a chain of runners and launchers
    ends in."""
    env = {}
    while True:
        inner = launched(name, args, env) or run_by(name, args)
        if inner == (name, args):
            return name, args, env
        name, args = inner  # each step drops a word, so this ends


def launched(name, args, env):
    """(program, its args) for what a launcher runs, or None. env gains the variables it sets."""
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
    if name.startswith("dotenv"):  # python's has a `run` before the command, npm's has not
        start = next((i for i in leads(args) if args[i] == "run"), None)
        args = args if start is None else args[start + 1:]
    plain = [i for i, a in enumerate(args) if not ASSIGN.match(a)]
    at = [plain[k] for k in leads([args[i] for i in plain], LAUNCHER_VALUE)]
    found = next((i for i in reversed(at) if program(args[i]) in HEADS), None)
    if found is None:
        return None
    env.update(a.split("=", 1) for i, a in enumerate(args[:found]) if i not in plain)
    return program(args[found]), args[found + 1:]


def run_by(name, args):
    """(program, its args) for what a package manager or runner runs, else (name, args)."""
    if name in RUN_VERBS:
        for i in leads(args, MANAGER_VALUE):
            word, rest = args[i], args[i + 1:]
            if word in INSTALLS:
                return name, args
            if name == "yarn" and word == "workspace" and rest:
                return name, rest[1:]
            if name == "yarn" and word == "workspaces" and rest[:1] in (["foreach"], ["run"]):
                return name, rest[rest[0] == "foreach":]
            if word in RUN_VERBS[name]:
                args = rest
                break
            # pnpm, yarn and bun run a package's program by its bare name, `run` or not
            if name != "npm" and word == "run":
                found = next((k for k in leads(rest, MANAGER_VALUE)
                              if program(rest[k]) in RUNNABLE), None)
                if found is not None:
                    return program(rest[found]), rest[found + 1:]
            if name != "npm" and program(word) in RUNNABLE:
                return program(word), rest
        else:
            return name, args
    elif name not in RUNNERS:
        return name, args
    # The program is the first word that may be one and names a tool, or else the first.
    at = leads(args, RUNNER_VALUE)
    if not at:
        return name, []
    i = next((i for i in at if program(args[i]) in HEADS), at[0])
    rest = args[i + 1:]
    if OLD_WRANGLER.match(args[i]) and {"kv", "r2"} & set(rest):  # live before 4, but for --local
        rest = rest if "--local" in rest else [*rest, "--remote"]
    if name == "npm" and "--" not in args:  # npm exec keeps every option for itself
        rest = [a for a in rest if not a.startswith("-") or a in HELP]
    return program(args[i]), rest


def script(name, args):
    """The deploy script a package manager's call runs, or ""."""
    for i in leads(args, MANAGER_VALUE):
        if args[i] in INSTALLS:
            break
        if args[i] in ("run", "run-script"):
            names = [args[i + 1:][k] for k in leads(args[i + 1:], MANAGER_VALUE)]
        elif name == "npm" or (name, args[i]) == ("pnpm", "deploy"):
            names = []  # npm runs none by its bare name, and `pnpm deploy` copies to a folder
        else:
            names = [args[i]]
        for found in names:
            if DEPLOY_SCRIPT.search(found) and not DRY_SCRIPT.search(found):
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
    return bool(QUIET & set(args)) or name == "cargo" and "-n" in args


def gh_effect(args, env, cwd):
    """What a gh call changes for others, for its prompt, or None."""
    api = args[:1] == ["api"]
    valued = GH_API_VALUE if api else {"-R", "--repo", "-j", "--job"}
    words, given, fields, i = [], {}, [], 0
    while i < len(args):
        a, i = args[i], i + 1
        if not a.startswith("-"):
            words.append(a)
            continue
        name, eq, value = a.partition("=")
        if a[:2] in valued and len(a) > 2:  # `-XPOST`
            name, value = a[:2], a[2:].removeprefix("=")
        elif name in valued and not eq:
            value, i = (args[i] if i < len(args) else ""), i + 1
        given[name] = value
        if api and name in ("-f", "--raw-field", "-F", "--field"):
            fields.append(value)
    if api:
        return api_effect(words[1] if words[1:] else "", given, fields, cwd)
    if words[:2] == ["run", "rerun"]:
        repo = given.get("-R", given.get("--repo", env.get("GH_REPO")))
        run = words[2] if len(words) == 3 and not {"-j", "--job"} & set(given) else ""
        return rerun_effect(run, repo, cwd)
    verb = matched(GH, args)
    return verb and f"`gh {verb}` changes something live, or publishes it"


def api_effect(endpoint, given, fields, cwd):
    """gh_effect for `gh api`: the endpoints that do what GH's commands do."""
    body = fields or "--input" in given
    method = given.get("-X", given.get("--method", "POST" if body else "GET")).upper()
    if method == "GET":
        return None
    path = endpoint.removeprefix("https://api.github.com").split("?")[0].strip("/")
    if m := re.fullmatch(r"repos/([^/]+/[^/]+)/actions/runs/(\d+)/rerun(-failed-jobs)?", path):
        return rerun_effect(m[2], None if "{" in m[1] else m[1], cwd)
    private = {"visibility=private", "visibility=internal", "private=true"} & set(fields)
    shows = any(re.match(r"visibility=|private=false", f) for f in fields) or "--input" in given
    if re.fullmatch(r"repos/[^/]+/[^/]+", path):
        hit = method == "DELETE" or shows and not private
    elif re.fullmatch(r"user/repos|orgs/[^/]+/repos", path):
        hit = not private  # a repo is public unless told otherwise
    elif path == "gists":
        hit = "public=true" in fields or "--input" in given
    else:
        hit = re.fullmatch(r"repos/[^/]+/[^/]+/(actions/workflows/[^/]+/dispatches|dispatches"
                           r"|deployments|releases(/assets)?(/\d+)?|pages(/\w+)?"
                           r"|actions/jobs/[^/]+/rerun|actions/runs/\d+/pending_deployments)", path)
    return "this `gh api` call deploys, publishes or shows a repo to others" if hit else None


def rerun_effect(run, repo, cwd):
    """gh_effect for a rerun: None when a pull request set the run off, whose checks reach no user.
    Any other event may be a deploy (a push to main, a dispatch), and so may one GitHub doesn't
    tell."""
    push = load("push_guard")
    push._END[0] = time.monotonic() + LOOKUP_WAIT
    if repo is None and cwd and os.path.isdir(cwd):  # a run of another repo is a 404, which asks
        try:
            repo = "/".join(push.github_repo(push.urls(cwd, push.REMOTE)[0]) or ())
        except (push.GitFail, IndexError):
            repo = ""
    elif repo and "://" in repo:
        repo = "/".join(push.github_repo(repo) or ())
    event = None
    if re.fullmatch(r"\d+", run) and re.fullmatch(r"\w[\w.-]*/\w[\w.-]*", repo or ""):
        event = push.gh_api(f"repos/{repo}/actions/runs/{run}", "--jq", ".event")
    told = event.decode("utf-8", "replace").strip() if event else ""
    if told == "pull_request":
        return None
    why = f"a `{told}` set off" if re.fullmatch(r"\w+", told) else "GitHub didn't describe"
    return f"it reruns a workflow run that {why}, which may deploy"


def judge_call(name, args, prefix, cwd):
    """("deny" | "ask", what it does) for one simple command, or None."""
    name, args, env = unwrap(name, args)
    name = ALIASES.get(name, name)
    if name in VAULTS:
        return "deny", (f"`{name}` is {VAULTS[name]}'s command line tool, and an unlocked vault "
                        "answers it with any secret. No session runs it, not even for its version")
    if name == "cargo" and args and args[0].startswith("+"):
        args = args[1:]  # the toolchain
    if name == "psql":  # its -h is the host
        where = psql_host(args, {**dict(prefix), **env})
        return ("ask", f"psql opens a database on {where}") if where else None
    if quiet(name, args):
        return None
    # The texts below name the verb alone: an option or a later word may hold a token.
    if name in PUBLISH and (verb := matched(PUBLISH[name], args)):
        return "deny", (f"`{name} {verb}` changes a public package, which can't be undone. No "
                        "session publishes packages")
    if name in MANAGERS:
        found = script(name, args)
        return ("ask", f"`{name} {found}` runs a deploy script") if found else None
    if name == "gh":
        effect = gh_effect(args, {**dict(prefix), **env}, cwd)
        return ("ask", effect) if effect else None
    if name not in TOOLS:
        return None
    words = words_of(TOOLS[name], args)
    if harmless(name, words, args):
        return None
    shown = [name]
    for w in (words or [])[:2]:
        if not re.fullmatch(r"[a-z][a-z0-9:-]*", w):
            break
        shown.append(w)
    return "ask", f"`{' '.join(shown)}` isn't known to only read or to stay on this machine"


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
    away = next((h for hs in hosts for h in hs.split(",") if not HERE_HOSTS.fullmatch(h)), "")
    return away if re.fullmatch(r"[\w.:-]*", away) else unread


def filled_in(shell, text, depth=0):
    """What the shell runs to fill in text's unquoted heredocs: the inside of each $(...) and
    `...` in them, also in a heredoc that a $(...) of text holds. Quotes mean nothing there, so
    each is looked for by itself. shell: bash_words."""
    if depth > shell.NEST_MAX:
        raise ValueError(f"substitutions nested over {shell.NEST_MAX} deep")
    bodies, docs, filled, out = [], [], [], []
    shell.prepass(text, bodies, docs, filled=filled)
    for body in bodies:
        if "<<" in body and VAULT.search(body):
            out += filled_in(shell, body, depth + 1)
    for doc in (d for d, fills in zip(docs, filled) if fills):
        i = 0
        while m := FILL.search(doc, i):
            i = m.end()
            if m[0][0] != "\\":
                start, i = i, shell.closing(doc, i) if m[0] == "$(" else \
                    shell.skip_quoted(doc, i, "`")
                out.append(doc[start:i - 1])
    return out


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
            cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else None
            shell = load("bash_words")
            text = NAMESAKE.sub("x", LOOKUP.sub("true ", command))
            texts = [text, *(filled_in(shell, text) if VAULT.search(text) else ())]
            found = [v for t in texts for call in shell.calls(t, HEADS, cwd)
                     if (v := judge_call(*call))]
        except (ValueError, RecursionError) as e:
            if not NAMES.search(DOCUMENT.sub("", command)):
                return None
            why = f"the command can't be parsed ({type(e).__name__})"
    if why:
        return "ask", (f"{TAG} It names a tool that can deploy, publish, write to a live "
                       f"service or read a password manager, and {why}, so it needs Hayden's ok.")
    denied = [text for kind, text in found if kind == "deny"]
    if denied:
        return "deny", f"{TAG} {denied[0]}: tell Hayden, who can run it in his own terminal."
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
