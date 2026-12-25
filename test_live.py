"""Opt-in check of the real local model and study library. Set MOCKLAB_LIVE_TESTS=1."""
import json
import os
import threading
import unittest

from backend import LocalAI
from course import BANK
from study import explain


@unittest.skipUnless(os.environ.get("MOCKLAB_LIVE_TESTS"), "optional live local inference test")
class Explanations(unittest.TestCase):
    def test_wrong_attempt_is_explained(self):
        from retrieval import Search
        item = json.loads(BANK.read_text(encoding="utf-8"))[0]
        wrong = next(k for k in "ABCD" if k != item["key"])
        with LocalAI(threading.Event()) as ai:
            note = explain(ai, ai.installed()[0], item, wrong, Search())
        self.assertTrue(note["why"])
        self.assertTrue(note["misconception"])
        self.assertEqual(note["verified"], bool(note["quote"]))


if __name__ == "__main__":
    unittest.main()
