"""Checks for the run-scoped SQL reset tool (no database needed)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import reset_run


class ResetRunTests(unittest.TestCase):
    def test_accepts_scoped_ids(self):
        run, extra = reset_run.validated("synthetic-run-01", ["s08-failure-03", "s08-bad-01", "s08-bad-01"])
        self.assertEqual(run, "synthetic-run-01")
        self.assertEqual(extra, "s08-bad-01,s08-failure-03")

    def test_rejects_unsafe_values(self):
        for run in ("", "x'; DROP TABLE car_raw_events;--", "a b", "a" * 129):
            with self.assertRaises(ValueError):
                reset_run.validated(run, [])
        with self.assertRaises(ValueError):
            reset_run.validated("run-1", ["ok", "bad,id"])

    def test_dry_run_rolls_back_and_execute_commits(self):
        self.assertTrue(reset_run.build_script(False).rstrip().endswith("ROLLBACK;"))
        self.assertTrue(reset_run.build_script(True).rstrip().endswith("COMMIT;"))

    def test_script_uses_variables_not_literals(self):
        script = reset_run.build_script(True)
        self.assertIn(":'run_id'", script)
        self.assertNotIn("synthetic-run", script)
        self.assertIn("run_id = :'run_id'", script)  # never an unscoped DELETE


if __name__ == "__main__":
    unittest.main()
