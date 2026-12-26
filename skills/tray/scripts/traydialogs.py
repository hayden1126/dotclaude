"""Which lanes have stopped on a dialog that Hayden answers in their own tab, for the lead's Tray.

Claude Code says so itself, in the file it keeps for each session: `status` is waiting, and `waitingFor`
says for what. Read only, and nothing of a dialog's text is kept or shown: the Tray can't answer one."""
import json
import re
import time

import traystore
from trayview import Dialog

SETTLED = 5.0  # seconds a dialog has been open before it shows: 20 of 49 on one day were gone sooner
TAIL = 262_144  # bytes at the end of a transcript, which hold its last tool call


def open_call(sid: str) -> str | None:
    """The tool whose call the session's transcript ends on, unanswered."""
    lib = traystore.lanelib()
    calls: dict[str, str] = {}
    for path in lib.transcripts_of(sid)[-1:]:
        for line in (lib.read_tail(path, TAIL) or b"").splitlines():
            try:
                said = json.loads(line)
                parts = [] if said.get("isSidechain") else said["message"]["content"]
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                continue  # the first may be cut, and most kinds have no message
            for part in parts if isinstance(parts, list) else ():
                if part.get("type") == "tool_use":
                    calls[part.get("id")] = part.get("name")
                elif part.get("type") == "tool_result":
                    calls.pop(part.get("tool_use_id"), None)
    return list(calls.values())[-1] if calls else None


def kind_of(session: dict) -> str:
    """A plan waits for a permission too, as Claude Code sees it, so its tool call tells them apart."""
    if session.get("waitingFor") == "permission prompt":
        return "plan" if open_call(session.get("sessionId")) == "ExitPlanMode" else "permission"
    return "question"


def dialogs(folders: dict[str, str], tabs) -> dict[str, Dialog]:
    """By lane. folders: each lane's checkout. tabs: gives the number of each tmux window by its id, asked
    only when there is a dialog.
    limit: a window's id is only unique in its own tmux server, so with a lane in a second server the
    number could be a different tab's."""
    lib, found = traystore.lanelib(), {}
    for session in lib.session_scan().files:
        if session.get("status") != "waiting" or session.get("kind") != "interactive":
            continue
        since = session.get("statusUpdatedAt")
        if not isinstance(since, (int, float)) or 0 <= time.time() - since / 1000 < SETTLED:
            continue
        lane = next((name for name, path in folders.items() if lib.cwd_inside(session.get("cwd"), path)),
                    None)
        if lane and lib.session_running(session) and since < found.get(lane, (float("inf"),))[0]:
            found[lane] = since, session
    numbers = tabs() if found else {}
    window = lambda session: re.search(r"@[0-9]+", str(session.get("tmux")))
    return {lane: Dialog(kind_of(session), numbers.get(at[0]) if (at := window(session)) else None)
            for lane, (_, session) in found.items()}
