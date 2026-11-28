"""Compare a saved direct-request report with the current experiment."""

from __future__ import annotations

import json
import math
from pathlib import Path

from .diagnostics import STAGE_THRESHOLDS_MS


def read_baseline(path: Path, target: str) -> dict:
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["project"] != "TunnelScope":
            raise ValueError("Expected a TunnelScope JSON report")
        if report["target"] != target:
            raise ValueError("Baseline URL must exactly match --url")

        summary = report["analysis"]["summary"]["direct"]
        attempts = summary["attempts"]
        successful = summary["successful"]
        if type(attempts) is not int or type(successful) is not int:
            raise ValueError("Baseline sample counts must be integers")
        if not 0 <= successful <= attempts or attempts == 0:
            raise ValueError("Baseline sample counts are invalid")
        if successful:
            values = [summary["median_total_ms"]]
            values.extend(summary["median_stages_ms"][stage] for stage in STAGE_THRESHOLDS_MS)
            if not all(type(value) in (int, float) and math.isfinite(value)
                       and value >= 0 for value in values):
                raise ValueError("Baseline timings must be finite, nonnegative numbers")
        return summary
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("Baseline is missing a valid direct-request summary") from exc


def compare_baseline(before: dict, current: dict) -> list[dict[str, str]]:
    after = current["direct"]
    findings = []
    before_rate = before["successful"] / before["attempts"]
    after_rate = after["successful"] / after["attempts"]
    if after_rate < before_rate:
        findings.append({
            "level": "warning",
            "stage": "baseline_success_rate",
            "reason": (f"Direct HTTP success fell from {before['successful']}/{before['attempts']} "
                       f"to {after['successful']}/{after['attempts']}"),
        })

    if not before["successful"] or not after["successful"]:
        findings.append({
            "level": "info",
            "stage": "baseline_timing_unavailable",
            "reason": "Timing comparison requires a successful direct request in each run",
        })
        return findings

    old_total = before["median_total_ms"]
    new_total = after["median_total_ms"]
    total_delta = new_total - old_total
    findings.append({
        "level": "warning" if total_delta >= 50 and new_total >= old_total * 1.5 else "info",
        "stage": "baseline_total",
        "reason": f"Direct median total: {old_total:.1f} -> {new_total:.1f} ms ({total_delta:+.1f} ms)",
    })

    old_stages = before["median_stages_ms"]
    new_stages = after["median_stages_ms"]
    deltas = [(stage, new_stages[stage] - old_stages[stage]) for stage in STAGE_THRESHOLDS_MS]
    for stage, delta in sorted(deltas, key=lambda item: item[1], reverse=True):
        if delta >= 50 and new_stages[stage] >= old_stages[stage] * 1.5:
            findings.append({
                "level": "warning",
                "stage": stage,
                "reason": (f"Direct vs. baseline: {old_stages[stage]:.1f} -> "
                           f"{new_stages[stage]:.1f} ms ({delta:+.1f} ms)"),
            })
    return findings
