import contextlib
import io
import json
import tempfile
import unittest
import warnings
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import zip_size_budget


class ZipSizeBudgetTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def archive(self, filename, *entries):
        path = self.directory / filename
        with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
            for name, content in entries:
                archive.writestr(name, content)
        return path

    def run_budget(self, path, *arguments):
        output, error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            status = zip_size_budget.main([str(path), *arguments])
        return status, json.loads(output.getvalue()) if output.getvalue() else None, error.getvalue()

    def test_size_limits_are_inclusive_and_ignore_directory_entries(self):
        path = self.archive("candidate.zip", ("assets/", ""), ("assets/logo.svg", "x" * 15))
        status, report, _ = self.run_budget(path, "--max-archive-bytes", str(path.stat().st_size),
                                           "--max-uncompressed-bytes", "15")
        self.assertEqual(status, 0)
        self.assertEqual(report["member_count"], 1)
        self.assertEqual(report["archive_bytes"], path.stat().st_size)
        self.assertEqual(report["largest_members"], [{"name": "assets/logo.svg", "bytes": 15}])

    def test_exceeded_limit_has_machine_readable_details(self):
        path = self.archive("candidate.zip", ("app.js", "a" * 20))
        status, report, _ = self.run_budget(path, "--max-uncompressed-bytes", "19")
        self.assertEqual(status, 1)
        self.assertEqual(report["violations"], [{"metric": "uncompressed_bytes", "actual": 20, "maximum": 19}])

    def test_archive_growth_against_baseline(self):
        baseline = self.archive("baseline.zip")
        candidate = self.archive("candidate.zip", ("app.js", "content"))
        status, report, _ = self.run_budget(candidate, "--baseline", str(baseline), "--max-archive-growth", "0")
        self.assertEqual(status, 1)
        self.assertEqual(report["growth"]["archive_bytes"], candidate.stat().st_size - baseline.stat().st_size)
        self.assertEqual(report["growth"]["uncompressed_bytes"], 7)

    def test_uncompressed_growth_limit_is_inclusive(self):
        baseline = self.archive("baseline.zip", ("app.js", "a" * 10))
        candidate = self.archive("candidate.zip", ("app.js", "a" * 30))
        status, report, _ = self.run_budget(
            candidate, "--baseline", str(baseline), "--max-uncompressed-growth", "20"
        )
        self.assertEqual(status, 0)
        self.assertEqual(report["growth"]["uncompressed_bytes"], 20)
        self.assertEqual(report["violations"], [])

    def test_exceeded_uncompressed_growth_limit_has_machine_readable_details(self):
        baseline = self.archive("baseline.zip", ("app.js", "a" * 10))
        candidate = self.archive("candidate.zip", ("app.js", "a" * 30))
        status, report, _ = self.run_budget(
            candidate, "--baseline", str(baseline), "--max-uncompressed-growth", "19"
        )
        self.assertEqual(status, 1)
        self.assertEqual(report["violations"], [
            {"metric": "uncompressed_growth", "actual": 20, "maximum": 19},
        ])

    def test_uncompressed_growth_limit_requires_baseline_and_nonnegative_bytes(self):
        path = self.archive("candidate.zip")
        for arguments, message in (
            (("--max-uncompressed-growth", "0"), "--max-uncompressed-growth requires --baseline"),
            (("--baseline", str(path), "--max-uncompressed-growth", "-1"), "expected a nonnegative integer"),
        ):
            with self.subTest(arguments=arguments):
                error = io.StringIO()
                with contextlib.redirect_stderr(error), self.assertRaises(SystemExit) as raised:
                    zip_size_budget.main([str(path), *arguments])
                self.assertEqual(raised.exception.code, 2)
                self.assertIn(message, error.getvalue())

    def test_invalid_archive_and_duplicate_member_names_are_rejected(self):
        bad = self.directory / "bad.zip"
        bad.write_bytes(b"not a ZIP")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            duplicate = self.archive("duplicate.zip", ("a", "1"), ("a", "2"))
        for path in (bad, duplicate):
            with self.subTest(path=path):
                status, report, error = self.run_budget(path)
                self.assertEqual(status, 2)
                self.assertIsNone(report)
                self.assertTrue(error)


if __name__ == "__main__":
    unittest.main()
