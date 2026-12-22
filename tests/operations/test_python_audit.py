"""Release-specific disposition for a completed strict Python audit."""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security import run_python_audit as audit

sys.path.pop(0)
TODAY = date(2026, 12, 22)
CVE = {"id": "CVE-2026-137940", "fix_versions": []}
PILLOW = {"name": "pillow", "version": "13.0.0", "vulns": [CVE]}
FINDING = {"dependencies": [PILLOW], "fixes": []}
CLEAN = {"dependencies": [{**PILLOW, "vulns": []}], "fixes": []}


class AuditTests(unittest.TestCase):
    def setUp(self):
        capture = redirect_stdout(io.StringIO())
        self.output = capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)

    def test_only_accepted_finding_emits_disposition(self):
        self.assertTrue(audit.assess(FINDING, 1, "2.4.0", TODAY))
        self.assertIn(CVE["id"], self.output.getvalue())
        self.assertFalse(audit.assess(CLEAN, 0, "2.4.1", audit.EXPIRES))
        for status, version, today in (
            (0, "2.4.0", TODAY),
            (124, "2.4.0", TODAY),
            (1, "2.4.1", TODAY),
            (1, "2.4.0", date(2027, 1, 22)),
        ):
            with self.assertRaises(ValueError):
                audit.assess(FINDING, status, version, today)

    def test_other_reports_block_publication(self):
        for package in (
            {**PILLOW, "name": "other"},
            {**PILLOW, "version": "12.0.0"},
            {**PILLOW, "vulns": [CVE, CVE]},
            {**PILLOW, "vulns": [{**CVE, "id": "other"}]},
            {**PILLOW, "vulns": [{**CVE, "fix_versions": ["13.0.1"]}]},
            {**PILLOW, "skip_reason": "unavailable"},
        ):
            with self.assertRaises(ValueError):
                audit.assess({**FINDING, "dependencies": [package]}, 1, "2.4.0", TODAY)
        for report in (
            CLEAN,
            {**FINDING, "fixes": [1]},
            {**FINDING, "dependencies": []},
        ):
            with self.assertRaises(ValueError):
                audit.assess(report, 1, "2.4.0", TODAY)

    def test_strict_commands_and_fresh_complete_output_required(self):
        with patch.object(audit.subprocess, "run") as run:
            with self.assertRaises(SystemExit):
                audit.main([*audit.INSTALLED, "--ignore-vuln", CVE["id"]])
            run.assert_not_called()
            for payload in (b"", b"bad", b"{}", b"null", json.dumps(CLEAN).encode()):
                run.return_value.stdout = payload
                run.return_value.returncode = 1
                with self.assertRaises(SystemExit):
                    audit.main(audit.LOCKED)
            run.return_value.returncode = 0
            for command in (audit.LOCKED, audit.INSTALLED):
                self.assertEqual(audit.main(command), 0)
                self.assertEqual(
                    run.call_args.args[0],
                    [sys.executable, *command, "--format", "json"],
                )
