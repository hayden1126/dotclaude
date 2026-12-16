"""No tracked file names the device the tests run on: the repo is public, and text says what a
machine is (the PC, the Mac), never its name (HN1). Each device checks its own name only."""
import os
import re
import socket
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GENERIC = {"localhost", "ubuntu", "debian", "runner", "linux", "macbook", "macbook-pro", "macbook-air"}


def tracked():
    """The tracked files' paths and text, as the working tree holds them; links skipped."""
    out = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, check=True)
    for name in filter(None, out.stdout.decode().split("\0")):
        path = os.path.join(REPO, name)
        if os.path.isfile(path) and not os.path.islink(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                yield name, f.read()


class DeviceName(unittest.TestCase):
    def test_no_tracked_file_names_this_device(self):
        host = socket.gethostname().partition(".")[0]
        if len(host) < 4 or host.casefold() in GENERIC:
            self.skipTest("this device's name is too short or too common to look for")
        name = re.compile(rf"(?<![a-z0-9]){re.escape(host)}(?![a-z0-9])", re.IGNORECASE)
        # places only: the name itself stays out of a log that may be pasted somewhere
        found = [f"{path}:{n}" for path, text in tracked() if name.search(text)
                 for n, line in enumerate(text.splitlines(), 1) if name.search(line)]
        self.assertEqual(found, [], "name the machine by its role instead")


if __name__ == "__main__":
    unittest.main()
