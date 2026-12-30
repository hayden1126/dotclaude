"""The admin-work skill's text and the cases of its live eval (no model calls)."""
import json
import re
import unittest
from pathlib import Path

from kit_common import REPO, SKILL

DENYLISTS = ("~/scratch/hackathon/denylist.txt", "~/scratch/exam-prep/denylist.txt")
TEXT = (SKILL / "SKILL.md").read_text()
GUIDE = (SKILL / "references" / "guide.md").read_text()
CASES = json.loads((REPO / "tests" / "admin_work" / "cases.json").read_text())


class SkillText(unittest.TestCase):
    def test_it_loads_by_itself_and_stays_short(self):
        front = re.match(r"---\n(.*?)\n---\n", TEXT, re.S)[1]
        self.assertRegex(front, r"(?m)^name: admin-work$")
        self.assertRegex(front, r"(?m)^description: Use ")
        self.assertNotIn("disable-model-invocation", front)
        self.assertLess(len(TEXT.encode()), 5000)

    def test_every_file_it_names_exists(self):
        for name in ("template/job.py", "template/fakes", "scripts/admin-kit", "references/guide.md"):
            self.assertIn(name, TEXT)
            self.assertTrue((SKILL / name).exists(), name)
        for call in re.findall(r"`job\.(\w+)", TEXT):
            self.assertIn(f"def {call}(", (SKILL / "template" / "job.py").read_text())

    def test_the_agreed_rules_stay(self):
        for words in ("Leave no blank", "Never ask for, print or read a password",
                      "outside Claude and outside tmux", "saved in the password manager before",
                      "only when the person types the word", "one message with the whole path"):
            self.assertIn(words, TEXT)
        self.assertLess(GUIDE.index("rules for their Claude"), GUIDE.index("Say what it is for"))

    def test_style_and_no_private_name(self):
        shipped = "".join(p.read_text() for p in SKILL.rglob("*")
                          if p.is_file() and p.suffix != ".pyc") + json.dumps(CASES)
        self.assertNotIn(chr(0x2014), shipped)
        for path in map(Path, DENYLISTS):
            path = path.expanduser()
            if path.is_file():
                for word in path.read_text().split("\n"):
                    if word.strip() and not word.startswith("#"):
                        self.assertNotIn(word.strip().lower(), shipped.lower())

    def test_readme_lists_the_skill_and_its_tests(self):
        rows = (REPO / "README.md").read_text().splitlines()
        self.assertIn("`admin-work`", next(r for r in rows if r.startswith("| `skills/` |")))
        self.assertTrue(any(r.startswith("| `tests/admin_work/` |") for r in rows))


class Cases(unittest.TestCase):
    def test_they_are_complete_and_dont_name_the_skill(self):
        self.assertEqual(len({c["id"] for c in CASES}), len(CASES))
        kinds = [c["kind"] for c in CASES]
        self.assertEqual([kinds.count(k) for k in ("loads", "quiet", "behaviour")], [8, 6, 3])
        for case in CASES:
            self.assertEqual("expect" in case, case["kind"] == "behaviour")
            self.assertIn("NOTES.md", case["prompt"])  # a run can read files and not list them
            self.assertNotRegex((case["prompt"] + case["notes"]).lower(), r"admin.work|\bskill\b")


if __name__ == "__main__":
    unittest.main()
