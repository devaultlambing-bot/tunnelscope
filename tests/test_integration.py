"""Exercise a real local HTTP round trip; no internet access required."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from http.server import BaseHTTPRequestHandler, HTTPServer
import shutil
from threading import Thread
import unittest

from tunnelscope.cli import main
from tunnelscope.diagnostics import run_experiment
from tunnelscope.report import render_html


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        sleep(self.server.response_delay)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"TunnelScope test server")

    def log_message(self, *_args):
        pass


@unittest.skipUnless(shutil.which("curl"), "curl is not installed")
class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.server.response_delay = 0
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def test_http_round_trip_and_html_render(self):
        url = f"http://127.0.0.1:{self.server.server_port}/"
        report = run_experiment(url, samples=2, interval=0)
        self.assertEqual(report["analysis"]["summary"]["direct"]["successful"], 2)
        self.assertIn("TunnelScope", render_html(report))

    def test_cli_reports_slower_first_byte_against_baseline(self):
        args = ["--url", f"http://127.0.0.1:{self.server.server_port}/", "--samples", "2", "--interval", "0"]
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            baseline = Path(directory) / "baseline.json"
            result = Path(directory) / "result.json"
            html = Path(directory) / "result.html"
            self.assertEqual(main([*args, "--output", str(baseline)]), 0)

            self.server.response_delay = 0.18
            try:
                self.assertEqual(main([
                    *args, "--baseline", str(baseline), "--output", str(result), "--html", str(html),
                ]), 0)
            finally:
                self.server.response_delay = 0

            report = json.loads(result.read_text(encoding="utf-8"))
            stages = {item["stage"] for item in report["analysis"]["findings"]}
            self.assertIn("baseline_total", stages)
            self.assertIn("response_wait", stages)
            self.assertNotIn("none", stages)
            self.assertIn("Direct vs. baseline", html.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
