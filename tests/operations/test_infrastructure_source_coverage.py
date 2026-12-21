"""Exercise the actual build-time source guard with bounded synthetic inventories."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CONTEXT = ROOT / "docker/infrastructure"
SCRIPT = CONTEXT / "verify-postgres-source-coverage.sh"
SPEC = importlib.util.spec_from_file_location("source_coverage_verifier", ROOT / "scripts/verify_infrastructure_artifacts.py")
VERIFIER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFIER)


class SourceCoverageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="threatlens-source-coverage-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.inventory = self.root / "os-packages.tsv"
        self.inventory.write_text("sample:amd64\t1.0\tamd64\tsample\t1.0\n")
        self.checksum = hashlib.sha256(self.inventory.read_bytes()).hexdigest()
        self.coverage = self.root / "postgres-source-coverage.tsv"
        self.text = (f"inventory\tlinux/amd64\t{self.checksum}\n"
                     f"inventory\tlinux/arm64\t{self.checksum}\nsource\tsample\t1.0\n")
        self.coverage.write_text(self.text)
        self.json = self.root / "postgres-source-coverage.json"
        self.json.write_text(json.dumps({"schema_version": 1,
            "inventory_sha256": {"linux/amd64": self.checksum, "linux/arm64": self.checksum},
            "sources": [{"package": "sample", "version": "1.0"}]}))

    def run_guard(self, platform="linux/amd64"):
        return subprocess.run(["sh", str(SCRIPT), str(self.inventory), str(self.coverage), str(self.json), platform],
                              capture_output=True, text=True, timeout=5)

    def test_exact_inventory_sources_emit_bound_report_verified_by_artifact_consumer(self):
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["covered"])
        self.assertEqual(report["source_tuple_count"], 1)
        (self.root / "source-coverage-report.json").write_text(result.stdout)
        VERIFIER._verify_source_coverage(self.root)
        report["source_tuple_count"] = 0
        (self.root / "source-coverage-report.json").write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            VERIFIER._verify_source_coverage(self.root)

    def test_changed_binary_inventory_or_uncovered_source_cannot_pass(self):
        self.inventory.write_text(self.inventory.read_text().replace("sample:amd64", "extra:amd64"))
        self.assertNotEqual(self.run_guard().returncode, 0)
        self.inventory.write_text("sample:amd64\t1.0\tamd64\tsample\t1.0\n")
        self.coverage.write_text(self.text.replace("source\tsample\t1.0", "source\tother\t1.0"))
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not completely covered", result.stderr)

    def test_malformed_missing_duplicate_or_unknown_coverage_records_fail(self):
        invalid = [self.text.replace("source\tsample\t1.0\n", ""),
                   self.text.replace("source\tsample\t1.0", "source\tsample\t"),
                   self.text.replace("source\tsample\t1.0", "source\tsample\tbad version"),
                   self.text + "source\tsample\t1.0\n", self.text + "unknown\tfield\n",
                   self.text.replace("linux/arm64", "linux/riscv64"),
                   self.text.replace("linux/arm64", "linux/amd64"),
                   self.text.replace(self.checksum, "invalid"),
                   self.text.replace("source\tsample\t1.0", "source\tsample\t1.0\textra")]
        for text in invalid:
            with self.subTest(text=text):
                self.coverage.write_text(text)
                self.assertNotEqual(self.run_guard().returncode, 0)

    def test_wrong_inventory_architecture_and_unsafe_input_files_fail(self):
        self.assertNotEqual(self.run_guard("linux/arm64").returncode, 0)
        original = self.json.read_bytes()
        self.json.unlink()
        self.assertNotEqual(self.run_guard().returncode, 0)
        target = self.root / "actual.json"
        target.write_bytes(original)
        self.json.symlink_to(target)
        self.assertNotEqual(self.run_guard().returncode, 0)

    def test_canonical_context_json_tsv_and_recipe_source_url_remain_synchronized(self):
        canonical = ROOT / "config/releases/postgres-source-coverage.json"
        copied = CONTEXT / canonical.name
        self.assertEqual(canonical.read_bytes(), copied.read_bytes())
        document = json.loads(copied.read_text())
        expected = "".join(f"inventory\t{platform}\t{checksum}\n"
                           for platform, checksum in sorted(document["inventory_sha256"].items()))
        expected += "".join(f"source\t{row['package']}\t{row['version']}\n" for row in document["sources"])
        self.assertEqual((CONTEXT / "postgres-source-coverage.tsv").read_text(), expected)
        recipe = (ROOT / "docker/postgres.Dockerfile").read_text()
        self.assertIn('io.threatlens.source-materials="' + document["source_asset_url"] + '"', recipe)
        self.assertIn("verify-postgres-source-coverage.sh", recipe)
        self.assertIn("source-coverage-report.json", (CONTEXT / "generate-metadata.sh").read_text())
        self.assertLess(sum(path.stat().st_size for path in CONTEXT.rglob("*") if path.is_file()), 500_000)


if __name__ == "__main__":
    unittest.main()
