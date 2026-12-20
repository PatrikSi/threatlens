"""Keep reviewed scanner exceptions narrow and their actual canary meaningful."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/security"))
import verify_secret_scanner as scanner

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / ".gitleaks.toml"


class ScannerExceptionTests(unittest.TestCase):
    def test_only_exact_three_paths_and_identifier_line_are_allowed(self):
        settings = tomllib.loads(CONFIG.read_text())
        scanner.validate_config(CONFIG)
        self.assertEqual(settings["extend"], {"useDefault": True})
        exception = next(row for row in settings["rules"][0]["allowlists"]
                         if "retained observer" in row["description"])
        self.assertEqual(exception["condition"], "AND")
        self.assertEqual(exception["regexTarget"], "line")
        self.assertEqual(set(exception["paths"]), {"^" + re.escape(path).replace(r"\-", "-") + "$"
                                                  for path in scanner.OBSERVER_PATHS})
        self.assertEqual(exception["regexes"], [r"^\s*artifact\s*,\s*port\s*,\s*age\s*,\s*listening\s*,\s*driver\s*,\s*api_directory\s*,\s*creation\s*=\s*found\s*$"])
        pattern = re.compile(exception["regexes"][0])
        for line in (scanner.OBSERVER_LINE, scanner.OBSERVER_LINE.replace(",", " , \t").replace("=", " = ")):
            self.assertIsNotNone(pattern.fullmatch(line))
        for line in (scanner.OBSERVER_LINE + ' # api_key = "inactive"', scanner.OBSERVER_LINE + "; other=found",
                     scanner.OBSERVER_LINE.replace("found", '"found"'), scanner.OBSERVER_LINE.replace("creation", "other"),
                     'api_key = "inactive"'):
            with self.subTest(line=line):
                self.assertIsNone(pattern.fullmatch(line))
        for path in ("other/observer-v3.py.txt", scanner.OBSERVER_PATHS[0] + ".bak",
                     scanner.OBSERVER_PATHS[0].replace("observer-v3", "observer-v4")):
            self.assertFalse(any(re.fullmatch(expression, path) for expression in exception["paths"]))

    def run_canary(self, findings, status=1):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "result.json"
            def simulated_scan(*, repository, executable, output, base, history):
                self.assertTrue(history)
                self.assertIsNone(base)
                for path in scanner.OBSERVER_PATHS:
                    lines = (repository / path).read_text().splitlines()
                    self.assertEqual(lines[0], scanner.OBSERVER_LINE)
                    self.assertTrue(lines[1].startswith('api_key = "'))
                api_lines = (repository / "docs/reference/api.md").read_text().splitlines()
                self.assertIn("openapi-sha256:", api_lines[0])
                output.write_text(json.dumps({"findings": findings}))
                return status
            with patch.object(scanner, "scan", side_effect=simulated_scan):
                scanner.verify("unused-unit-scanner", CONFIG, output)
            return json.loads(output.read_text())

    def expected(self):
        return [{"File": path, "StartLine": 2} for path in ("docs/reference/api.md", *scanner.OBSERVER_PATHS)]

    def test_canary_requires_all_same_path_credentials_and_original_contract_marker(self):
        result = self.run_canary(self.expected())
        self.assertTrue(result["passed"])
        self.assertIn("same-observer-path-canaries-detected", result["checks"])
        for findings in (self.expected()[:-1], self.expected() + [{"File": scanner.OBSERVER_PATHS[0], "StartLine": 1}],
                         [{**row, "StartLine": 1} for row in self.expected()]):
            with self.subTest(findings=findings), self.assertRaises(RuntimeError):
                self.run_canary(findings)


if __name__ == "__main__":
    unittest.main()
