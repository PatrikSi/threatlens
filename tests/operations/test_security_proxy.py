from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security import verify_authenticated_proxy as proxy


class Headers:
    def __init__(self, value):
        self.value = value

    def get_all(self, name, default=None):
        return self.value if name == "Cache-Control" else default


class Response(io.BytesIO):
    status = 200

    def __init__(self, body=b"{}", cache=None):
        super().__init__(body)
        self.headers = Headers(["no-store"] if cache is None else cache)


class SecurityProxyTests(unittest.TestCase):
    def test_only_explicit_numeric_loopback_fixtures_are_accepted(self):
        self.assertEqual(proxy.loopback_origin("http://127.0.0.1:32101/"), "http://127.0.0.1:32101")
        self.assertEqual(proxy.loopback_origin("http://[::1]:32101"), "http://[::1]:32101")
        for value in ("https://127.0.0.1:32101", "http://localhost:32101", "http://example.test:32101",
                      "http://127.0.0.1", "http://127.0.0.1:32101/path", "http://127.0.0.1:32101?secret=x",
                      "http://secret@127.0.0.1:32101", "http://169.254.169.254:32101"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                proxy.loopback_origin(value)

    def test_duplicate_or_weakened_cache_headers_are_rejected(self):
        for headers in (["public"], ["no-store", "public"], [], ["no-cache"]):
            browser = proxy.Browser("http://127.0.0.1:32101")
            with patch.object(browser.opener, "open", return_value=Response(cache=headers)), self.assertRaises(
                proxy.ProbeFailure,
            ):
                browser.request("/auth/me")

    def test_response_byte_limit_is_enforced(self):
        browser = proxy.Browser("http://127.0.0.1:32101")
        with patch.object(browser.opener, "open", return_value=Response(b"x" * 1_048_577)), self.assertRaisesRegex(
            proxy.ProbeFailure, "byte budget",
        ):
            browser.request("/auth/me")

    def test_redirect_handler_never_forwards_a_session_to_another_origin(self):
        self.assertIsNone(proxy.NoRedirect().redirect_request(None, None, 302, None, None,
                                                           "https://untrusted.example.test"))

    def test_csrf_negative_case_does_not_accidentally_send_valid_header(self):
        browser = proxy.Browser("http://127.0.0.1:32101")
        browser.csrf = "fixture-csrf"
        with patch.object(browser.opener, "open", return_value=Response()) as opened:
            browser.request("/auth/logout", payload={}, method="POST", csrf=False)
        self.assertNotIn("X-csrf-token", opened.call_args.args[0].headers)


if __name__ == "__main__":
    unittest.main()
