from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security.write_execution_context import context


class ExecutionContextTests(unittest.TestCase):
    def test_matching_native_architectures_do_not_replace_actual_transition_qualification(self):
        for requested, host, mode in (("linux/amd64", "x86_64", "native-amd64"),
                                      ("linux/amd64", "AMD64", "native-amd64"),
                                      ("linux/arm64", "aarch64", "native-arm64"),
                                      ("linux/arm64", "ARM64", "native-arm64")):
            with self.subTest(requested=requested, host=host):
                result = context(requested, host)
                self.assertEqual(result["execution_mode"], mode)
                self.assertFalse(result["native_arm_hardware_qualified"])
                self.assertIn("actual server transition results must also pass", result["scope"])

    def test_unreviewed_host_target_combinations_cannot_claim_qualification(self):
        for requested, host in (("linux/arm64", "x86_64"), ("linux/amd64", "aarch64"),
                                ("linux/riscv64", "x86_64"), ("linux/arm64", "armv7l"),
                                ("linux/amd64", "unreviewed")):
            with self.subTest(requested=requested, host=host), self.assertRaises(ValueError):
                context(requested, host)


if __name__ == "__main__":
    unittest.main()
