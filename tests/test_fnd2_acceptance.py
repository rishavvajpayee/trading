import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "docs" / "FND-2-history-purge.md"


def _gitignore_lines():
    text = (ROOT / ".gitignore").read_text()
    return [line.strip() for line in text.splitlines()]


class TestFnd2(unittest.TestCase):
    def test_AC_5_gitignore_has_env_and_binance_env(self):
        lines = _gitignore_lines()
        self.assertIn(".env", lines)
        self.assertIn("binance/.env", lines)

    def test_AC_2_scan_report_exists_with_binance_and_gmail_kinds(self):
        self.assertTrue(REPORT.exists())
        text = REPORT.read_text()
        self.assertRegex(text, r"(?im)^#+\s*.*scan")
        body = text.lower()
        self.assertIn("binance", body)
        self.assertIn("gmail", body)
        self.assertIn("redact", body)

    def test_AC_2_scan_report_has_no_secret_values(self):
        text = REPORT.read_text()
        # Binance keys are 64 alphanumerics; Gmail app passwords are 16 lowercase letters
        self.assertIsNone(re.search(r"\b[A-Za-z0-9]{64}\b", text))
        self.assertIsNone(re.search(r"\b[a-z]{16}\b", text))
        self.assertIsNone(re.search(r"\b(?:[a-z]{4} ){3}[a-z]{4}\b", text))

    def test_AC_2_scan_report_lists_findings_by_file_commit_kind(self):
        text = REPORT.read_text()
        scan = re.split(r"(?im)^#+\s*.*scan.*$", text, maxsplit=1)
        self.assertEqual(len(scan), 2, "no Scan section")
        section = re.split(r"(?m)^#+\s", scan[1], maxsplit=1)[0]
        self.assertIn("binance/.env", section)
        self.assertRegex(section, r"\b[0-9a-f]{7,40}\b")


if __name__ == "__main__":
    unittest.main()
