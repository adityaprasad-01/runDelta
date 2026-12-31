import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from rundelta.store import History


class StoreTest(unittest.TestCase):
    def test_baseline_and_history(self):
        run = dict(started="today", argv=["python", "-V"], elapsed=0.5, status=0)
        with TemporaryDirectory() as temp:
            with History(Path(temp)) as db:
                db.save(run, "main")
                db.save(dict(run, status=1), "main")
                db.save(dict(run, errors=["missing file"]), "main")
                db.save(run)
                db.save(run, "other")
            with History(Path(temp)) as db:
                self.assertEqual(db.baseline("main")["id"], 1)
                self.assertEqual(db.baseline("other")["id"], 5)
                self.assertEqual(db.get(2)["status"], 1)
                self.assertEqual(len(list(db.list_runs())), 5)
                self.assertEqual([row[0] for row in db.list_runs(limit=2)], [5, 4])
                with self.assertRaises(ValueError):
                    db.get(9)
                with self.assertRaises(ValueError):
                    db.baseline("missing")

    def test_missing_default_baseline_hint(self):
        with TemporaryDirectory() as temp:
            with History(Path(temp)) as db:
                with self.assertRaises(ValueError) as caught:
                    db.baseline("default")
            self.assertIn("rundelta record -- python --version", str(caught.exception))

    def test_missing_named_baseline_hint(self):
        with TemporaryDirectory() as temp:
            with History(Path(temp)) as db:
                with self.assertRaises(ValueError) as caught:
                    db.baseline("demo")
            message = str(caught.exception)
            self.assertIn("'demo'", message)
            self.assertIn("--name demo -- python --version", message)
            self.assertIn("rundelta record", message)

    def test_missing_baseline_with_spaces_is_double_quoted(self):
        with TemporaryDirectory() as temp:
            with History(Path(temp)) as db:
                with self.assertRaises(ValueError) as caught:
                    db.baseline("my demo")
            message = str(caught.exception)
            self.assertIn('"my demo"', message)
            self.assertIn('--name "my demo" -- python --version', message)
