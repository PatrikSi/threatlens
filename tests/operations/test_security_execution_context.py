from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security.write_execution_context import context


class ExecutionContextTests(unittest.TestCase):
    def test_requested_arm_lane_is_explicitly_emulated_not_native_hardware(self):
        result = context("linux/arm64", "x86_64")
        self.assertEqual(result["execution_mode"], "qemu-emulated")
        self.assertFalse(result["native_arm_hardware_qualified"])
        self.assertEqual(context("linux/amd64", "x86_64")["execution_mode"], "native-amd64")

    def test_unreviewed_host_target_combinations_cannot_claim_qualification(self):
        for requested, host in (("linux/arm64", "aarch64"), ("linux/riscv64", "x86_64")):
            with self.subTest(requested=requested, host=host), self.assertRaises(ValueError):
                context(requested, host)


if __name__ == "__main__":
    unittest.main()
