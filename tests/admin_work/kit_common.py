"""What the admin-work tests share: the kit as a module, and a throwaway folder."""
import importlib.machinery
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SKILL = REPO / "skills" / "admin-work"
JOB = SKILL / "template" / "job.py"
FAKES = SKILL / "template" / "fakes"
KIT = SKILL / "scripts" / "admin-kit"


def load_kit():
    sys.dont_write_bytecode, before = True, sys.dont_write_bytecode
    try:
        loader = importlib.machinery.SourceFileLoader("admin_kit", str(KIT))
        spec = importlib.util.spec_from_loader("admin_kit", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module
    finally:
        sys.dont_write_bytecode = before


kit = load_kit()


def with_steps(steps):
    """The starter with other steps and no old key."""
    text = JOB.read_text()
    return text[:text.index("def steps(job):")] + steps + text[text.index("def left_for_you(job):"):]


class Workdir(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="admin-kit-test-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def job(self, *changes):
        text = JOB.read_text()
        for old, new in changes:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        path = self.dir / "job.py"
        path.write_text(text)
        return path

    def kit(self, *args):
        return subprocess.run([str(KIT), *map(str, args)], capture_output=True,
                              text=True, timeout=300)
