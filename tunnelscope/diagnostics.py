"""Measure HTTP connection stages using curl's documented timing fields.

The measurement is application-level: it cannot prove where a remote path is
slow, or bypass a system VPN / TUN interface. It makes no shell invocations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from collections import Counter
from datetime import datetime, timezone
import json
import math
import os
import statistics
import subprocess
import time
from urllib.parse import urlsplit

from . import __version__
from .connectivity import probe_ping, validate_ping_target


TIMING_FIELDS = (
    "time_namelookup",
    "time_connect",
    "time_appconnect",
    "time_starttransfer",
    "time_total",
    "http_code",
    "remote_ip",
)
WRITE_OUT_FORMAT = "|".join(f"%{{{field}}}" for field in TIMING_FIELDS)
STAGE_THRESHOLDS_MS = {
    "dns": 200,
    "tcp_connect": 400,
    "tls_handshake": 500,
    "response_wait": 1000,
    "transfer": 1000,
}
CURL_FAILURE_STAGES = {
    5: "proxy_dns",
    6: "target_dns",
    7: "tcp_connect",
    18: "transfer",
    35: "tls_handshake",
    60: "tls_certificate",
    97: "proxy_handshake",
}


@dataclass(frozen=True)
class Sample:
    mode: str
    success: bool
    http_status: int
    remote_ip: str
    stages_ms: dict[str, float]
    total_ms: float
    error: str | None = None
    failure_stage: str | None = None


def validate_url(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Target must be a complete http:// or https:// URL")
    if parsed.username or parsed.password:
        raise ValueError("Target URLs with credentials are not supported")
    return url


def validate_proxy(proxy: str) -> str:
    parsed = urlsplit(proxy)
    if parsed.scheme not in {"http", "https", "socks5", "socks5h"}:
        raise ValueError("Proxy must use http, https, socks5 or socks5h")
    if not parsed.hostname or not parsed.port:
        raise ValueError("Proxy must specify a host and port")
    if parsed.username or parsed.password:
        raise ValueError("Do not include proxy credentials in the command line")
    return proxy


def parse_curl_output(output: str, *, mode: str, returncode: int, stderr: str = "") -> Sample:
    """Parse one machine-readable curl timing line into non-cumulative stages."""
    parts = output.strip().split("|", len(TIMING_FIELDS) - 1)
    if len(parts) != len(TIMING_FIELDS):
        raise ValueError("curl did not return the expected timing fields")

    dns, connect, tls, first_byte, total = (max(0.0, float(value)) for value in parts[:5])
    status = int(parts[5])
    remote_ip = parts[6]

    # curl timings are cumulative from request start; subtract earlier stages.
    # Under a proxy, DNS may be performed remotely and time_namelookup can be 0.
    stages = {
        "dns": round(dns * 1000, 2),
        "tcp_connect": round(max(0.0, connect - dns) * 1000, 2),
        "tls_handshake": round(max(0.0, tls - connect) * 1000, 2),
        "response_wait": round(max(0.0, first_byte - max(tls, connect)) * 1000, 2),
        "transfer": round(max(0.0, total - first_byte) * 1000, 2),
    }
    successful_http = 200 <= status < 400
    failure_stage = None
    error = None
    if returncode:
        error = stderr.strip()[:250] or f"curl exit code {returncode}"
        failure_stage = CURL_FAILURE_STAGES.get(returncode, "curl_error")
        if returncode == 28:
            if first_byte > 0:
                failure_stage = "transfer_timeout"
            elif not connect:
                failure_stage = "connection_setup_timeout"
            else:
                failure_stage = "first_byte_timeout"
    elif not successful_http:
        error = f"HTTP status {status}"
        failure_stage = "http_status"
    return Sample(
        mode=mode,
        success=returncode == 0 and successful_http,
        http_status=status,
        remote_ip=remote_ip,
        stages_ms=stages,
        total_ms=round(total * 1000, 2),
        error=error,
        failure_stage=failure_stage,
    )


def probe_http(url: str, *, timeout: float = 10.0, proxy: str | None = None) -> Sample:
    validate_url(url)
    if proxy is not None:
        validate_proxy(proxy)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")

    mode = "proxy" if proxy else "direct"
    command = [
        "curl", "--disable", "--globoff", "-sS", "--output", os.devnull,
        "--write-out", WRITE_OUT_FORMAT,
        "--connect-timeout", str(timeout),
        "--max-time", str(timeout),
    ]
    if proxy:
        # Explicit proxy mode must not be bypassed by an inherited NO_PROXY.
        command.extend(["--noproxy", "", "--proxy", proxy])
    else:
        # Avoid an inherited HTTP(S)_PROXY environment setting. System VPN
        # interfaces may still intercept the resulting network traffic.
        command.extend(["--noproxy", "*"])
    command.extend(["--url", url])

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
            timeout=timeout + 3,
        )
        return parse_curl_output(
            result.stdout, mode=mode,
            returncode=result.returncode, stderr=result.stderr,
        )
    except FileNotFoundError:
        return Sample(mode, False, 0, "", {}, 0.0, "curl is unavailable", "curl_unavailable")
    except subprocess.TimeoutExpired:
        return Sample(mode, False, 0, "", {}, 0.0, "curl process timed out", "process_timeout")
    except ValueError as exc:
        return Sample(mode, False, 0, "", {}, 0.0, str(exc), "invalid_timings")


def analyze(samples: list[Sample], *, ping: dict | None = None) -> dict:
    """Return evidence-based heuristics, not definitive root-cause claims."""
    grouped = {
        mode: [s for s in samples if s.mode == mode and s.success]
        for mode in ("direct", "proxy")
    }
    counts = {mode: sum(s.mode == mode for s in samples) for mode in grouped}
    summary: dict[str, dict] = {}
    for mode, successful in grouped.items():
        if not counts[mode]:
            continue
        summary[mode] = {
            "attempts": counts[mode],
            "successful": len(successful),
            "median_total_ms": round(statistics.median(s.total_ms for s in successful), 2)
            if successful else None,
            "median_stages_ms": {
                stage: round(statistics.median(s.stages_ms[stage] for s in successful), 2)
                for stage in STAGE_THRESHOLDS_MS
            } if successful else {},
        }

    findings: list[dict[str, str]] = []
    direct = summary.get("direct", {})
    proxy = summary.get("proxy", {})

    if counts["direct"] and not grouped["direct"]:
        findings.append({"level": "warning", "stage": "direct", "reason": "All direct HTTP requests failed"})
    if counts["proxy"] and not grouped["proxy"]:
        findings.append({"level": "warning", "stage": "proxy", "reason": "All proxied HTTP requests failed"})

    for mode in summary:
        failures = Counter(
            sample.failure_stage for sample in samples
            if sample.mode == mode and not sample.success and sample.failure_stage
        )
        for stage, count in failures.most_common():
            label = stage.replace("_", " ")
            findings.append({
                "level": "warning",
                "stage": stage,
                "reason": f"{mode}: {count}/{counts[mode]} requests reported {label}",
            })

    if ping is not None and ping.get("available", True) and ping["sent"] >= 3 and ping["loss_pct"] >= 20:
        findings.append({
            "level": "warning", "stage": "icmp_loss",
            "reason": (f"{ping['loss_pct']}% ICMP probes did not receive replies from "
                       f"{ping['target']}; some hosts intentionally restrict ICMP"),
        })
    if ping is not None and ping["rtt_stddev_ms"] is not None and ping["rtt_stddev_ms"] >= 50:
        findings.append({
            "level": "warning", "stage": "icmp_variability",
            "reason": f"ICMP response-time standard deviation is {ping['rtt_stddev_ms']} ms",
        })
    if ping is not None and not ping.get("available", True):
        findings.append({
            "level": "info", "stage": "icmp_unavailable",
            "reason": "The ping command is unavailable; no ICMP loss conclusion can be drawn",
        })

    a, b = direct.get("median_total_ms"), proxy.get("median_total_ms")
    if a is not None and b is not None and b - a >= 150 and b >= 1.8 * max(a, 1):
        findings.append({
            "level": "warning", "stage": "proxy_path",
            "reason": f"Proxy median is {b - a:.1f} ms slower than direct; this does not isolate a specific hop",
        })

    for mode, info in summary.items():
        for stage, value in info["median_stages_ms"].items():
            threshold = STAGE_THRESHOLDS_MS[stage]
            if value >= threshold:
                context = " (includes proxy setup where applicable)" if mode == "proxy" else ""
                findings.append({
                    "level": "warning",
                    "stage": stage,
                    "reason": (f"{mode}: median {stage} time {value:.1f} ms exceeds "
                               f"{threshold} ms{context}"),
                })

    if not findings:
        findings.append({
            "level": "info", "stage": "none",
            "reason": "No obvious anomaly under the initial heuristic thresholds",
        })

    return {
        "summary": summary,
        "findings": findings,
        "limitations": [
            "Stage timings identify slow phases, not a definitive upstream root cause.",
            "Direct mode bypasses curl proxy settings, but not an OS VPN/TUN interface.",
            "Proxy DNS timing may be hidden by remote DNS resolution.",
            "ICMP responses may be blocked or deprioritized by intermediate devices.",
            "Thresholds are illustrative; compare repeated measurements and local baselines.",
        ],
    }


def run_experiment(url: str, *, samples: int = 3, timeout: float = 10.0,
                   proxy: str | None = None, interval: float = 0.3,
                   ping_target: str | None = None, ping_samples: int = 5) -> dict:
    validate_url(url)
    if proxy:
        validate_proxy(proxy)
    if not 1 <= samples <= 100:
        raise ValueError("samples must be between 1 and 100")
    if not math.isfinite(interval) or interval < 0:
        raise ValueError("interval must be finite and nonnegative")
    if ping_target is not None:
        validate_ping_target(ping_target)
        if not 1 <= ping_samples <= 100:
            raise ValueError("ping_samples must be between 1 and 100")

    results: list[Sample] = []
    for index in range(samples):
        # Interleave direct and proxy requests to reduce time-of-day bias.
        results.append(probe_http(url, timeout=timeout))
        if proxy:
            results.append(probe_http(url, timeout=timeout, proxy=proxy))
        if index < samples - 1:
            time.sleep(interval)

    ping_result = probe_ping(ping_target, samples=ping_samples, timeout=min(timeout, 3.0)) if ping_target else None
    report = {
        "project": "TunnelScope",
        "version": __version__,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "target": url,
        "samples": [asdict(sample) for sample in results],
        "analysis": analyze(results, ping=ping_result),
    }
    if ping_result is not None:
        report["ping"] = ping_result
    return report


def to_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2)
