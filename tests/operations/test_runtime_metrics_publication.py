"""Network-free textfile tests. Docker is a private executable fixture."""
import os
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

WRAPPER = Path(__file__).resolve().parents[2] / "scripts/operations/publish_runtime_metrics.sh"
OBSERVED = str(int(time.time()))
SAMPLE = Path(__file__).with_name("runtime_metrics_sample.prom").read_text().replace("1777777777", OBSERVED)


class RuntimePublicationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.output = self.root / "threatlens-runtime-site-a.prom"
        self.output.write_text("last known good\n")
        docker = self.root / "docker"
        docker.write_text("""#!/bin/sh
test "$*" = "compose -p demo exec -T api python -m scripts.operational_metrics --deployment site-a" || exit 99
printf '%s' "$SAMPLE"
exit "$RESULT"
""")
        docker.chmod(0o700)

    def publish(self, sample, status=0):
        result = subprocess.run(
            [str(WRAPPER), "demo", "site-a", str(self.root)],
            check=False, capture_output=True, timeout=10,
            env={"PATH": str(self.root) + os.pathsep + os.defpath, "SAMPLE": sample, "RESULT": str(status)},
        )
        self.assertEqual(list(self.root.glob(".threatlens-runtime.*")), [])
        self.assertFalse(result.stdout)
        return result.returncode

    def test_complete_scrape_replaces_old_file_with_restricted_mode(self):
        self.assertEqual(self.publish(SAMPLE), 0)
        self.assertEqual(self.output.read_text(), SAMPLE)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o640)

    def test_invalid_or_failed_output_preserves_previous_observation(self):
        alert = 'threatlens_credentials{deployment="site-a",kind="webhook_auth",state="unknown_age"} 2'
        self.assertIn(alert, SAMPLE)
        for data, status in (
            (SAMPLE.replace(alert + "\n", ""), 0),
            (SAMPLE.replace(alert, alert.replace("unknown_age", "current")), 0),
            (SAMPLE.replace("ai-reports-v2", "unknown"), 0),
            (SAMPLE.replace("unknown_age", "unknown"), 0),
            (SAMPLE.replace('kind="poll"', 'kind="unknown"'), 0),
            (SAMPLE.replace(OBSERVED, "9999999999"), 0),
            (SAMPLE.replace(OBSERVED, "177777777"), 0),
            (SAMPLE.rstrip(), 0),
            (SAMPLE.split("\n", 1)[1], 0),
            (SAMPLE, 1),
            (SAMPLE.split("threatlens_runtime_observed_seconds")[0], 0),
            (SAMPLE.splitlines()[-1] + "\n", 0),
            (SAMPLE.replace("site-a", "other"), 0),
            (SAMPLE.replace("614", "unknown"), 0),
            (SAMPLE + '{"credentials": []}\n', 0),
            (SAMPLE.replace('kind="poll"', 'email="private@example.test"'), 0),
        ):
            with self.subTest(data=data, status=status):
                self.assertNotEqual(self.publish(data, status), 0)
                self.assertEqual(self.output.read_text(), "last known good\n")
