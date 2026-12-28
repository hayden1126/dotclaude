"""Real Claude Code sessions with scripted replies, for the Tray's live cases (live.py).

A World is a temp HOME with its own state dir, a tmux server of its own, lanes repos with the Tray
on, and the Tray plugin as setup.sh installs it (~/.claude/skills/tray), all ended and removed by
close(). A Session is one `claude` in a lane of it, talking to a Script: a local stand-in for the
Messages API that plays queued replies and keeps every request, so a case reads what Claude was
really sent. Nothing leaves the machine and nothing is billed.

The plugin runs as it ships but for two files: hooks/timing.ts has shorter waits, and
scripts/tray-store is a shim that calls the real store with shorter waits, logs each call, and
fails or hangs on demand. Needs tmux and a real `claude`, so the Bash sandbox turned off."""
import contextlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
TRAY = REPO / "skills" / "tray"
LANE = REPO / "skills" / "lanes" / "scripts" / "lane"
for scripts in (TRAY / "scripts", LANE.parent):
    sys.path.insert(0, str(scripts))
import lanelib  # noqa: E402  (on sys.path from the lines above)
import traystore  # noqa: E402

KEY = "sk-ant-api03-dummy-" + "0" * 40  # approved in the temp HOME; no server ever checks it
TOOL = "mcp__tray__tray"


def no_real_state():
    """While the cases run, this process has no state dir: a World hands its own to what it starts,
    and a slip in here fails instead of writing to the real one."""
    return mock.patch.dict(os.environ, XDG_STATE_HOME="/dev/null/none")


TIMING = """export const SETTLE = 6_000
export const IDLE_GRACE = 5_000
export const TELL_AGAIN = [3_000, 3_000, 3_000]
export const STORE_AGAIN = 3_000
export const BELL_AGAIN = [1_000, 5_000, 30_000]
export const BELL_STEADY = 60_000
export const PANE_AGAIN = [0, 2_000, 2_000, 2_000]
export const PANE_STEADY = 60_000
export const CALL_LIMIT = 3_000
"""

# {python}: macOS's /usr/bin/python3 is 3.9, too old for the store.
SHIM = """#!{python} -I
import io, json, os, sys, time
from pathlib import Path
sys.path.insert(0, {scripts!r})
import traystore
ctl = Path(os.environ["TRAY_TEST_CTL"])
command, action = sys.argv[1], ""
if command == "op":
    raw = sys.stdin.buffer.read()
    action = json.loads(raw).get("action")
    sys.stdin = io.TextIOWrapper(io.BytesIO(raw))
with open(ctl / "calls.log", "a") as f:
    f.write(json.dumps({{"t": time.monotonic(), "pid": os.getpid(), "command": command,
                        "action": action}}) + "\\n")
if (ctl / "fail").exists() and command == "op" or (ctl / "noack").exists() and action == "confirm":
    sys.exit("the test made this call fail")
if (ctl / "hang").exists() and command == "op":
    time.sleep(60)
if (ctl / "again").exists():
    traystore.AGAIN = float((ctl / "again").read_text())
code = traystore.main(sys.argv[1:])
if (ctl / "slow").exists() and action == "confirm":
    time.sleep(2)  # the store has taken it, and the plugin doesn't know yet
sys.exit(code)
"""


# ---- scripted replies --------------------------------------------------------------------------
def text_of(content) -> str:
    """A message's content as one text, tool calls and results included."""
    if isinstance(content, str):
        return content
    out = []
    for block in content or []:
        if block.get("type") == "text":
            out.append(block["text"])
        elif block.get("type") == "tool_result":
            out.append("[tool_result%s] %s" % (" ERROR" if block.get("is_error") else "",
                                               text_of(block.get("content"))))
        elif block.get("type") == "tool_use":
            out.append("[tool_use %s] %s" % (block["name"], json.dumps(block["input"])[:300]))
    return "\n".join(out)


def say(text: str, seconds: float = 0) -> tuple:
    """A reply's text block, streamed word by word over that long."""
    return "text", text, seconds


def call(**fields) -> tuple:
    """A reply's call of the tray tool."""
    return "tool", TOOL, fields


def bash(seconds: float) -> tuple:
    return "tool", "Bash", {"command": f"sleep {seconds}", "description": "wait"}


def hold(seconds: float) -> tuple:
    """First in a reply: nothing of it is sent for so long."""
    return "hold", seconds


REFUSE = "refuse"  # as a whole reply: an API error that no retry gets past


class Request:
    """One request Claude Code made: everything in it as text, and when its reply was out."""

    def __init__(self, body: dict):
        messages = body.get("messages", [])
        self.body = body
        self.text = "\n".join(f"<{m['role']}> {text_of(m['content'])}" for m in messages)
        self.tools = [t.get("name") for t in body.get("tools", [])]
        self.reply, self.done = None, False

    @property
    def last_prompt(self) -> str:
        return self.text.rsplit("<user> ", 1)[-1]


class Script:
    """The stand-in API. Requests of the main conversation are in `main`, a subagent's (its prompt
    says SUBAGENT-TASK) in `agent`, and the rest (titles, summaries, headless runs) in `side`. The
    first two play their queues of replies, then "ok-default" for ever."""

    def __init__(self):
        self.replies, self.agent_replies = [], []
        self.main, self.agent, self.side = [], [], []
        self.tokens = 10  # what each reply says the conversation holds
        self.lock = threading.Lock()
        script = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_HEAD(self):
                self.send_response(200)
                self.send_header("content-length", "0")
                self.end_headers()

            def do_GET(self):
                self.send_json({"data": []})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0))
                                  or b"{}")
                if "count_tokens" in self.path:
                    self.send_json({"input_tokens": script.tokens})
                elif "/v1/messages" not in self.path:
                    self.send_json({})
                else:
                    with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                        script.answer(self, body)

            def send_json(self, reply: dict, code: int = 200):
                raw = json.dumps(reply).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, handler, body: dict):
        request = Request(body)
        with self.lock:
            if "AskUserQuestion" in request.tools:  # only the main conversation is offered it
                kept, queue = self.main, self.replies
            elif "SUBAGENT-TASK" in request.text:
                kept, queue = self.agent, self.agent_replies
            else:
                kept, queue = self.side, []
            request.reply = queue.pop(0) if queue else [say("ok-default")]
            kept.append(request)
        usage = {"input_tokens": self.tokens, "output_tokens": 5}
        if not body.get("stream"):
            handler.send_json({"id": "msg_x", "type": "message", "role": "assistant",
                               "model": body.get("model"), "stop_reason": "end_turn",
                               "stop_sequence": None, "usage": usage,
                               "content": [{"type": "text", "text": "ok"}]})
        elif request.reply == REFUSE:
            handler.send_json({"type": "error", "error": {"type": "invalid_request_error",
                                                          "message": "scripted failure"}}, 400)
        else:
            self.stream(handler, body, request.reply, usage)
        request.done = True

    def stream(self, handler, body: dict, reply: list, usage: dict):
        if reply[0][0] == "hold":
            time.sleep(reply[0][1])
            reply = reply[1:]
        handler.send_response(200)
        handler.send_header("content-type", "text/event-stream")
        handler.send_header("connection", "close")
        handler.end_headers()
        handler.close_connection = True

        def event(name, **data):
            handler.wfile.write(
                f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n".encode())
            handler.wfile.flush()

        event("message_start", message={
            "id": f"msg_{time.monotonic_ns()}", "type": "message", "role": "assistant",
            "model": body.get("model"), "content": [], "stop_reason": None,
            "stop_sequence": None, "usage": usage})
        stop = "end_turn"
        for i, block in enumerate(reply):
            if block[0] == "text":
                _, text, seconds = block
                event("content_block_start", index=i, content_block={"type": "text", "text": ""})
                words = text.split(" ")
                for word in words:
                    event("content_block_delta", index=i,
                          delta={"type": "text_delta", "text": word + " "})
                    time.sleep(seconds / len(words))
            else:
                _, name, fields = block
                stop = "tool_use"
                event("content_block_start", index=i, content_block={
                    "type": "tool_use", "id": f"toolu_{time.monotonic_ns()}", "name": name,
                    "input": {}})
                event("content_block_delta", index=i,
                      delta={"type": "input_json_delta", "partial_json": json.dumps(fields)})
            event("content_block_stop", index=i)
        event("message_delta", delta={"stop_reason": stop, "stop_sequence": None}, usage=usage)
        event("message_stop")


# ---- the temp home, its repos and its tmux server ------------------------------------------------
def wait(check, seconds: float, what: str, details=lambda: ""):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := check():
            return found
        time.sleep(0.1)
    raise TimeoutError(f"{what}: not seen in {seconds}s\n{details()}")


class World:
    def __init__(self):
        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix="tray-", dir="/tmp")))
        self.home = self.root / "home"
        self.state = self.home / ".local" / "state"
        self.sessions = []
        self.pane_env = {}  # what tmux gives a pane beside the command's own
        for d in (self.home / ".claude" / "skills", self.state, self.home / ".local" / "bin"):
            d.mkdir(parents=True)
        self.env = {
            "HOME": str(self.home), "XDG_STATE_HOME": str(self.state),
            "PATH": f"{self.home}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
            "TERM": "xterm-256color", "LANG": "C.UTF-8", "SHELL": "/bin/bash", "USER": "tester",
            "TMUX_TMPDIR": str(self.root), "ANTHROPIC_API_KEY": KEY, "DISABLE_AUTOUPDATER": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        claude = shutil.which("claude")
        if claude is None:
            raise RuntimeError("claude is not on PATH")
        (self.home / ".local/bin/claude").symlink_to(os.path.realpath(claude))
        self.trusted = {}
        self.write_settings()
        self.install()

    def write_settings(self, **more):
        settings = {
            "permissions": {"defaultMode": "default",
                            "allow": ["Bash(sleep *)", "Bash(cd *)", "Bash(pass-respawn *)", "Agent"],
                            "deny": ["Edit(~/.local/state/dotclaude/verified/**)"]},
            # A managed settings file on the machine may turn the sandbox on here too, where this one sees
            # no process but its own.
            "sandbox": {"excludedCommands": ["pass-respawn *"],
                        "filesystem": {"denyWrite": ["~/.local/bin",
                                                     "~/.local/state/dotclaude/verified"]}}}
        (self.home / ".claude/settings.json").write_text(json.dumps({**settings, **more}))

    def install(self):
        """The plugin, with this file's waits and shim in place of its own."""
        plugin = self.home / ".claude/skills/tray"
        shutil.copytree(TRAY, plugin, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        shipped = (TRAY / "hooks/timing.ts").read_text()
        names = lambda text: re.findall(r"^export const (\w+)", text, re.M)
        if names(shipped) != names(TIMING):
            raise RuntimeError("rig.py's TIMING doesn't name what hooks/timing.ts does")
        (plugin / "hooks/timing.ts").write_text(TIMING)
        shim = plugin / "scripts/tray-store"
        shim.write_text(SHIM.format(python=sys.executable, scripts=str(TRAY / "scripts")))
        shim.chmod(0o755)
        # The pane as it ships, from this checkout: it finds the lanes code beside itself.
        (plugin / "scripts/tray-pane").unlink()
        (plugin / "scripts/tray-pane").symlink_to(TRAY / "scripts/tray-pane")

    def git(self, *args, cwd):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True,
                              capture_output=True, text=True).stdout

    def lane_cli(self, *args, cwd, **env):
        """The `lane` CLI from this checkout, as a bare command runs it."""
        return subprocess.run([sys.executable, str(LANE), *args], cwd=cwd,
                              env={**self.env, **env}, capture_output=True, text=True, timeout=120)

    def repo(self, name: str = "proj", tray: bool = True) -> Path:
        """A lanes repo with an origin, its main checkout and, unless told not to, the Tray on."""
        main, origin = self.root / name, self.root / f"{name}.git"
        self.git("init", "-q", "--bare", "-b", "main", str(origin), cwd=self.root)
        self.git("clone", "-q", str(origin), str(main), cwd=self.root)
        self.git("symbolic-ref", "HEAD", "refs/heads/main", cwd=main)
        (main / "README.md").write_text("hello\n")
        self.git("add", "README.md", cwd=main)
        self.git("commit", "-q", "-m", "first", cwd=main)
        self.git("push", "-q", "origin", "main", cwd=main)
        (main / ".git/info/exclude").write_text("/.lane/\n")  # as `lane new` leaves it
        made = self.lane_cli("init", "--root", str(self.root / f"{name}-lanes"), "--cap", "9",
                             *(["--tray"] if tray else []), cwd=main)
        if made.returncode:
            raise RuntimeError(f"lane init: {made.stdout}{made.stderr}")
        return main

    def lane(self, main: Path, lane_id: str) -> Path:
        """A registered lane of the repo, written directly: `lane new` asks a real GitHub."""
        path = self.root / f"{main.name}-lanes" / lane_id
        if not path.exists():
            self.git("worktree", "add", "-q", "-b", lane_id, str(path), "main", cwd=main)
            record = lanelib.Repo(str(main), str(main / ".git"))
            lanelib.write_json(record.lane_json(lane_id), {
                "id": lane_id, "branch": lane_id, "path": str(path), "claims": [], "sessions": [],
                "created": lanelib.now_iso()})
        return path

    def trust(self, folder: Path):
        """Before any session starts: no dialog, no onboarding, the dummy key approved."""
        self.trusted[str(folder)] = {"hasTrustDialogAccepted": True,
                                     "hasCompletedProjectOnboarding": True}
        path = self.home / ".claude.json"
        config = json.loads(path.read_text()) if path.exists() else {
            "hasCompletedOnboarding": True, "theme": "dark", "numStartups": 5,
            "customApiKeyResponses": {"approved": [KEY[-20:]], "rejected": []}}
        config.setdefault("projects", {}).update(self.trusted)
        path.write_text(json.dumps(config))

    def session(self, lane: str = "lane-a", main: Path | None = None) -> "Session":
        """A session, not started yet, in a lane of the repo (`lead`: its main checkout)."""
        main = main or (self.root / "proj" if (self.root / "proj").exists() else self.repo())
        session = Session(self, main, lane)
        self.sessions.append(session)
        return session

    def ready_to_pass(self, session: "Session"):
        """What pass-respawn needs: it and handoff-check on PATH, the hook that records each stop,
        and the stand-in API for the `claude` it starts. Session.hand_off writes the record."""
        for script in ("pass/scripts/pass-respawn", "handoff/scripts/handoff-check"):
            (self.home / ".local/bin" / Path(script).name).symlink_to(REPO / "skills" / script)
        self.write_settings(hooks={"Stop": [{"hooks": [
            {"type": "command", "command": f"bash {REPO}/hooks/stop-ring.sh"}]}]})
        self.pane_env.update(session.env)

    def tmux(self, *args, check: bool = False) -> str:
        for _ in range(2):
            p = subprocess.run(["tmux", "-L", "tray-test", "-f", "/dev/null", *args], env=self.env,
                               cwd=self.root, capture_output=True, text=True, timeout=20)
            if "server exited unexpectedly" not in p.stderr:  # as it starts, about once in 60 worlds
                break
        if check and p.returncode:
            raise RuntimeError(f"tmux {args}: {p.stderr}")
        return p.stdout.rstrip("\n")

    def terminal(self, session: "Session") -> "Terminal":
        """The terminal he sits at, on this session's tab, with claude.conf's Ctrl-F."""
        keys = [line for line in (REPO / "tmux/claude.conf").read_text().splitlines() if line.startswith("bind -n C-f ")]
        (self.root / "keys.conf").write_text("\n".join(keys) + "\n")
        self.tmux("source-file", str(self.root / "keys.conf"), check=True)
        self.tmux("set", "-g", "mouse", "on")
        return Terminal(self, session.pane)

    def close(self):
        self.tmux("-L", "tray-term", "kill-server")
        self.tmux("kill-server")
        for session in self.sessions:
            session.script.server.shutdown()
            session.script.server.server_close()
        end = time.monotonic() + 5  # what the sessions started writes here until it has ended
        while self.root.exists() and time.monotonic() < end:
            shutil.rmtree(self.root, ignore_errors=True)
            time.sleep(0.2)


class Terminal:
    """A client of the World's tmux, in a pane of a second server: only a terminal shows a popup."""

    def __init__(self, world: World, pane: str):
        self.world = world
        self.tmux("new-session", "-d", "-s", "o", "-x", "188", "-y", "47",
                  f"env -u TMUX -u TMUX_PANE tmux -L tray-test attach -t '{pane}'")
        self.tmux("set-option", "-g", "status", "off")

    def tmux(self, *args) -> str:
        return self.world.tmux("-L", "tray-term", *args)  # the last -L counts

    def screen(self) -> str:
        return self.tmux("capture-pane", "-p", "-t", "o")

    def press(self, *keys: str, gap: float = 0.5):
        for key in keys:
            time.sleep(gap)
            self.tmux("send-keys", "-t", "o", key)

    def paste(self, text: str):
        time.sleep(0.5)
        self.tmux("send-keys", "-t", "o", "-l", f"\x1b[200~{text}\x1b[201~")

    def shows(self, text: str, is_there: bool = True, seconds: float = 10):
        wait(lambda: (text in self.screen()) == is_there, seconds,
             f"{text!r} {'on' if is_there else 'gone from'} his terminal", self.screen)

    def click(self, text: str):
        """The first place from the left with this text."""
        time.sleep(0.6)
        x, y = min((row.index(text) + 1, y) for y, row in enumerate(self.screen().splitlines()) if text in row)
        self.tmux("send-keys", "-t", "o", "-l", f"\x1b[<0;{x + 1};{y + 1}M\x1b[<0;{x + 1};{y + 1}m")

    def open_guide(self):
        """From the whole Tray in the window, by the button in the guide's row."""
        self.click(" window ")
        self.shows(" done  ━")  # over the list of its steps


# ---- one session, and what Hayden does ------------------------------------------------------------
class Session:
    def __init__(self, world: World, main: Path, lane: str):
        self.world, self.main_checkout, self.lane = world, main, lane
        self.work = main if lane == "lead" else world.lane(main, lane)
        world.trust(self.work)
        self.key = lanelib.Repo(str(main), str(main / ".git")).key
        self.script = Script()
        self.ctl = Path(tempfile.mkdtemp(prefix="ctl-", dir=world.root))
        self.pane = None

    @property
    def env(self) -> dict[str, str]:
        return {"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{self.script.port}",
                "TRAY_TEST_CTL": str(self.ctl)}

    # ---- the terminal
    def command(self, *extra: str) -> list[str]:
        return ["env", *(f"{k}={v}" for k, v in self.env.items()),
                str(self.world.home / ".local/bin/claude"), "--model", "claude-opus-5-6", *extra]

    def start(self, *extra: str) -> "Session":
        """A new window for it, then its input box."""
        self.pane = self.world.tmux(
            "new-session", "-d", "-x", "160", "-y", "45", "-c", str(self.work), "-P", "-F",
            "#{pane_id}", *self.command(*extra), check=True)
        self.world.tmux("set", "-g", "remain-on-exit", "on")
        for name, value in self.world.pane_env.items():
            self.world.tmux("set-environment", "-g", name, value)
        return self.ready()

    def beside(self) -> None:
        """A second `claude` in the same folder, in a pane of its own: the one typed to now."""
        self.pane = self.world.tmux("split-window", "-h", "-c", str(self.work), "-P", "-F",
                                    "#{pane_id}", "-t", self.pane, *self.command(), check=True)
        self.ready()

    def ready(self) -> "Session":
        quiet, end = 0, time.monotonic() + 40
        while quiet < 10:
            if time.monotonic() > end:
                raise TimeoutError(f"no input box:\n{self.screen()[-800:]}")
            screen = self.screen()
            if "Make auto mode your default" in screen:
                self.press("Escape")
                quiet = 0
                time.sleep(0.5)
            at_prompt = re.search(r"^❯\s*$", screen, re.M) and "enter to confirm" not in screen
            quiet = quiet + 1 if at_prompt else 0
            time.sleep(0.1)
        return self

    def screen(self) -> str:
        return self.world.tmux("capture-pane", "-p", "-t", self.pane)

    def press(self, *keys: str):
        self.world.tmux("send-keys", "-t", self.pane, *keys)

    def type(self, text: str, enter: bool = True):
        self.world.tmux("send-keys", "-t", self.pane, "-l", text)
        time.sleep(0.4)
        if enter:
            self.press("Enter")

    def hand_off(self):
        """The lane's record, as a handoff in this session writes it."""
        record = self.work / ".lane/STATUS.md"
        record.parent.mkdir(exist_ok=True)
        record.write_text("# LANE\n\n## State\n- Working.\n\n## Next\n- Go on.\n")

    def kill(self):
        """Claude dies at once; its pane stays."""
        os.kill(self.pid, 9)
        time.sleep(1.2)

    @property
    def pid(self) -> int:
        return int(self.world.tmux("display", "-p", "-t", self.pane, "#{pane_pid}"))

    def restart(self, *prompt: str) -> int:
        """A new `claude` in the pane. Returns how many requests came before it."""
        before = len(self.script.main)
        self.world.tmux("respawn-pane", "-k", "-t", self.pane, "-c", str(self.work),
                        *self.command(*prompt))
        return before

    # ---- what Claude was sent
    @property
    def requests(self) -> list[Request]:
        return self.script.main

    def wait(self, check, seconds: float, what: str):
        def details():
            screen = "\n".join(l for l in self.screen().splitlines() if l.strip()) if self.pane else ""
            return f"--screen--\n{screen[-1500:]}"
        return wait(check, seconds, what, details)

    def seen(self, text: str) -> int | None:
        """The first request that holds the text, counted from 1."""
        return next((i for i, r in enumerate(self.requests, 1) if text in r.text), None)

    def hears(self, text: str, seconds: float = 12) -> int:
        at = self.wait(lambda: self.seen(text), seconds, f"{text!r} in a request")
        self.settle()
        return at

    def count(self, text: str) -> int:
        """How often a request holds the text, at most: a conversation repeats what came before."""
        return max([r.text.count(text) for r in self.requests] or [0])

    def settle(self):
        """The reply under way is out, and the turn has ended."""
        self.wait(lambda: self.requests[-1].done, 25, "the reply")
        time.sleep(1.5)

    def play(self, prompt: str, *replies) -> list[Request]:
        """Type a prompt, play these replies, and wait until all are out. Returns the requests."""
        before = len(self.requests)
        self.script.replies = list(replies) or [[say(f"OK-{prompt}")]]
        n = len(self.script.replies)
        self.type(prompt)
        self.wait(lambda: len(self.requests) >= before + n and self.requests[-1].done, 30,
                  f"the reply to {prompt!r}")
        time.sleep(0.8)
        return self.requests[before:]

    def begin(self, prompt: str, *replies) -> int:
        """Type a prompt whose turn goes on, and return once its first request is there."""
        before = len(self.requests)
        self.script.replies = list(replies)
        self.type(prompt)
        self.wait(lambda: len(self.requests) > before, 12, f"the request for {prompt!r}")
        time.sleep(1.2)
        return before

    # ---- the store
    def calls(self, command: str, action: str = "") -> list[dict]:
        try:
            lines = (self.ctl / "calls.log").read_text().splitlines()
        except OSError:
            return []
        return [c for c in map(json.loads, lines) if (c["command"], c["action"]) == (command, action)]

    @property
    def tray(self) -> str | None:
        """The pane of the Tray beside it."""
        rows = self.world.tmux("list-panes", "-a", "-F", "#{pane_id} #{@tray_of}").splitlines()
        return next((r.split()[0] for r in rows if r.split()[1:] == [self.pane]), None)

    def shows(self, shown: str, seconds: float = 15) -> str:
        """Wait until he can see that much of its Tray (traystore.SHOWN). Returns the Tray's pane."""
        self.wait(lambda: self.tray and self.sql("select shown from pane where scope=?", self.scope)
                  == [(shown,)], seconds, f"a Tray that is {shown}")
        time.sleep(0.6)  # the bell has told the plugin too
        return self.tray

    @property
    def stopped(self) -> str:
        """What the store has of how the session stopped (traystore.STOPPED)."""
        return self.sql("select stopped from reader where scope=?", self.scope)[0][0]

    def reads(self) -> "Session":
        """Wait until this session reads for its lane."""
        self.wait(lambda: self.sql("select 1 from reader where scope=?", self.scope), 15,
                  "the lane's reader")
        return self

    def settled(self) -> "Session":
        """Started, a first turn over, and the look past too that the plugin takes SETTLE after its
        start: from here every store call has a cause in the case."""
        end = time.monotonic()  # reads() is over, so the plugin has started
        self.play("hello")
        time.sleep(max(0, end + 6.5 - time.monotonic()))
        return self

    @property
    def scope(self) -> str:
        return f"{self.key}/{'main' if self.lane == 'lead' else self.lane}"

    @property
    def at(self) -> traystore.At:
        repo = lanelib.Repo(str(self.main_checkout), str(self.main_checkout / ".git"))
        config = self.world.state / "dotclaude/lanes" / f"{self.main_checkout.name}-{repo.key}.toml"
        return traystore.At(self.scope, str(config), repo.common_dir)

    @property
    def db(self) -> Path:
        return self.world.state / "dotclaude/tray/tray.db"

    @contextlib.contextmanager
    def store(self):
        self.db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        d = traystore.connect(str(self.db))
        try:
            yield d
        finally:
            d.close()

    def sql(self, query: str, *args) -> list[tuple]:
        if not self.db.exists():
            return []
        with contextlib.closing(sqlite3.connect(self.db, timeout=10)) as d, d:
            return d.execute(query, args).fetchall()

    def file(self, lane: str | None = None, **item) -> int:
        """An item of the lane (this session's by default), as its session would file it."""
        at = self.at._replace(scope=f"{self.key}/{lane}") if lane else self.at
        with self.store() as d, traystore.transaction(d):
            return traystore.add(d, at, traystore.checked({"action": "add", **item}))["id"]

    def he(self, do: str, item: int, text: str | None = None) -> dict:
        """Hayden acts on an item as it now reads."""
        with self.store() as d:
            rev = d.execute("select rev from item where id=?", (item,)).fetchone()[0]
            return traystore.hayden(d, self.key, {"do": do, "id": item, "rev": rev, "text": text})

    def state(self, item: int) -> str:
        return self.sql("select state from item where id=?", item)[0][0]

    def untold(self) -> int:
        """Items of this lane with something it wasn't told yet."""
        with self.store() as d:
            return len(traystore.waits_for(d, self.scope))

    def finished(self, item: int) -> bool:
        """Whether a turn ended on everything the lane was told about the item."""
        return self.sql("select told=done from follow where item=?", item) == [(1,)]
