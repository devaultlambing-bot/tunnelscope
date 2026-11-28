import subprocess
import unittest
from unittest import mock

from tunnelscope.connectivity import PingSample, ping_once, probe_ping, validate_ping_target


class PingTests(unittest.TestCase):
    def test_ipv4_only(self):
        self.assertEqual(validate_ping_target("192.168.1.1"), "192.168.1.1")
        for target in ("-c", "example.com", "::1", "999.0.0.1"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                validate_ping_target(target)

    @mock.patch("tunnelscope.connectivity.platform.system", return_value="Linux")
    @mock.patch("tunnelscope.connectivity.subprocess.run")
    def test_unix_ping_parses_reply(self, run, _system):
        run.return_value = subprocess.CompletedProcess(
            ["ping"], 0, "64 bytes from 192.168.1.1: time=12.3 ms", ""
        )
        result = ping_once("192.168.1.1")
        self.assertTrue(result.success)
        self.assertEqual(result.latency_ms, 12.3)
        self.assertEqual(run.call_args.args[0], ["ping", "-c", "1", "192.168.1.1"])

    @mock.patch("tunnelscope.connectivity.platform.system", return_value="Windows")
    @mock.patch("tunnelscope.connectivity.subprocess.run")
    def test_windows_ping_parses_reply(self, run, _system):
        run.return_value = subprocess.CompletedProcess(["ping"], 0, "Reply time<1ms", "")
        result = ping_once("10.0.0.1", timeout=2)
        self.assertEqual(result.latency_ms, 1.0)
        self.assertEqual(run.call_args.args[0], ["ping", "-n", "1", "-w", "2000", "10.0.0.1"])

    @mock.patch("tunnelscope.connectivity.subprocess.run", side_effect=subprocess.TimeoutExpired("ping", 1))
    def test_timeout_is_a_failed_probe(self, _run):
        result = ping_once("1.1.1.1")
        self.assertFalse(result.success)
        self.assertIsNone(result.latency_ms)

    @mock.patch("tunnelscope.connectivity.ping_once")
    def test_packet_loss_and_variability(self, once):
        once.side_effect = [
            PingSample(True, 10), PingSample(False, None), PingSample(True, 20),
            PingSample(True, 30), PingSample(False, None),
        ]
        result = probe_ping("192.168.1.1", samples=5)
        self.assertEqual(result["loss_pct"], 40.0)
        self.assertEqual(result["median_rtt_ms"], 20.0)
        self.assertEqual(result["received"], 3)

    @mock.patch("tunnelscope.connectivity.ping_once", return_value=PingSample(False, None, "ping command unavailable"))
    def test_missing_ping_is_not_misreported_as_packet_loss(self, _once):
        result = probe_ping("127.0.0.1", samples=3)
        self.assertFalse(result["available"])
        self.assertIsNone(result["loss_pct"])
        self.assertEqual(result["sent"], 0)


if __name__ == "__main__":
    unittest.main()
