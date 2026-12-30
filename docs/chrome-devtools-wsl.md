# chrome-devtools-mcp on WSL2

The `chrome-devtools-mcp` plugin ships a server that launches its own Chrome
through Puppeteer. On WSL2 that default fails (`Protocol error ... Target
closed`): there is no Linux Chrome for it to launch, the bundled one will not
start without `--no-sandbox`, and reaching across to Windows Chrome needs
network plumbing. The fix is a machine-local config file that points the
plugin's own server at a Chrome that works. It is opt-in: `setup.sh` does not
apply it, and users who are not on WSL2 need none of this.

Two strategies. **A is the recommended default.** B is a switch for when you
need your real, logged-in Windows browser. Separately, `chrome-bg` runs Windows
Chrome behind all your windows for headed puppeteer probes (see
[Background Windows Chrome for probes](#background-windows-chrome-for-probes-chrome-bg)), and
`chrome-time` uses it to time one action in two builds from their traces (see
[Timed runs](#timed-runs-chrome-time)).

## Strategy A (default): native Linux Chrome, headless, autonomous

Claude drives a Chrome that lives entirely inside WSL. Nothing crosses the
WSL/Windows boundary, so it is the most reliable option and needs zero
pre-launch steps.

**Quick setup:** from a normal terminal (not inside a Claude Code session), run
the opt-in installer at the repo root:

```bash
./setup-chrome-wsl.sh
```

It is idempotent, refuses to run off WSL or with a plugin older than 1.11.0,
and performs the steps below. Restart Claude Code afterward so new sessions
start the server with the new config. The rest of this section explains what it
does.

**Install a Linux Chrome:** Chrome for Testing under `~/chrome`, via
`npx @puppeteer/browsers install chrome@stable --path ~/chrome` (no sudo). Add a
stable symlink `~/chrome/current` pointing at the versioned binary so the config
survives version bumps.

**Configure the plugin's server:** from 1.11.0 the server reads a JSON config
file whose keys are its CLI options in camelCase. The plugin starts it with no
flags, so the file is the only way to pass any. The script writes
`~/.config/cd4a/config.json`:

```json
{
  "executablePath": "/home/<you>/chrome/current",
  "headless": true,
  "chromeArg": ["--no-sandbox", "--disable-dev-shm-usage"]
}
```

It merges these keys into an existing file and keeps the others, though it
resets `headless` and replaces the whole `chromeArg` list, so a Chrome flag you
added by hand goes on a re-run. It drops `channel`, `browserUrl`, `wsEndpoint`
and `autoConnect`, which the server refuses beside `executablePath`, and
`wsHeaders`, which needs `wsEndpoint`. It drops the short aliases too: `u` and
`w`, and `e`, which would override the new `executablePath`.

The server takes the environment Claude Code starts with. When that holds
an absolute `XDG_CONFIG_HOME`, the server reads `$XDG_CONFIG_HOME/cd4a/config.json`
and never `~/.config/cd4a`, the path the agents' write deny (below) covers. So keep
`XDG_CONFIG_HOME` unset where you start Claude Code; the script refuses a custom
one in its own shell, but can't see Claude Code's. A session started with its
own `XDG_CONFIG_HOME` (the autopass test sessions) finds no config and has no
working chrome-devtools tools. The server also checks
`$PLUGIN_DATA/cd4a.config.json` first. Claude Code sets `CLAUDE_PLUGIN_DATA`,
not `PLUGIN_DATA`, so that path applies only if your own environment sets
`PLUGIN_DATA`.

**Keep agents out of it:** the server runs outside the sandbox, so whoever
writes `executablePath`, or the Chrome it names, picks a binary that runs
unsandboxed at every session start, and Chrome's profile shapes what that
binary loads. `settings.json` denies `Edit(~/.config/cd4a/**)`,
`Edit(~/chrome/**)` and `Edit(~/.cache/chrome-devtools-mcp/**)`, which binds
sandboxed Bash and the file tools alike (live once `./setup.sh` installs it;
the script warns otherwise). Edit the file from your own terminal.

**The old override goes:** the script used to register a user-scoped MCP server
named `chrome-devtools` in `~/.claude.json`, on the belief that user scope
outranks the plugin. It doesn't: the plugin namespaces its server, so every
session ran both (about 150 MB each). The script now runs
`claude mcp remove chrome-devtools -s user` to clear it.

**Verify:** in a new session, `/mcp` lists one chrome-devtools server, the
plugin's, and `claude mcp get chrome-devtools` finds no user entry. A
`navigate_page` plus `take_screenshot` should work with no manual setup.

**Logins:** the profile is persistent (`~/.cache/chrome-devtools-mcp/...`), so a
site you log into once stays logged in. To log in visibly, set `"headless":
false` in the config file for a session (WSLg renders the window); the script
sets it back. This browser is separate from your
Windows Chrome; none of your Windows logins or extensions carry over.

**Updating Chrome:** re-run the puppeteer install, then re-point the symlink:

```bash
npx @puppeteer/browsers install chrome@stable --path ~/chrome
ln -sfn "$(ls -d ~/chrome/chrome/linux-*/chrome-linux64/chrome | sort -V | tail -1)" ~/chrome/current
```

Prefer an auto-updating system Chrome instead? Install it once with sudo
(`google-chrome-stable`, path `/usr/bin/google-chrome`) and change
`executablePath` in the config file to that path. Re-running the script sets it
back to `~/chrome/current`.

**The MCP version** follows the plugin: updating the plugin updates the server.
The config file survives updates, but a release could rename its keys. If tools
break after an update, compare the file with the plugin's
`docs/configuration.md`.

**Restored tabs:** the persistent profile reopens its last session on launch and
gains a tab each time Chrome exits uncleanly. The server enables Network on every tab
for `list_pages`, so a few dozen dead tabs time it out (`Network.enable timed
out`). `setup-chrome-wsl.sh` clears `Default/Sessions` in the profile, which
drops the tabs and keeps logins; re-run it if the error comes back.

## Strategy B (switch): attach to your real Windows Chrome

Use this when a task needs your logged-in Windows session or you want to watch
the browser. This is simplest when your `.wslconfig` sets
`networkingMode=mirrored` (check: `grep networkingMode /mnt/c/Users/<you>/.wslconfig`),
so `localhost:9222` in WSL reaches Windows directly with no `netsh` port-proxy.
Without mirrored networking you would need port forwarding.

**Step 1: launch Windows Chrome with a debug port.** Run `chrome-debug.ps1`
(repo root) from Windows PowerShell. It opens Chrome on a dedicated debug
profile so it does not collide with your normal windows:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File \\wsl.localhost\Ubuntu\home\<user>\dotclaude\chrome-debug.ps1
```

Make a desktop shortcut to that for one-click launching. To use your *real*
profile (real logins) instead of the debug one, fully quit Chrome first, then
pass `-UserDataDir "$env:LocalAppData\Google\Chrome\User Data"`. Chrome refuses
a debug port on a profile that is already running.

**Step 2: point the MCP at it.** From your own terminal, replace the config file
(`browserUrl` and `executablePath` can't be set together):

```bash
mkdir -p ~/.config/cd4a
printf '{"browserUrl": "http://localhost:9222"}\n' > ~/.config/cd4a/config.json
```

Restart Claude Code. The MCP now attaches to the running Windows Chrome. It
fails if that Chrome is not up, since it attaches and cannot start the browser.

**Revert to A:** re-run `./setup-chrome-wsl.sh`.

## Background Windows Chrome for probes (chrome-bg)

Strategies A and B serve the MCP. `bin/chrome-bg` serves a headed puppeteer
probe or fixture of your own. A Chrome window opened from WSL normally comes to
the front and keeps the foreground, so your keystrokes land in it. chrome-bg
runs Windows Chrome so that its window never takes the foreground and never
shows on top: it sits behind all your windows, a normal window you can still
switch to, and a page covered by other windows keeps rendering.

**Requirements:**

- WSL2 with mirrored networking (see Strategy B): the fixture reaches Chrome at
  `http://127.0.0.1:<port>` on the Windows side.
- Run `chrome-bg` and the fixture with the sandbox off. `powershell.exe` and
  Chrome's port are unreachable inside it, and chrome-bg refuses to start there
  (exit 2).
- Serve the pages under test over http from WSL, sandbox-off as well (the
  sandbox has its own network namespace). Windows Chrome can't read
  `file:///home/...`, while `http://localhost:<port>` served from WSL works.

**The fixture:** connect when chrome-bg handed you a URL, launch otherwise, and
drive the page chrome-bg already placed:

```js
const browser = process.env.CHROME_BG_URL
  ? await puppeteer.connect({ browserURL: process.env.CHROME_BG_URL, defaultViewport: null })
  : await puppeteer.launch({ headless: false });
const page = (await browser.pages())[0];
```

Page 0 is the window chrome-bg opened in the background and sank to the bottom.
A fresh `newPage()` opens a foreground tab, which activates its window. The
WMI launch below kept that from raising anything in the probes, but page 0
doesn't depend on it. `defaultViewport: null` lets the page take the window's
size (`--size`) rather than puppeteer's 800x600. Calling `browser.close()` at
the end is fine: chrome-bg treats a Chrome that is already gone as stopped.

**The CLI:**

```
chrome-bg run [--url U] [--size WxH] [--env NAME] -- CMD...
chrome-bg start [--url U] [--size WxH] [--ttl 2h] [--json]
chrome-bg stop <id|url>
chrome-bg stop --gc
chrome-bg ls
chrome-bg check
```

- `run` starts Chrome, runs CMD with the browserURL in `$NAME` (default
  `CHROME_BG_URL`), and stops Chrome when CMD ends. It exits with CMD's code
  (128 plus the signal when CMD dies by one, 127 when CMD can't start). TERM,
  HUP and ctrl-c reach CMD, and Chrome stops after it. `--url` sets the first
  page (default `about:blank`), `--size` the window in DIPs (default
  `1280x900`).
- `start` makes a detached run and prints its browserURL, or
  `{id, url, port, pid}` with `--json`. A holder process owns the run until
  `stop`, `--ttl` (default `2h`; takes `90s`, `30m`, `2h` or `1d`), Chrome
  exiting (a fixture's `browser.close()`), or its last page closing (you
  closing the window), which ends the run 5 to 12 s later. Chrome itself runs
  on with no window, so the holder reads the run's page list every 5 s and
  stops when two reads at least 5 s apart find no page. A fixture that closes
  its last page must open the next one within 5 s. Use `start` when a probe
  spans several commands: `export CHROME_BG_URL=$(chrome-bg start)`.
- `stop <id|url>` stops one run by its id or browserURL, never by a bare port
  (see the cleanup rule below).
- `stop --gc` stops runs whose owner is gone or whose TTL ran out, kills run
  dirs that no record claims once they are 2 minutes old (a younger one may be
  a run still launching), and prunes logs older than 7 days. Every `start` and
  `run` does this first. A run whose record exists but won't read (junk, nested
  too deep, or failing its checks) is left alone, never killed, and keeps its
  logs: fix or remove the record. `stop` fails the same way when an owner ends and leaves its
  record malformed.
- `ls` lists runs: id, port, Chrome pids, owner, age, cwd. A run dir with no
  record shows as `no record`.
- `check` is the live self-test. It opens a window behind yours for about 30 s,
  takes each action a fixture might (`bringToFront` then a `newPage` from a
  loaded page, a default `newPage`, `bringToFront`, maximize and restore,
  `window.open`), then judges the supervisor's log. It passes when every action
  was taken, no run window took the foreground or went on top, none sat above
  another window (except one lift per action that the keeper sank within
  50 ms, printed as a `NOTE`), the keeper never had to fight a window, the
  covered page stayed `visible` and drew frames within 10% of the monitor's
  rate, and nothing was left after stop. Exit 0 is a pass, 1 a fail, 3
  inconclusive. Inconclusive means the window in front at the start was not a
  visible one, so a steal can't be told from Windows handing over a dead
  foreground: put one of your windows in front and rerun.

**How it works:** each run gets an 8-hex id, a fresh profile in its own run
dir, and Chrome on `--remote-debugging-port=0`. Its flags are puppeteer's
launch defaults less `--disable-popup-blocking`, which would let a
gestureless `window.open` put a popup on screen. One supervisor per run,
`chrome-bg.ps1` (Windows PowerShell, found beside `bin/chrome-bg`'s real
path), does the Windows half. The rules, and why:

- **Chrome launches through WMI, never `Start-Process`.** Started by the
  console-attached supervisor, Chrome inherited the console's right to take
  the foreground. On its first `newPage()` it took the foreground from the
  terminal and held it for about 45 s. Launched through WMI
  (`Win32_Process.Create`), it took the foreground in none of 21 actions.
- **The window starts off-screen, in the background.** The first window opens
  over CDP with `background: true`, left of every monitor. The supervisor then
  moves it onto the primary monitor at the bottom of the z-order without
  activating it (`SetWindowPos(HWND_BOTTOM, SWP_NOACTIVATE)`).
- **Each new frame sinks at creation.** Off-screen bounds alone still left the
  first window on top of the screen for 7-9 ms before they applied: too short
  for a 50 ms poll to catch, long enough to see. So the supervisor sinks every
  new run frame to the bottom at `EVENT_OBJECT_CREATE`, while it is still
  hidden.
- **The supervisor writes stdout only in reply.** It takes one JSON command per
  stdin line and answers each with one line; window events go to its log. A
  stray stdout write after its owner died killed the supervisor and left 8
  chrome.exe running. `bin/chrome-bg` also starts it with SIGPIPE ignored and
  in a session of its own: a reply still in flight when the owner is killed
  then can't take the WSL relay down, and a ctrl-c in the terminal can't reach
  it. Only its stdin closing ends it, and it cleans up first. If it exits any
  other way, or reports an incomplete cleanup (exit 3), `bin/chrome-bg` kills
  the run by its dir itself.
- **Cleanup goes by run dir, never by port.** A chrome.exe belongs to a run
  when its command line holds `\chrome-bg\<id>\`. Chrome may relaunch itself
  and its children outlive their parent, so a recorded pid isn't proof, while
  the run dir is unique to the run. A port isn't proof either: 9222
  may be `chrome-debug.ps1` with your real profile, and a start refuses a port
  whose `/json/version` names another browser. When the run's owner (`run`, or
  the `start` holder) exits, cleanly or killed, the supervisor's stdin closes,
  and it kills the run's chrome.exe and deletes the dir.
- **The keeper is a backstop.** While no run window has the foreground, the
  supervisor sinks any run window it sees above another on-screen window, at
  most 20 times per window per second. Under the WMI launch one sequence still
  lifts a window: once its first page has loaded a page of its own (not
  `about:blank`), `bringToFront` followed by a `newPage` put it just under the
  foreground, above your other windows, for about 12 ms until the keeper sank
  it. Neither call alone did, and the lifted window never took the foreground
  or went on top. The keeper stands down while a run window has the
  foreground, so a window you clicked stays up. Once focus leaves it, the
  keeper sinks it to the very bottom (10 ms after an alt-tab away, live), so
  it comes last in the alt-tab order.
- **A covered page still renders.** `--disable-backgrounding-occluded-windows`
  plus `CalculateNativeWinOcclusion` in the disabled features keep the page
  `visible`, at the monitor's frame rate, behind other windows. The flag alone
  sufficed in the probes; the feature entry is a second guard.
- **Run processes run unthrottled.** Windows' power throttling (EcoQoS) slows
  a process it judges to be in the background, and Chrome's flags can't turn
  that off. Throttled, a run ran the same main-thread work 1.3 to 1.7 times
  slower than a person recording in DevTools (2026-12-18, one Windows
  laptop). So when the supervisor tags a run process, it opens a handle,
  checks that the process's start time matches the tag's, and turns
  throttling off for it (`SetProcessInformation`, `ProcessPowerThrottling`,
  log line `THROTTLE-OFF`). With it off, the same run read 0.87 to 1.08 times
  the hand numbers. `gone=1` marks a process that exited before then.
- **Window titles are logged only for run windows.** The log records which
  window holds the foreground and where run windows rank, so your windows show
  up in it, but by class and pid only. A log you share carries none of your
  terminal or session titles.

**Where things live:**

- Records of live runs: `$XDG_STATE_HOME/dotclaude/chrome-bg/<id>.json`
  (default `~/.local/state`), with each `start` holder's log beside them.
- On Windows, under `%TEMP%\chrome-bg\`: the run dir `<id>\` (the profile is in
  `<id>\profile`), deleted at stop, and the supervisor's log `<id>.log`. The
  log outlives the run, for `check` and post-mortems; gc prunes logs after 7
  days.
- One WSL distro per Windows user: gc takes every run dir under
  `%TEMP%\chrome-bg\` that no local record file names, so a second distro
  running chrome-bg would have its runs killed after 2 minutes.

**Keep Bash off the display (`hooks/blank-display.sh`):** in a repo whose
fixtures launch a headed browser, a fixture run from Bash with `DISPLAY` set
opens a WSLg window in front of you. This SessionStart hook takes the display
away from Bash in a repo that opts in:

```bash
git config dotclaude.blankDisplay true      # opt in
git config --unset dotclaude.blankDisplay   # opt out
```

The hook reads the key with `--local`. In a linked worktree that reads the
common dir's config, so every worktree of the repo is covered, including ones
added later. Global and system config never opt a repo in.

Opted in, the hook appends three lines to `CLAUDE_ENV_FILE`, which Claude Code
sources before each Bash command:

```bash
export DISPLAY=
export WAYLAND_DISPLAY=
unset WAYLAND_SOCKET
```

The two vars are set empty rather than unset, since an unset var can fall back
to the default sockets (`/tmp/.X11-unix/X0`, `$XDG_RUNTIME_DIR/wayland-0`). The
hook also tells the model why, and to use `chrome-bg run` sandbox-off for a
visible browser. It is never a settings `env` entry: Claude Code's own image
paste runs `xclip` and `wl-paste` with that env, so paste would break. Errors
go to `$XDG_STATE_HOME/dotclaude/blank-display.log`, and the hook fails open.

## Timed runs (chrome-time)

`bin/chrome-time` does what a person does at the Performance panel: throttle the
CPU, record, take one action, stop, save, read the numbers. It runs the action
in a chrome-bg run, so the window stays behind yours and the profile is a fresh
one, never your own.

- `chrome-time read TRACE...` reads saved traces: DevTools' own saves (gzipped
  under a `.json` name) and chrome-time's. It works in the sandbox.
- `chrome-time ab --spec SPEC --a URL --b URL --out DIR` times two builds in
  paired rounds. It runs sandbox-off, as chrome-bg does, and its pages are
  served from WSL over http, also sandbox-off. Serve A and B on different
  sites (`localhost` and `127.0.0.1`): on one site Chrome may run both in one
  renderer, and one build's tasks would land in the other's numbers. `ab`
  refuses one site: an IP address as Chrome reads it, else a host's last two
  labels (so `a.example.test` and `b.example.test` are one site).

**What `read` measures.** For the input it picks (by default the click whose
dispatch ran longest), all in ms from that input:

| Metric | What it is |
| --- | --- |
| `input` | The main-thread task that holds the input's `EventDispatch` |
| `frameN` | The end of the Nth task after it that runs animation-frame callbacks (default 2: the first places a moving picture, the second moves it), before the drop mark in chrome-time's own traces |
| `window` | The longest main-thread task that starts inside a window after the input (default 0.9 to 4 s) |
| `gap` | The longest stall: a run of frames Chrome drew without the main thread's content (`PipelineReporter` `PRESENTED_PARTIAL` or `DROPPED`), from its first frame to the next frame with that content (`PRESENTED_ALL`). A frame nothing wanted (`NO_UPDATE_DESIRED`) or `--until` ends a run at its own last frame instead. An idle page asks for no frames, so idle time is never a stall. A trace with no frames for the page gives no `gap`, which fails an `ab` round |

It also lists each long task (over `--long`, default 50 ms) with the style,
layout, paint, rAF and timer time inside it, and each frame gap over `--gap`.
`input`, `frameN` and `window` are the measures Sapphire lane lowend read by
hand for #573. On its six hand-recorded traces, `read` gives the same numbers
to the millisecond. `gap` and the lists are chrome-time's own. A trace must run
at least `--until` and the window's end past the input, with no main-thread
task inside the read still running when it stops: otherwise `read` prints a
WARN line under the trace and exits 1 (`--json` gives `short` and `cut`), and
`ab` fails the round.

**A round of `ab`.** One chrome-bg run holds a window for each build. Both
load, get `--storage`'s entries if it is given, are sized to the spec's viewport,
and are throttled for the whole sitting, as DevTools' throttle is. Then:

- each build gets one warm-up round, saved but left out of the numbers;
- `--pairs` pairs follow in ABBA order (default 6);
- a round runs `Tracing.start` with the Performance panel's categories
  (screenshots and JS samples on, as the panel records by default and as the
  hand recordings had them), the spec's `act` steps as real input events, then
  `Tracing.end`. The CPU drops to 1x while Chrome hands the trace over, as
  DevTools does. First a `performance.mark` runs in the page: it waits for
  the main thread to be free, so no task runs across the drop, and it marks
  the drop's time in the trace, where `read` stops (a frame after it is no
  `frameN`). If the mark gets no answer within 30 s, the drop goes ahead
  and the round fails. The round then runs
  `check` and the `reset` steps;
- each trace goes to `DIR/<a|b><n>.json.gz`, with DevTools' `metadata` block
  (`startTime`, `cpuThrottling`), so tools written for DevTools saves read it.

The report (`DIR/report.txt`, `DIR/report.json`, and on stdout) gives each
build's median and range per metric. It also gives the median of the B-A
differences by pair, with an exact two-sided Wilcoxon signed-rank p (on
differences rounded to the microsecond, so float noise can't split a tie), and a
verdict per metric: B FASTER, B SLOWER, NO MEASURABLE DIFFERENCE, or TOO FEW
PAIRS (under 6 pairs, p can't reach 0.05). The claim and the load at the start
and the end come before the table, the spec's rules after it. A round that fails makes the whole
sitting INCONCLUSIVE: no input in its trace, no value for a metric a rule
judges (another metric with no value, say no rAF after the click, leaves only
its own verdict INCONCLUSIVE), a trace that stops before `until` or the
window's end, a drop mark that got no answer or is not on the input's thread, a main-thread task the stop cut off, another count of inputs than the first round's, a `check` that came back false, trace data Chrome dropped, or a step or CDP call
that failed. Exit 0 when every round ran and every rule passed, 1 when a rule
failed, 2 when no sitting ran to its report (a refusal, or a failure before
the rounds), 3 when inconclusive, and 128+n when a stop signal ended it (the
traces so far stay, with no report).

Each metric's verdict is its own test at p < 0.05, with no correction across
the four. With no real difference, each still reads FASTER or SLOWER about 1
time in 32 at 6 pairs, so about 1 sitting in 8 shows at least one. Name the
metric your claim is about in the spec before the run, and read that one; the
others are leads, not findings.

**The spec** (JSON, checked whole before Chrome starts):

```json
{"claim": "B's press task is under 150 ms",
 "viewport": [1920, 945], "dpr": 1,
 "setup": [{"waitFor": "!!document.querySelector('#app')", "timeout": 60000}],
 "act": [{"click": {"selector": "#go"}}, {"wait": 5000}],
 "reset": [{"key": "Escape"}],
 "check": "location.pathname.startsWith('/module')",
 "settle": 15000,
 "read": {"input": "click", "pick": "longest", "window": [900, 4000], "frame": 2},
 "rules": [{"metric": "input", "build": "b", "max": 150, "of": "every"}]}
```

- Steps: `click` takes `{selector}` or `{js}` (an expression giving `{x, y}`),
  with an optional `hover` in ms between the move and the press. `key` takes
  one of Escape, Enter, Tab, Space, the arrows, PageUp, PageDown, Home or End.
  `wait` takes ms. `waitFor` takes a JS expression, polled every 100 ms, with an
  optional `timeout` (default 10000).
- `waitFor` and `check` are read as JS reads truth (`!!(expr)`), so a node or
  an empty array counts as true.
- With several inputs in `act` (two clicks, say), `read.pick` chooses one in
  the first round. Every later round reads the input at that same position
  (by time order), so A and B are compared on the same input even when a fix
  makes it shorter than the others.
- A click's point and a `waitFor` run JS in the page, so in `act` they add
  small tasks to the trace. Put waits for readiness in `setup` and `reset`.
- `settle` is the wait after setup and after each reset (default 15000). A
  heavy round slows the machine for some seconds after it ends: at 3000, a
  140 ms task run right after a 1 s one read up to 1.7 times its hand-recorded
  time, and at 15000 the medians came within 4% (2026-12-19, 6 pairs; a short
  round right after a heavy one was still slow in 2 of 3). Hand traces taken
  about 30 s apart don't see it. Shorter settles trade that for speed: a
  6-pair sitting takes about 10 minutes at 15000.
- A rule's `of` is `every` (each row of that build) or `median`.

**Signing in.** `--storage FILE` takes `{"localStorage": {key: value}}`, mode
600, written by your app's own sign-in step with a test account. chrome-time
writes it into each build's origin through `DOMStorage`, never as page script:
a script's source would land in the trace's source rundown. It then loads the
page again by way of `about:blank`, since a URL with a fragment would otherwise
stay the same document. It never prints the file, and it refuses one that others can
read. Nothing confirms the app took the session: make the spec's `check`
prove you are signed in, or an expired session gives rounds of the
signed-out page.

**What to know when comparing.**

- Take the machine quiet: `lane lock quiet -- chrome-time ab ...`. The report
  gives WSL's load average and Windows' CPU use (where Chrome runs) at the
  start and the end, and warns when the load passes a quarter of the cores or
  Windows' CPU passes 25%. Neither sees what happens between the two
  readings.
- Leave the PC untouched while a sitting runs: no typing, clicking or window
  switching. The window in use is Windows' foreground, which it favours over
  the background Chrome when they compete for CPU. At the end chrome-time asks Windows when its last keyboard or mouse input
  was and warns when it fell within the rounds. Its own input goes through
  CDP, which Windows doesn't count.
- Compare with hand traces recorded the same day. Overnight, the same action
  on the same builds moved 15% in hand traces (A slower, B faster), with the
  page's data. Against same-day hand traces, a sitting at the default settle
  read a 140 ms task at 0.96 to 1.03 times and a 1 s task at 0.82 to 0.89
  times the hand numbers (2026-12-19). The 1 s task reading faster is likely
  DevTools' own cost in a hand recording (unmeasured).
- At 6x the throttle is coarse on short tasks. A click doing a fixed 4 million
  `Math.sqrt` took 24 to 32 ms at 1x and 170 to 285 ms at 6x, the same page
  in both rounds (2026-12-18, 12 cores). Read a difference smaller than the
  spread as no difference.
- The input is real (`Input.dispatchMouseEvent` and `dispatchKeyEvent` go
  through the renderer's input path), but it skips the OS, so latency figures
  stamped by hardware (`EventLatency`) can differ from a person's.
- The window sits behind yours. chrome-bg keeps a covered page rendering at
  the monitor's rate; `chrome-bg check` proves it on your machine.
- chrome-bg turns Windows' power throttling off for every run process. After
  a sitting, chrome-time reads the supervisor's log and warns when a process
  kept it on or got no `THROTTLE-OFF` line: those times may read 1.3 to 1.7
  times slow.

## Troubleshooting

- `Target closed` / browser dies immediately: the config file is missing or
  unread (the plugin is older than 1.11.0), `--no-sandbox` is missing from
  `chromeArg`, or `executablePath` points at a stale version path (check
  `ls -l ~/chrome/current`).
- The tools fail under Strategy B: the Windows Chrome is not running with
  `--remote-debugging-port=9222`, or `curl localhost:9222/json/version` from
  WSL returns nothing (mirrored networking not active).
- Two chrome-devtools servers in `/mcp`: the old user-scoped override is still
  there. Re-run the script, or `claude mcp remove chrome-devtools -s user`.
- No chrome-devtools tools at all, or `/mcp` shows the server failed: the config
  file is invalid JSON or sets two options the server refuses together
  (`mutually exclusive`, `Implications failed`), and the server exits at start.
  Fix the file or re-run the script.
- What the server reads: `cat ~/.config/cd4a/config.json`.
