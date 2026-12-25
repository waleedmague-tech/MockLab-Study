"""Exercise SQLite rollback in isolation with stand-ins for OCR and model inference."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import library
from backend import Stopped


class TransactionTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory()))
        self.source = home / "sources"
        self.source.mkdir()
        self.manifest = home / "library.json"
        self.db = home / "test.sqlite"
        self.stop = threading.Event()
        self.after_vectors = lambda: None
        encoder = MagicMock()
        encoder.return_value.encode.side_effect = lambda batch: [memoryview(b"text")] * len(batch)
        self.enterContext(patch.multiple(library, HOME=home, SOURCES=self.source, DB=self.db,
                                         records_pdf=self.pages, Encoder=encoder))
        self.enterContext(patch.dict(sys.modules, {
            "screen": SimpleNamespace(OCR=MagicMock()),
            "vision_index": SimpleNamespace(build_vectors=self.vectors),
        }))
        self.a = self.source / "A.pdf"
        self.b = self.source / "B.pdf"
        self.a.write_text("first")
        self.b.write_text("second")
        library.update_index(self.stop)
        self.original = self.snapshot()

    @staticmethod
    def pages(path):
        data = path.read_text()
        if not data:
            return
        yield data, [], [library.Image.new("RGB", (8, 8), "blue")], True

    def vectors(self, db, stop, emit):
        # Match the nested context in vision_index.build_vectors. An inner commit
        # would expose partial replacements before the final cancellation check.
        with db:
            db.execute("insert or ignore into image_vectors select name,page,idx,? from pictures",
                       (b"vector",))
        self.after_vectors()
        return db.execute("select count(*) from image_vectors").fetchone()[0]

    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as db:
            rows = {t: db.execute("select * from " + t + " order by name").fetchall()
                    for t in ("docs", "pages", "pictures", "passages", "image_vectors")}
        return rows, self.manifest.read_bytes()

    def test_cancel_replacement_and_removal_then_retry(self):
        self.a.write_text("replacement")
        self.b.unlink()
        self.after_vectors = self.stop.set
        with self.assertRaises(Stopped):
            library.update_index(self.stop)
        self.assertEqual(self.original, self.snapshot())
        self.after_vectors = lambda: None
        self.stop.clear()
        self.assertEqual(library.update_index(self.stop)["rebuilt"], ["A.pdf"])
        tables, _ = self.snapshot()
        for rows in tables.values():
            self.assertEqual([r[0] for r in rows], ["A.pdf"])
        self.assertEqual(tables["pages"][0][2], "replacement")
        self.assertEqual(library.update_index(self.stop)["rebuilt"], [])

    def test_late_file_disappears_or_cannot_be_read(self):
        self.a.write_text("replacement")
        self.b.write_text("")
        with self.assertRaisesRegex(RuntimeError, "empty"):
            library.update_index(self.stop)
        self.assertEqual(self.original, self.snapshot())
        self.b.write_text("second")
        self.after_vectors = self.b.unlink
        with self.assertRaisesRegex(RuntimeError, "changed"):
            library.update_index(self.stop)
        self.assertEqual(self.original, self.snapshot())
        self.after_vectors = lambda: None
        self.assertEqual(library.update_index(self.stop)["pages"], 1)
        self.a.unlink()
        self.assertEqual(library.update_index(self.stop)["files"], [])
        tables, _ = self.snapshot()
        self.assertTrue(all(not rows for rows in tables.values()))


if __name__ == "__main__":
    unittest.main()
