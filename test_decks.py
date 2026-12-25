"""Quiz files, imports and the question form. Everything is written to a temporary folder."""
import gc
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock

import decks
from decks import DeckError, add_question, available, clean, import_file, read
from deck_view import QuestionForm
from study import verbatim

GOOD = {"prompt": "Q?", "choices": ["One", "Two"], "key": "b"}


class Decks(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.mine = self.folder / "mine"

    def file(self, name, content):
        path = self.folder / name
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return path

    def test_samples_are_valid_and_notes_are_quotable(self):
        paths = sorted(decks.SAMPLES.glob("*.json"))
        self.assertEqual(len(paths), 2)
        for path in paths:
            rows = read(path)
            self.assertEqual(len(rows), 10)
            self.assertGreaterEqual(len({q["key"] for q in rows}), 3)
            for q in rows:
                self.assertEqual(len(q["choices"]), 4)
                self.assertTrue(verbatim(" ".join(q["excerpt"].split()[:6]), [q["excerpt"]]))
        self.assertEqual([q["key"] for q in read(decks.SAMPLES / "template.csv")], ["B", "B"])

    def test_clean_normalises_optional_fields(self):
        self.assertEqual(clean(GOOD), {"file": "General", "prompt": "Q?", "choices": ["One", "Two"], "key": "B"})
        self.assertEqual(clean({**GOOD, "page": "4", "excerpt": " x "})["page"], 4)

    def test_bad_questions_name_the_row(self):
        for change in ({"prompt": " "}, {"choices": ["One"]}, {"choices": ["One", "one"]}, {"choices": ["a", ""]},
                       {"choices": list("abcde")}, {"key": "C"}, {"key": ""}, {"key": "AB"}, {"page": "x"}, {"page": 0}):
            with self.subTest(change=change), self.assertRaisesRegex(DeckError, "Question 7"):
                clean({**GOOD, **change}, 7)

    def test_csv_from_excel(self):
        for content in ("\ufeffQuestion,A,B,C,D,Answer\r\n\"Is it, really?\",Yes,No,,,a\r\n,,,,,\r\n",
                        "question;a;b;c;d;answer\n\"Is it, really?\";Yes;No;;;A\n",
                        "question,a,b,c,d,answer\n\"Is it, really?\",Yes,No,,,A,stray,cells\n"):
            self.assertEqual(read(self.file("x.csv", content)),
                             [{"file": "General", "prompt": "Is it, really?", "choices": ["Yes", "No"], "key": "A"}])
        self.assertEqual(read(self.file("x.csv", "question,a,b,answer\nCaf\xe9?,Yes,No,A\n".encode("cp1252")))[0]["prompt"], "Café?")

    def test_unreadable_files(self):
        for name, content in (("a.json", "{"), ("b.json", "{}"), ("c.json", "[]"), ("d.json", "[null]"),
                              ("e.csv", ""), ("f.csv", "name,score\nx,1\n"), ("g.csv", "question,a,b,answer\n")):
            with self.subTest(name=name), self.assertRaises(DeckError):
                read(self.file(name, content))
        with self.assertRaises(DeckError):
            read(self.folder / "missing.json")

    def test_import_keeps_existing_quizzes(self):
        path = self.file("Maths.json", json.dumps([GOOD]))
        self.assertEqual(import_file(path, self.mine), ("Maths", 1))
        self.assertEqual(import_file(path, self.mine), ("Maths 2", 1))
        found = available(folder=self.mine, course=self.folder / "none")
        self.assertEqual(list(found)[:2], ["Maths", "Maths 2"])
        self.assertIn("Everyday science (sample)", found)

    def test_add_question(self):
        self.assertEqual(add_question("My: quiz", GOOD, self.mine), ("My quiz", 1))
        self.assertEqual(add_question("My quiz", {**GOOD, "prompt": "R?"}, self.mine), ("My quiz", 2))
        with self.assertRaisesRegex(DeckError, "already"):
            add_question("My quiz", GOOD, self.mine)
        for name in ("", "...", "../..", "CON"):
            with self.assertRaises(DeckError):
                add_question(name, GOOD, self.mine)
        self.assertEqual([p.name for p in self.folder.iterdir()], ["mine"])

    def test_form(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(gc.collect)  # Free Tk on this thread, never on a later worker.
        self.addCleanup(root.destroy)
        saved = Mock()
        form = QuestionForm(root, [], on_save=saved, add=lambda name, row: add_question(name, row, self.mine))
        form.save()
        self.assertIn("question text is missing", form.message["text"])
        form.prompt.insert("1.0", "Q?")
        form.choices[0].insert(0, "One")
        form.choices[2].insert(0, "Three")
        form.key.set("A")
        form.save()
        self.assertIn("every choice needs text", form.message["text"].lower())
        form.choices[1].insert(0, "Two")
        form.save()
        saved.assert_called_once_with("My questions")
        self.assertEqual(form.prompt.get("1.0", "end").strip(), "")
        self.assertEqual(read(self.mine / "My questions.json")[0]["choices"], ["One", "Two", "Three"])


if __name__ == "__main__":
    unittest.main()
