"""Exercise the panel and study window with a withdrawn Tk root and no model."""
import gc
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from uuid import uuid4
from unittest.mock import Mock, patch

import decks
from decks import available
import panel
from panel_instance import PanelInstance
from study import Progress
from study_view import StudyWindow

BANK = [{"file": "CH01.pdf", "page": n + 1, "prompt": f"Question {n}?", "choices": ["w", "x", "y", "z"], "key": "B"}
        for n in range(2)]


class Windows(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)  # Free Tk on this thread, never on a later worker.
        self.root = panel.tk.Tk()
        self.root.withdraw()
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("study.Progress", lambda: Progress(self.folder / "p.json")))

    def wait(self, condition):
        end = time.monotonic() + 3
        while not condition() and time.monotonic() < end:
            self.root.update()
            time.sleep(.01)
        self.assertTrue(condition())


class Controls(Windows):
    def setUp(self):
        super().setUp()
        self.runner = Mock()
        self.runner.run.side_effect = lambda mode, browser, model, stop, emit: stop.wait(4) or "Finished."
        self.enterContext(patch.dict(sys.modules, runner=self.runner))
        self.enterContext(patch.object(panel, "HOME", self.folder))
        self.enterContext(patch.object(decks, "DECKS", self.folder / "decks"))
        self.enterContext(patch.object(decks, "available", lambda: available(
            folder=self.folder / "decks", course=self.folder / "none")))
        self.view = panel.Panel(self.root)
        self.addCleanup(self.root.destroy)

    def test_run_and_stop(self):
        self.view.start_button.invoke()
        self.wait(lambda: self.runner.run.called)
        self.assertEqual(self.runner.run.call_args.args[:3], ("demo", "chromium", "auto"))
        self.assertTrue(self.view.study_button.instate(["disabled"]))
        self.view.stop_button.invoke()
        self.wait(lambda: not self.view.running)
        self.assertEqual(self.view.state["text"], "Stopped")

    def test_error_is_shown(self):
        self.runner.run.side_effect = RuntimeError("No model")
        self.view.start()
        self.wait(lambda: not self.view.running)
        self.assertEqual((self.view.state["text"], self.view.message["text"]), ("Run interrupted", "No model"))

    def test_study_blocks_evaluation_until_closed(self):
        self.view.study_button.invoke()
        self.assertTrue(self.view.start_button.instate(["disabled"]))
        self.view.start()
        self.assertFalse(self.view.running)
        self.view.study.close()
        self.assertIsNone(self.view.study)
        self.assertTrue(self.view.start_button.instate(["!disabled"]))

    def test_sample_is_ready_on_first_launch(self):
        self.assertEqual(self.view.deck.get(), "Computer science basics (sample)")
        self.assertEqual(len(self.view.items), 10)
        self.assertTrue(self.view.study_button.instate(["!disabled"]))

    def test_import_selects_the_quiz_and_remembers_it(self):
        path = self.folder / "Mine.json"
        path.write_text(json.dumps(BANK), encoding="utf-8")
        real = decks.import_file
        with patch.object(panel.filedialog, "askopenfilename", return_value=str(path)), \
                patch.object(decks, "import_file", lambda p: real(p, self.folder / "decks")):
            self.view.import_button.invoke()
        self.assertEqual((self.view.deck.get(), len(self.view.items)), ("Mine", 2))
        self.assertIn("Imported 2 questions", self.view.message["text"])
        self.view.deck.set("")
        self.view.configure()
        self.assertEqual(self.view.deck.get(), "Mine")

    def test_broken_import_explains_itself(self):
        path = self.folder / "Bad.json"
        path.write_text("{", encoding="utf-8")
        with patch.object(panel.filedialog, "askopenfilename", return_value=str(path)):
            self.view.import_button.invoke()
        self.assertIn("not valid", self.view.message["text"])
        self.assertEqual(len(self.view.items), 10)

    def test_no_autopilot_modes(self):
        self.assertEqual(set(panel.MODES), {"course", "review", "demo", "benchmark", "unseen", "calibrate"})


class Study(Windows):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.root.destroy)
        self.tutor = Mock()
        self.progress = Progress(self.folder / "p.json")
        panel.ttk.Style(self.root)
        self.view = StudyWindow(self.root, BANK, progress=self.progress, tutor=self.tutor)

    def text(self):
        return self.view.notes.get("1.0", "end")

    def test_explanation_is_locked_until_an_answer_is_checked(self):
        view = self.view
        view.ask()
        view.advance()
        self.tutor.requests.put.assert_not_called()
        self.assertTrue(view.help.instate(["disabled"]))
        view.pick("A")
        view.advance()
        self.assertIn("Not quite", self.text())
        view.pick("B")
        self.assertEqual(view.choice, "A")
        view.help.invoke()
        self.tutor.requests.put.assert_called_once_with((view.ticket, view.items[0], "A"))
        note = dict(why="Because.", misconception="Mixed.", quote="", hint="", verified=False, source=None)
        view.results.put((view.ticket - 1, {**note, "why": "Stale"}, None))
        view.results.put((view.ticket, note, None))
        self.wait(lambda: "Because." in self.text())
        self.assertIn("No exact quote", self.text())
        view.close()
        self.tutor.close.assert_called_once()

    def test_two_choice_question_and_offline_notes(self):
        view = self.view
        view.items = [{"file": "Topic", "prompt": "True?", "choices": ["True", "False"], "key": "A", "excerpt": "It is true."}]
        view.show()
        self.root.update()
        self.assertEqual([bool(o.winfo_manager()) for o in view.options], [True, True, False, False])
        view.pick("C")
        self.assertIsNone(view.choice)
        view.pick("A")
        view.advance()
        self.assertIn("Topic: Topic", self.text())
        view.results.put((view.ticket, None, "Ollama is missing."))
        self.wait(lambda: "It is true." in self.text())
        view.close()

    def test_session_records_progress_and_summarises(self):
        view = self.view
        for answer in "BA":
            view.pick(answer)
            view.advance()
            view.advance()
        self.assertEqual(view.prompt["text"], "1 of 2 correct")
        self.assertIn("2 of 2 seen", self.text())
        self.assertEqual(len(self.progress.cards), 2)
        view.advance()
        self.assertEqual(len(view.items), 1)  # Only the miss is due today.
        view.close()


class Instance(unittest.TestCase):
    def test_second_launch_only_shows_the_first_window(self):
        name = "Local\\MockLabTest." + uuid4().hex
        with PanelInstance(name) as main, patch("panel_instance.PanelInstance", side_effect=lambda: PanelInstance(name)), \
                patch.object(panel.tk, "Tk") as window:
            self.assertTrue(main.owner)
            self.assertFalse(main.take())
            panel.main()
            self.assertTrue(main.take())
            self.assertFalse(main.take())
            window.assert_not_called()


if __name__ == "__main__":
    unittest.main()
