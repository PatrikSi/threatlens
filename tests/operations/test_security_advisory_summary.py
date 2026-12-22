import unittest

from scripts.security.advisory_summary import summary


class AdvisorySummaryTests(unittest.TestCase):
    def test_scanner_text_and_dispositions_do_not_hide_matches(self):
        row = dict(severity="HIGH", fixed_version="", blocking=False, package="untrusted")
        report = summary({"findings": [row, dict(row, fixed_version="2", blocking=True),
                                      dict(row, fixed_version="1")]})
        self.assertIn("| HIGH | 2 | 1 | 1 |", report)
        self.assertNotIn("untrusted", report)
        self.assertIn("| CRITICAL | 0 | 0 | 0 |", report)

    def test_missing_or_unrecognized_evidence_cannot_report_success(self):
        with self.assertRaises(KeyError):
            summary({})
        with self.assertRaises(ValueError):
            summary({"findings": [{"severity": "omitted"}]})
