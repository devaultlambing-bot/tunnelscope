"""Optional ICMP reachability measurements (separate from HTTP timings)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import ipaddress
import platform
import re
import statistics
import subprocess


_PING_TIME = re.compile(r"\btime\s*[=<]\s*(\d+(?:[.,]\d+)?)\s*ms\b", re.I)


@dataclass(frozen=True)
class PingSample:
    success: bool
    latency_ms: float | None
    error: str | None = None


def validate_ping_target(target: str) -> str:
    """Accept only IPv4 literals so ICMP measurements never depend on DNS."""
    try:
        ipaddress.IPv4Address(target)
    except ipaddress.AddressValueError as exc:
        raise ValueError("--ping-target must be an IPv4 address, such as 192.168.1.1") from exc
    return target


def ping_once(target: str, *, timeout: float = 3.0) -> PingSample:
    validate_ping_target(target)
    if timeout <= 0:
        raise ValueError("ping timeout must be positive")

    if platform.system() == "Windows":
        command = ["ping", "-n", "1", "-w", str(int(timeout * 1000)), target]
    else:
        command = ["ping", "-c", "1", target]

    try:
        result = subprocess.run(
            command, capture_output=True, text=True, errors="replace",
            check=False, timeout=timeout + 0.5,
        )
    except FileNotFoundError:
        return PingSample(False, None, "ping command unavailable")
    except subprocess.TimeoutExpired:
        return PingSample(False, None, "ping timed out")

    output = result.stdout + "\n" + result.stderr
    match = _PING_TIME.search(output)
    if result.returncode != 0:
        return PingSample(False, None, "No ICMP reply (or ping failed)")
    return PingSample(True, float(match.group(1).replace(",", ".")) if match else None)


def probe_ping(target: str, *, samples: int = 5, timeout: float = 3.0) -> dict:
    validate_ping_target(target)
    if not 1 <= samples <= 100:
        raise ValueError("ping samples must be between 1 and 100")

    replies = [ping_once(target, timeout=timeout) for _ in range(samples)]
    available = not all(p.error == "ping command unavailable" for p in replies)
    measured = [p.latency_ms for p in replies if p.latency_ms is not None]
    received = sum(p.success for p in replies)
    return {
        "target": target,
        "available": available,
        "sent": samples if available else 0,
        "received": received,
        "loss_pct": round(100 * (samples - received) / samples, 1) if available else None,
        "median_rtt_ms": round(statistics.median(measured), 2) if measured else None,
        "rtt_stddev_ms": round(statistics.stdev(measured), 2) if len(measured) > 1 else None,
        "samples": [asdict(p) for p in replies],
        "note": ("ICMP can be filtered or deprioritized; loss does not prove general traffic loss."
                 if available else "The ping command is not installed; ICMP loss was not measured."),
    }
