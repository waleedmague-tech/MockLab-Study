"""Exercise only the dispatcher. No real model, browser or report is used."""
import threading
import unittest
from unittest.mock import Mock, patch

import runner


class RunnerPreferences(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.emit = Mock()
        self.prefs = self.enterContext(patch.object(runner, "PREFERENCE"))
        self.reports = self.enterContext(patch.object(runner, "REPORTS"))
        self.compare = self.enterContext(patch.object(runner, "compare", return_value="second"))
        self.enterContext(patch.object(runner, "Monitor"))
        self.service = self.enterContext(patch.object(runner, "LocalAI"))
        self.assess = self.enterContext(patch.object(
            runner, "assess", return_value={"status": "complete", "summary": {"processed": 5}}))
        self.ai = self.service.return_value.__enter__.return_value
        self.ai.installed.return_value = ["first", "second"]

    def start(self, model="auto"):
        return runner.run("demo", "chromium", model, self.stop, self.emit)

    def test_unusable_preference_runs_the_comparison(self):
        for content in ('', '[', '[]', 'null', '{}', '{"model":[]}', '{"model":"unknown"}', FileNotFoundError()):
            with self.subTest(content=content):
                self.compare.reset_mock()
                self.prefs.read_text.side_effect = [content]
                self.assertIn("Finished 5 questions", self.start())
                self.compare.assert_called_once()
                self.assertEqual(self.assess.call_args.args[1], "second")

    def test_honors_saved_and_explicit_model(self):
        self.prefs.read_text.return_value = '{"model":"second"}'
        self.start()
        self.assertEqual(self.assess.call_args.args[1], "second")
        self.start("first")
        self.assertEqual(self.assess.call_args.args[1], "first")
        with self.assertRaisesRegex(RuntimeError, "Selected model unavailable"):
            self.start("unknown")
        self.compare.assert_not_called()

    def test_stop_before_or_during_startup(self):
        self.stop.set()
        self.assertEqual(self.start(), "Session stopped.")
        self.reports.mkdir.assert_not_called()
        self.stop.clear()
        self.emit.side_effect = lambda *_: self.stop.set()
        self.assertEqual(self.start(), "Session stopped.")
        self.service.assert_not_called()

    def test_stop_during_model_listing_releases_service(self):
        self.ai.installed.side_effect = lambda: self.stop.set() or ["first"]
        self.assertEqual(self.start(), "Session stopped.")
        self.service.return_value.__exit__.assert_called_once()
        self.assess.assert_not_called()

    def test_removed_modes_are_rejected(self):
        for mode in ("monitor", "authorized", ""):
            with self.assertRaisesRegex(RuntimeError, "Invalid session type"):
                runner.run(mode, "chromium", "auto", self.stop, self.emit)
        self.service.assert_not_called()


if __name__ == "__main__":
    unittest.main()
