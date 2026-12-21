"""Exercise the SDK fixture's exact client version fence without a network."""
from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("infrastructure_mcp_sdk", ROOT / "scripts/verify_mcp_proxy.py")
proxy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proxy)


class InfrastructureSDKTests(unittest.TestCase):
    def test_exact_requested_sdk_is_required_before_any_network_call(self):
        modules = {name: ModuleType(name) for name in ("mcp", "httpx2", "mcp.client", "mcp.client.streamable_http")}
        modules["mcp.client.streamable_http"].streamable_http_client = None
        for observed, requested, succeeds in (("2.4.0", "2.4.0", True), ("2.3.0", "2.3.0", True),
                                                ("2.3.0", "2.4.0", False), ("2.4.1", "2.4.0", False)):
            calls = []

            def no_network(coroutine, calls=calls):
                calls.append(True)
                coroutine.close()

            with self.subTest(observed=observed, requested=requested), patch.dict(sys.modules, modules), \
                    patch("importlib.metadata.version", return_value=observed), \
                    patch("sys.stdin", io.StringIO(json.dumps({"sdk_version": requested}))), \
                    patch("asyncio.run", side_effect=no_network):
                if succeeds:
                    exec(proxy.SDK, {})
                    self.assertEqual(calls, [True])
                else:
                    with self.assertRaisesRegex(RuntimeError, "SDK version differs"):
                        exec(proxy.SDK, {})
                    self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
