"""Which lanes have stopped on a dialog that Hayden answers in their own tab, for the lead's Tray.

Claude Code says so itself, in the file it keeps for each session: `status` is waiting, and `waitingFor`
says for what: "input needed" for a question, "permission prompt" for a permission or a plan. The session's
own Tray plugin tells those two apart in the store, because the transcript gets a plan's call only once it
is answered. Read only, and nothing of a dialog's text is kept or shown: the Tray can't answer one."""
import re
import time

import traystore
from trayview import Dialog

SETTLED = 5.0  # seconds a dialog has been open before it shows: 20 of 49 on one day were gone sooner
KINDS = {"input needed": "question", "permission prompt": "permission"}


def dialogs(folders: dict[str, str], tabs, plans) -> dict[str, Dialog]:
    """By lane. folders: each lane's checkout. tabs: gives the number of each tmux window by its id. plans:
    gives the lanes whose session says it asks about a plan. Both are asked only when there is a dialog.
    limit: a window's id is only unique in its own tmux server, so with a lane in a second server the
    number could be a different tab's."""
    lib, found = traystore.lanelib(), {}
    for session in lib.session_scan().files:
        if session.get("status") != "waiting" or session.get("kind") != "interactive":
            continue
        if session.get("waitingFor") not in KINDS:  # "dialog open" is a menu that he opened himself
            continue
        since = session.get("statusUpdatedAt")
        if not isinstance(since, (int, float)) or 0 <= time.time() - since / 1000 < SETTLED:
            continue
        lane = next((name for name, path in folders.items() if lib.cwd_inside(session.get("cwd"), path)),
                    None)
        if lane and lib.session_running(session) and since < found.get(lane, (float("inf"),))[0]:
            found[lane] = since, session
    numbers, planning = (tabs(), plans()) if found else ({}, set())

    def dialog(lane: str, session: dict) -> Dialog:
        kind = KINDS[session["waitingFor"]]
        window = re.search(r"@[0-9]+", str(session.get("tmux")))
        return Dialog("plan" if kind == "permission" and lane in planning else kind,
                      numbers.get(window[0]) if window else None)
    return {lane: dialog(lane, session) for lane, (_, session) in found.items()}
