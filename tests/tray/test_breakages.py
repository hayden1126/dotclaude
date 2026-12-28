"""The random-order checker (orders.py) notices a broken store: each way below breaks traystore's
source in memory, and some story must then break a rule. A breakage that no longer applies fails
too, or a rewrite of the store would quietly leave its rule untested."""
import multiprocessing
import os
import types
import unittest

import orders

SOURCE = os.path.join(orders.REPO, "skills", "tray", "scripts", "traystore.py")
SEEDS = 1000  # stories a breakage gets: the rarest is caught in about 1 of 280
FIRST = 100  # of those, what each gets first; the rare ones then share the workers
CLEAN = 60   # stories the unbroken store passes as the control

# name: (the text it replaces, what with)
BREAKAGES = {
    "only the newest event is told": (
        '        if f["item"] in busy:', '        news = news[-1:]\n        if f["item"] in busy:'),
    "a confirmation settles everything since": (
        "max(told,:last), told), heard", "max(told,:last+99), told), heard"),
    "a confirmation is ignored": (
        "max(told,:last), told), heard", "told, told), heard"),
    "a confirmation skips older news that was put back": ("iif(told>=:after,", "iif(1,"),
    "a new session isn't told again of a ticked item": (
        "'value','handed over'))-1) ", "'value','handed over'))) "),
    "a new session isn't told again of an answer or value": (
        "state in ('ticked','answered') and not exists(", "state in ('ticked') and not exists("),
    "a needed tick doesn't wake": ("        if need or guide and", "        if guide and"),
    "the tick that ends a guide doesn't wake": ("if need or guide and guide_finished(d, guide):", "if need:"),
    "a value doesn't wake": ('acts & {"answer", "value",', 'acts & {"answer",'),
    "that it didn't work doesn't wake": ('"fine", "failed", "question", "untick"}:', '"fine", "question", "untick"}:'),
    "the end of a problem it had heard of doesn't wake": ('"problem", "fine", "failed",', '"problem", "failed",'),
    "the end of a second problem hides the first": (
        ' or facts_of(d, news[0]["item"], news[0]["seq"])["wrong"]', ""),
    "a step that is wrong can be finished": (
        "    if why := traysteps.why_paused(step, steps):",
        '    if why := "" if step["wrong"] else traysteps.why_paused(step, steps):'),
    "a step that builds on a wrong one can be finished": (
        "    if why := traysteps.why_paused(step, steps):",
        '    if why := traysteps.why_paused(step, []) if step["wrong"] else "":'),
    "steps stay when he takes their guide off": (
        'and do == "remove":\n            close_steps(d, row["id"], GUIDE)',
        'and do == "remove":\n            pass'),
    "a guide's steps all come back open": ("(was, row[\"id\"]))\n        add_event(d, row, actor, \"guide opened",
                                           "(\"open\", row[\"id\"]))\n        add_event(d, row, actor, \"guide opened"),
    "a finished step can go alone": (
        '        if row["state"] != "open":\n            raise Refused(f"T{row[\'id\']} is done',
        '        if False:\n            raise Refused(f"T{row[\'id\']} is done'),
    "a guide closes over a question nobody heard": (
        '        check_unheard(d, at, row["id"])\n', ""),
    "an edit of a step opens the others": (
        'd.execute("update item set opened=0 where id=?", (guide,))',
        'd.execute("update item set state=\'open\' where parent=? and state=\'ticked\'", (guide,))'),
    "an edit unticks the parts": ("gone = {*old} if again else {*old} - {*new}", "gone = {*old}"),
    "a needed item he took off doesn't wake": ('if "remove" in acts and (need or', 'if "remove" in acts and ('),
    "a guide he took off with a step it stops for doesn't wake": ("(need or gone_with(d, row))", "need"),
    "an item he took off stays open": ('"remove": "closed"}', '"remove": "open"}'),
    "an answer doesn't wake": ('acts & {"answer", "value",', 'acts & {"value",'),
    "an undo drops the tick before it": (
        "\"(actor='Hayden' or what=", "\"(actor='Hayden' and what<>'untick' or what="),
    "a closed lane keeps its closed items": (
        'set scope=? where scope=?", (lead, lane))\n        d.execute("update follow',
        "set scope=? where scope=? and state<>'closed'\", (lead, lane))\n"
        '        d.execute("update follow'),
    "the lead isn't told what a closed lane never answered": ("[(item,) for item in waiting]", "[]"),
    "the lead isn't told what a lane with nobody there never answered": (
        'is_unanswered = bool(facts["wrong"] or facts["asked"])', "is_unanswered = False"),
    "a closing lane's unread news is dropped": (
        "set scope=?, told=min(told,done) where", "set scope=?, told=99999 where"),
    "a different lane can change an item": (
        '    if row["scope"] != at.scope:\n        raise Refused(f"that item belongs to lane',
        '    if False:\n        raise Refused(f"that item belongs to lane'),
    "an edit over his act is taken": ('    if request.get("rev") != row["rev"]:', "    if False:"),
    "a tick wipes an answer": (
        'do == "tick" and row["state"] != "open":', 'do == "tick" and row["state"] == "ticked":'),
    "the lead's line leaves out parked lanes": (
        "(ago > GONE or is_parked(", "(ago > GONE or 0 and ("),
    "the lead's line names lanes that are only restarting": (
        "ago > LEASE and (ago > GONE or", "ago > LEASE and (True or"),
    "the lead's line repeats what the lane has handled": (
        "\"and not (? and what='guide closed') and actor<>'Hayden' and actor<>?\",\n"
        "                            (row[\"id\"], is_unanswered, GUIDE)", "\"and what='added'\", (row[\"id\"],)"),
    "a new session isn't told what the last one left halfway": (
        '        d.execute("update follow set told=min(told,done) where scope=?", (scope,))\n', ""),
    "a dead turn's news stays told if an earlier session finished it": (
        "told=min(told,done,:after)", "told=min(told,done)"),
    "a finished turn isn't noted": ("max(done,:last), done)", "done, done)"),
    "the undo of a tick it had heard doesn't wake": (
        "(without_slips(without_alarms(d, news)) if unheard else news)",
        "without_slips(without_alarms(d, news))"),
    "the undo of a tick a turn died on doesn't wake": (
        'news[0]["seq"] > f["heard"]', 'news[0]["seq"] > f["done"]'),
    "a turn that died isn't told again": (
        "told=min(told,done,:after)", "told=told"),
    "taking back a removal of what it had heard ticked doesn't wake": (
        'last is None and e["was"] != "open"', "False"),
    "the lead's text leaves out what he took off the Tray": (
        '"or reason=? and', '"or reason=? and 0 and'),
    "an undo never wakes": ('"question", "untick"}:', '"question"}:'),
    "the lead's text repeats what a session finished": (
        '        if row["state"] in ("open", "closed") and not is_unanswered:\n            handled',
        "        if False:\n            handled"),
    "a message that is cut gives the rev": ("more = len(now) < len(w.news)", "more = False"),
    "a message that is cut counts as all of it": (
        "parts.append(w._replace(news=now))", "parts.append(w)"),
    # and what two repos add
    "a lead hears of a different repo's lanes": (
        '(f"{at.key}/%", at.scope, NOT_FOR_THE_TRAY)', '("%", at.scope, NOT_FOR_THE_TRAY)'),
    "a lead lists a different repo's items": (
        'at.scope, whole_repo, f"{at.key}/%", at.scope)', 'at.scope, whole_repo, "%", at.scope)'),
    "a lead lists what he took off in a different repo": (
        'NOT_FOR_THE_TRAY, at.scope, at.is_lead and not own, f"{at.key}/%", at.scope)',
        'NOT_FOR_THE_TRAY, at.scope, at.is_lead and not own, "%", at.scope)'),
    "the list leaves out what he took off": (
        "[*open_items(d, at, own=False), *taken_off(d, at, own=False)]", "open_items(d, at, own=False)"),
    "the list keeps what he took off for ever": (
        '"done<(select max(seq) from event where event.item=id) "\n                         "order by',
        '"1 "\n                         "order by'),
    "an id from a different repo is found": (
        '(item, f"{key}/%")).fetchone()', '(item, "%")).fetchone()'),
}


def broken_store(name):
    """traystore with the breakage applied, as a module of its own."""
    with open(SOURCE, encoding="utf-8") as f:
        source = f.read()
    old, new = BREAKAGES[name]
    if source.count(old) != 1:
        raise LookupError(f"applies {source.count(old)} times, not once: {name}")
    store = types.ModuleType("broken_traystore")
    store.__file__ = SOURCE
    exec(compile(source.replace(old, new), "broken_traystore", "exec"), store.__dict__)
    return store


def caught(job):
    """(name, the first of the seeds whose story breaks a rule or None, what it said)."""
    name, seeds = job
    try:
        store = broken_store(name)
    except LookupError as e:
        return name, None, str(e)
    for seed in seeds:
        try:
            orders.run(seed, store)
        except orders.Broken as e:
            return name, seed, str(e)
    return name, None, f"not caught in {SEEDS} stories"


class Breakages(unittest.TestCase):
    def test_each_breakage_is_caught(self):
        context = multiprocessing.get_context("spawn")
        with context.Pool(min(6, os.cpu_count() or 1)) as pool:
            found = {name: (seed, said) for name, seed, said in pool.imap_unordered(
                caught, [(name, range(FIRST)) for name in BREAKAGES])}
            rare = [name for name, (seed, _) in found.items() if seed is None]
            for name, seed, said in pool.imap_unordered(caught, [
                    (name, range(n, min(n + 25, SEEDS)))
                    for n in range(FIRST, SEEDS, 25) for name in rare]):
                if seed is not None:
                    found[name] = seed, said
                if all(found[each][0] is not None for each in rare):
                    break  # leaving the pool ends what is still running
        for name, (seed, said) in found.items():
            with self.subTest(name):
                self.assertIsNotNone(seed, said)

    def test_the_unbroken_store_passes(self):
        for seed in range(CLEAN):
            orders.run(seed)


if __name__ == "__main__":
    unittest.main()
