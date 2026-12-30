"""Shared by the test files. Puts the project on the import path."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

QUIET = {"say": lambda *_: None}


def lines(*events):
    return "".join(json.dumps(e) + "\n" for e in events).encode()


class Temp(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name)
