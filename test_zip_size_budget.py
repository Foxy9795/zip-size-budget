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

    def test_member_limit_is_inclusive_and_uses_uncompressed_sizes(self):
        path = self.archive("candidate.zip", ("assets/", "x" * 1001), ("assets/logo.svg", "x" * 1000))
        status, report, _ = self.run_budget(path, "--max-member-bytes", "1000")
        self.assertEqual(status, 0)
        self.assertEqual(report["violations"], [])

        status, report, _ = self.run_budget(path, "--max-member-bytes", "999")
        self.assertEqual(status, 1)
        self.assertEqual(report["violations"], [
            {"metric": "member_bytes", "name": "assets/logo.svg", "actual": 1000, "maximum": 999}
        ])

    def test_member_violations_are_sorted_and_not_limited_to_ten(self):
        entries = [(f"{n}.txt", "x") for n in reversed(range(10))]
        path = self.archive("candidate.zip", *entries, ("z.txt", "xx"), ("empty", ""))
        status, report, _ = self.run_budget(path, "--max-member-bytes", "0")
        self.assertEqual(status, 1)
        self.assertEqual(len(report["largest_members"]), 10)
        self.assertEqual([item["name"] for item in report["violations"]],
                         ["z.txt"] + [f"{n}.txt" for n in range(10)])

    def test_member_and_total_limits_both_report_violations(self):
        path = self.archive("candidate.zip", ("app.js", "abc"))
        status, report, _ = self.run_budget(path, "--max-member-bytes", "2",
                                           "--max-uncompressed-bytes", "1")
        self.assertEqual(status, 1)
        self.assertCountEqual([v["metric"] for v in report["violations"]],
                              ["member_bytes", "uncompressed_bytes"])

    def test_negative_member_limit_is_rejected(self):
        with self.assertRaises(SystemExit) as error:
            self.run_budget(self.archive("candidate.zip"), "--max-member-bytes", "-1")
        self.assertEqual(error.exception.code, 2)

    def test_archive_growth_against_baseline(self):
        baseline = self.archive("baseline.zip")
        candidate = self.archive("candidate.zip", ("app.js", "content"))
        status, report, _ = self.run_budget(candidate, "--baseline", str(baseline), "--max-archive-growth", "0")
        self.assertEqual(status, 1)
        self.assertEqual(report["growth"]["archive_bytes"], candidate.stat().st_size - baseline.stat().st_size)
        self.assertEqual(report["growth"]["uncompressed_bytes"], 7)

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
