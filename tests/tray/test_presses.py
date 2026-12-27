"""The checker of what he presses (presses.py) holds for the Tray as it is, and notices one that is broken: each
way below changes a line of the view's source in a copy, and some story must then break a rule. A breakage
that no longer applies fails too."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

import presses

SCRIPTS = os.path.join(presses.REPO, "skills", "tray", "scripts")
CLEAN = 60       # stories the Tray as it is passes
SECONDS = "150"  # a breakage gets at most: a machine with much else to do needs that for the few hundred stories of the rarest

# name: (file, the text it replaces, what with)
BREAKAGES = {
    "any letter ticks a step": (
        "trayview.py", "        if text not in STEP_LETTERS:\n            return []\n", ""),
    "a guide with no steps ends the program": ("trayview.py", "(steps[-1] if steps else None)", "steps[-1]"),
    "a letter counts for a step that has just come": (
        "trayview.py", 'elif step and self.clock() - self.moved.get(step["parent"], float("-inf")) < STILL \\\n'
        '                or self.clock() - self.turned < STILL and', "elif False and"),
    "a session's answer takes the field away": (
        "trayview.py", '                    self.steps[item["parent"]] = number  # so', "                    pass  # so"),
    "every letter of a word counts": (
        "trayview.py", "elif is_word or len(text) > 1:", "elif len(text) > 1:"),
    "a word that comes in one go counts": (
        "trayview.py", "is_word = is_paste or bool(set(text) - LETTERS) or len(set(text)) > 1 and text[0] != \"a\"", "is_word = False"),
    "any letter counts with nothing selected": ("traywindow.py", 'ALONE = set("dplacu")', 'ALONE = set("dplacu x")'),
    "a letter is for the first of several guides": ("traywindow.py", "guides[0] if len(guides) == 1 else None", "guides[0] if guides else None"),
    "a letter is for the step while a different one of its guide is lit": (
        "traywindow.py", 'not in (guide["id"], self.step_of(guide)["id"])', 'not in (guide["id"], *(s["id"] for s in guide["steps"]))'),
    "a letter is for the guide while a different item is lit": (
        "traywindow.py", "return None if own else guide", "return guide"),
    "a letter is for the guide he used first": ("traywindow.py", 'self.used = item.get("parent") or item["id"]',
                                                'self.used = self.used or item.get("parent") or item["id"]'),
    "what a session takes away hands its letters on": ("trayview.py", "self.clock() - self.turned < STILL and", "False and"),
    "u after a slip is for the guide": (
        "trayview.py", "if not self.is_chosen() and (last := self.last_did()):", "if False and (last := self.last_did()):"),
    "u passes over the step he went to": (
        "trayview.py", "if not self.is_chosen() and (last := self.last_did()):", "if last := self.last_did():"),
    "u is dead with no guide to press it for": ("trayview.py", "(kind or item or self.is_free_to_undo())", "(kind or item)"),
    "u stays silent once the row that h selected is given up": (
        "trayview.py", 'and not (self.is_from_h and kind == "closed"):', "and not self.is_from_h:"),
    "Backspace ends his words": ("traywindow.py", "            self.acted = self.clock()  # he is still at it\n", ""),
    "one letter of his words opens a field": (
        "trayview.py", "        if self.is_talking:\n            pass\n", "        if self.is_talking and text[0] != 'p':\n            pass\n"),
    "a short pause ends his words": ("traywindow.py", "self.clock() - self.acted >= QUIET", "self.clock() - self.acted >= 0.45"),
    "the letters after a word count": (
        "trayview.py", "        if self.is_talking:\n            pass\n        elif step", "        if step"),
    "a key on a paused step asks for a tick": (
        "trayview.py", '            self.said(step["id"], f"Not saved: {why}")  # and no word to the store, where the pause may have '
        'ended\n            return []', '            return self.ask("tick", step["id"])'),
    "Space ticks a step with its parts": (
        "traywindow.py", 'if text == " " and step["body"].get("parts") and not', "if False and not"),
    "a window with no room takes letters": (
        "traywindow.py", "if self.is_hidden and isinstance(event, Text)", "if False and isinstance(event, Text)"),
    "the words for one thing go out as another": (
        "trayview.py", '                self.doing = rest[1] if rest[1:] else ""\n', ""),
    "a letter in a field is lost": ("trayview.py", "        text = text[:self.at] + new + text[self.at:]",
                                    "        text = text[:self.at] + new.replace('e', '') + text[self.at:]"),
    "a letter acts on a step below the edge": ("trayview.py", "elif step and not self.in_sight(step) and text != \"x\":", "elif False:"),
    "words the store couldn't take go with their guide": ("trayview.py", "        self.drafts = kept\n",
        "        self.drafts = kept\n        self.missed = {n: text for n, text in self.missed.items() if n in there}\n"),
    "words the store couldn't take are forgotten once sent for something else": (
        "trayview.py", "            self.missed.pop(at, None)\n", "            self.missed.clear()\n"),
    "Esc empties the field": ("trayview.py", "                self.field = self.cut = None\n            case \"backspace\"",
        "                self.drafts[slot(number, self.doing)] = \"\"\n                acts = self.keep(number, \"\")\n"
        "                self.field = self.cut = None\n                return acts\n            case \"backspace\""),
    "a pasted key takes the words before it": ("trayview.py", "traysteps.SECRET.search(new):", "False:"),
    "a late key takes the words beside it": ("traystore.py", "where item=? and act=?\", (item, act))", "where item=?\", (item,))"),
    "a value begun on a step that asks for none any more is hidden": (
        "trayguide.py", "out.append([line._replace(target=None) for line in view.unsent_rows(step, columns, at, [\"\"])])", "pass"),
    "unsent words are folded away with a paused step": (
        "trayguide.py", "    out += fields(view, step, steps, columns, at, indent)  # always",
        "    if not is_paused or view.is_open(target):\n        out += fields(view, step, steps, columns, at, indent)  # always"),
    "a text begun as one thing is kept as another": (
        "traylife.py", "traystore.keep_draft(self.d, item, text, act)", "traystore.keep_draft(self.d, item, text, act and \"question\")"),
    "the window opens again at a different text": (
        "trayview.py", "self.act((\"say\", act, number) if act else (\"type\", number))\n            self.at",
        "self.act((\"say\", \"question\", number))\n            self.at"),
    "Enter after a click stays on the Tray": ("trayview.py", 'self.is_clicked = target[0] in ("type", "say")', 'self.is_clicked = target[0] == "type"'),
    "a click on undo ticks": (
        "trayview.py", "        kind, *rest = target\n        match kind:", "        kind, *rest = target\n        "
        'kind = "tick" if kind == "undo" else kind\n        match kind:'),
}


def caught(name):
    """What the checker says of a Tray that is broken in this way."""
    file, old, new = BREAKAGES[name]
    with tempfile.TemporaryDirectory() as top:
        scripts = os.path.join(top, "skills", "tray", "scripts")
        shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
        os.makedirs(os.path.join(top, "tests", "tray"))
        shutil.copy(presses.__file__, os.path.join(top, "tests", "tray"))
        with open(os.path.join(scripts, file), encoding="utf-8") as f:
            source = f.read()
        if source.count(old) != 1:
            return f"applies {source.count(old)} times, not once"
        with open(os.path.join(scripts, file), "w", encoding="utf-8") as f:
            f.write(source.replace(old, new))
        run = subprocess.run([sys.executable, "-B", os.path.join(top, "tests", "tray", "presses.py"), SECONDS],
                             capture_output=True, text=True)
        return run.stderr.strip().splitlines()[-1] if run.returncode else run.stdout


class Presses(unittest.TestCase):
    def test_every_rule_holds(self):
        for seed in range(CLEAN):
            presses.run(seed)

    def test_each_breakage_is_caught(self):
        with ThreadPoolExecutor(min(3, os.cpu_count() or 1)) as pool:
            for name, said in zip(BREAKAGES, pool.map(caught, BREAKAGES)):
                with self.subTest(name):
                    self.assertIn("Broken: ('seed ", said)


if __name__ == "__main__":
    unittest.main()
