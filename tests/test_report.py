import unittest

from tunnelscope.report import render_html


class HTMLReportTests(unittest.TestCase):
    def test_html_is_self_contained_and_escapes_text(self):
        report = {
            "timestamp_utc": "2026-11-28T00:00:00Z",
            "target": "https://example.com/?q=<script>alert(1)</script>",
            "analysis": {
                "summary": {
                    "direct": {
                        "successful": 1, "attempts": 1,
                        "median_total_ms": 120.0,
                        "median_stages_ms": {
                            "dns": 10.0, "tcp_connect": 20.0,
                            "tls_handshake": 20.0, "response_wait": 60.0,
                            "transfer": 10.0,
                        },
                    }
                },
                "findings": [{"stage": "none", "reason": "No issues <detected>"}],
                "limitations": ["Not definitive <proof>"],
            },
        }
        html = render_html(report)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("No issues &lt;detected&gt;", html)
        self.assertIn("width:100.0%", html)
        self.assertIn("<!DOCTYPE html>", html)


if __name__ == "__main__":
    unittest.main()
