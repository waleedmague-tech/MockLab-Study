"""Study scheduling, quote checking and the attempt-first rule. No model is loaded."""
from datetime import date, timedelta
from pathlib import Path
import random
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from study import INTERVALS, Progress, explain, question_id, verbatim


def question(n, file="CH01.pdf", key="B"):
    return {"file": file, "page": n + 1, "prompt": f"Question {n}?", "choices": ["w", "x", "y", "z"], "key": key}


class Scheduling(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / "progress.json"
        self.day = date(2026, 1, 1)
        self.progress = self.load()

    def load(self):
        return Progress(self.path, lambda: self.day)

    def test_correct_answers_space_out_and_a_miss_resets(self):
        q = question(0)
        for days in (*INTERVALS[1:], INTERVALS[-1]):
            self.assertEqual(self.progress.record(q, True)["due"], (self.day + timedelta(days)).isoformat())
        card = self.progress.record(q, False)
        self.assertEqual((card["box"], card["due"]), (0, self.day.isoformat()))
        self.assertEqual((card["right"], card["seen"]), (5, 6))

    def test_history_survives_a_restart(self):
        self.progress.record(question(0), True)
        self.assertEqual(self.load().cards, self.progress.cards)

    def test_damaged_history_is_ignored(self):
        for text in ("{", "[]", '{"cards":[]}', '{"cards":{"a":{"box":99,"right":0,"seen":1,"due":"2026-01-01"}}}',
                     '{"cards":{"a":{"box":1,"right":5,"seen":1,"due":"2026-01-01"},"b":null}}'):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(self.load().cards, {})

    def test_queue_puts_due_reviews_first_and_skips_scheduled(self):
        bank = [question(n) for n in range(6)] + [question(9, "CH02.pdf")]
        self.progress.record(bank[0], False)
        self.progress.record(bank[1], True)
        queue = self.progress.queue(bank, "CH01.pdf", 4, random.Random(1))
        self.assertIs(queue[0], bank[0])
        self.assertEqual(len(queue), 4)
        self.assertNotIn(bank[1], queue)
        self.assertNotIn(bank[6], queue)
        self.day += timedelta(1)
        self.assertEqual(self.progress.queue(bank, None, 2), [bank[0], bank[1]])

    def test_chapter_totals(self):
        bank = [question(0), question(1), question(2, "CH02.pdf")]
        self.progress.record(bank[0], False)
        self.progress.record(bank[0], True)
        self.assertEqual(self.progress.chapters(bank)["CH01.pdf"],
                         {"total": 2, "seen": 1, "right": 1, "attempts": 2, "due": 0})

    def test_identity_ignores_choice_order_only(self):
        q = question(0)
        self.assertEqual(question_id(q), question_id({**q, "choices": q["choices"][::-1]}))
        self.assertNotEqual(question_id(q), question_id({**q, "prompt": "Other?"}))


class Explaining(unittest.TestCase):
    def setUp(self):
        self.item = question(3)
        self.search = Mock()
        self.search.search.return_value = [
            SimpleNamespace(file="CH02.pdf", page=1, text="An unrelated passage about pricing."),
            SimpleNamespace(file="CH01.pdf", page=4, text="A hassle factor is the cost of\nreturning goods.")]
        self.ai = Mock()

    def reply(self, quote):
        self.ai.chat.return_value = {"why": "Because.", "misconception": "Mixed up.", "quote": quote, "hint": "Tip."}

    def test_needs_an_attempt(self):
        for choice in ("", None, "E", "AB"):
            with self.assertRaises(ValueError):
                explain(self.ai, "m", self.item, choice, self.search)
        self.ai.chat.assert_not_called()

    def test_real_quote_is_cited(self):
        self.reply("hassle factor is the cost of returning goods")
        note = explain(self.ai, "m", self.item, "A", self.search)
        self.assertTrue(note["verified"])
        self.assertEqual(note["source"], {"file": "CH01.pdf", "page": 4})
        self.assertEqual(note["misconception"], "Mixed up.")

    def test_invented_quote_is_withheld(self):
        self.reply("hassle factor means shipping is expensive")
        note = explain(self.ai, "m", self.item, "B", self.search)
        self.assertFalse(note["verified"])
        self.assertEqual((note["quote"], note["source"], note["misconception"]), ("", None, ""))

    def test_own_notes_replace_the_slide_search(self):
        self.item["excerpt"] = "Returns are a hassle for shoppers."
        del self.item["page"]
        self.reply("Returns are a hassle")
        note = explain(self.ai, "m", self.item, "A", self.search)
        self.assertEqual(note["source"], {"file": "CH01.pdf", "page": None})
        self.search.search.assert_not_called()

    def test_no_notes_and_no_slides(self):
        self.reply("anything at all here")
        self.assertFalse(explain(self.ai, "m", self.item, "A", None)["verified"])

    def test_verbatim(self):
        self.assertTrue(verbatim("The Cost of returning", ["the cost\n of  returning goods"]))
        for phrase in (None, "", "cost of", "cost of return", "of the cost"):
            self.assertFalse(verbatim(phrase, ["the cost of returning goods"]))


if __name__ == "__main__":
    unittest.main()
