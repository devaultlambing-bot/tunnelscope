import unittest

from tunnelscope.diagnostics import Sample, analyze, parse_curl_output, validate_proxy, validate_url


class ParsingTests(unittest.TestCase):
    def test_cumulative_timings_are_split_into_stages(self):
        sample = parse_curl_output(
            "0.010|0.060|0.120|0.220|0.250|200|93.184.215.14",
            mode="direct", returncode=0,
        )
        self.assertTrue(sample.success)
        self.assertEqual(sample.stages_ms, {
            "dns": 10.0, "tcp_connect": 50.0, "tls_handshake": 60.0,
            "response_wait": 100.0, "transfer": 30.0,
        })
        self.assertEqual(sample.total_ms, 250.0)

    def test_http_failure_is_reported(self):
        sample = parse_curl_output("0|0|0|0.1|0.2|503|1.2.3.4", mode="direct", returncode=0)
        self.assertFalse(sample.success)
        self.assertEqual(sample.http_status, 503)

    def test_failed_requests_keep_diagnostic_stage(self):
        for code, expected, timings in (
            (5, "proxy_dns", "0|0|0|0"),
            (6, "target_dns", "0|0|0|0"),
            (7, "tcp_connect", "0.01|0|0|0"),
            (28, "connection_setup_timeout", "0.01|0|0|0"),
            (28, "first_byte_timeout", "0.01|0.02|0|0"),
            (28, "transfer_timeout", "0.01|0.02|0|0.04"),
            (60, "tls_certificate", "0.01|0.02|0|0"),
        ):
            with self.subTest(code=code, expected=expected):
                sample = parse_curl_output(
                    f"{timings}|0.5|000|", mode="direct", returncode=code,
                )
                self.assertFalse(sample.success)
                self.assertEqual(sample.failure_stage, expected)
                self.assertTrue(any(f["stage"] == expected for f in analyze([sample])["findings"]))

    def test_url_validation_rejects_unsafe_input(self):
        with self.assertRaises(ValueError):
            validate_url("file:///etc/passwd")
        with self.assertRaises(ValueError):
            validate_url("https://user:secret@example.com")

    def test_proxy_validation_disallows_credentials(self):
        with self.assertRaises(ValueError):
            validate_proxy("http://user:secret@localhost:7890")


class DiagnosisTests(unittest.TestCase):
    @staticmethod
    def sample(mode, total_ms, response_wait_ms=50):
        return Sample(mode, True, 200, "1.2.3.4", {
            "dns": 10, "tcp_connect": 25, "tls_handshake": 30,
            "response_wait": response_wait_ms, "transfer": 5,
        }, total_ms)

    def test_proxy_overhead_is_detected(self):
        result = analyze([
            self.sample("direct", 100), self.sample("direct", 120),
            self.sample("proxy", 460), self.sample("proxy", 480),
        ])
        self.assertEqual(result["findings"][0]["stage"], "proxy_path")

    def test_response_wait_is_identified(self):
        result = analyze([self.sample("direct", 1600, response_wait_ms=1200)])
        self.assertTrue(any(x["stage"] == "response_wait" for x in result["findings"]))

    def test_failed_samples_are_not_used_for_median(self):
        failed = Sample("direct", False, 0, "", {}, 0, "timeout")
        result = analyze([failed, self.sample("direct", 120)])
        self.assertEqual(result["summary"]["direct"]["successful"], 1)
        self.assertEqual(result["summary"]["direct"]["median_total_ms"], 120)

    def test_icmp_loss_is_flagged_without_claiming_cause(self):
        ping = {"sent": 5, "received": 3, "loss_pct": 40.0,
                "target": "192.168.1.1", "rtt_stddev_ms": None}
        result = analyze([self.sample("direct", 100)], ping=ping)
        self.assertTrue(any(item["stage"] == "icmp_loss" for item in result["findings"]))


if __name__ == "__main__":
    unittest.main()
