"""No model, browser or desktop access. Simulate incomplete and contradictory reads."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from solver import attempt, read_again


class TranscriptionChecks(unittest.TestCase):
    def setUp(self):
        self.ai = Mock()
        self.q = SimpleNamespace(kind="single", targets={"A": None, "B": None},
                                 prompt="Which rate is not greater than 100.1%?",
                                 choices=["100.1%", "100.2%"], metadata={}, verified=False, visual=False)
        self.data = {"question": self.q.prompt, "A": "100.1%", "B": "100.2%"}

    def test_signs_numbers_and_meaning(self):
        for before, after in (("not ", ""), ("greater", "less"), ("100.1", "100.2"), ("%", "")):
            self.ai.chat.return_value = dict(self.data, question=self.q.prompt.replace(before, after))
            self.assertFalse(read_again(self.ai, "", self.q, None))
            self.assertEqual(self.q.prompt, self.data["question"])
        for old, new in (("10 - 7", "10 + 7"), ("x²", "x2"), ("x > 1", "x < 1")):
            self.q.prompt = "Which result satisfies the following expression " + old
            self.ai.chat.return_value = dict(self.data, question=self.q.prompt.replace(old, new))
            self.assertFalse(read_again(self.ai, "", self.q, None))

    def test_choices_require_exact_mapping(self):
        for invalid in (None, {}, dict(self.data, C="Extra"), dict(self.data, A=None),
                        dict(self.data, A="100.2%", B="100.1%"), dict(self.data, A="100.2%")):
            self.ai.chat.return_value = invalid
            self.assertFalse(read_again(self.ai, "", self.q, None))
        self.assertEqual(self.q.choices, ["100.1%", "100.2%"])
        self.ai.chat.return_value = dict(self.data, A="100.1 %", question=self.q.prompt.rstrip("?"))
        self.assertTrue(read_again(self.ai, "", self.q, None))
        self.q.targets.pop("B")
        self.assertFalse(read_again(self.ai, "", self.q, None))

    def test_attempt_requires_all_booleans(self):
        valid = {"A": True, "B": False, "certain": True}
        for invalid in (None, [], {"A": True, "certain": True}, dict(valid, certain="false"),
                        dict(valid, certain=1), dict(valid, B=0), dict(valid, C=False), dict(valid, B=True)):
            self.ai.chat.return_value = invalid
            self.assertEqual(attempt(self.ai, "", self.q, None, 1), [])
        self.ai.chat.return_value = valid
        self.assertEqual(attempt(self.ai, "", self.q, None, 1), ["A"])
        self.q.choices[1] = self.q.choices[0]
        self.assertEqual(attempt(self.ai, "", self.q, None, 1), [])

    def test_written_answer_type(self):
        self.q.kind, self.q.targets, self.q.choices = "written", {}, []
        for answer in (None, 123, [], "?", ""):
            self.ai.chat.return_value = {"certain": True, "answer": answer}
            self.assertEqual(attempt(self.ai, "", self.q, None, 1), [])
