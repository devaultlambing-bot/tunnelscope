"""Command-line interface for reproducible latency diagnostics."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from .baseline import compare_baseline, read_baseline
from .diagnostics import run_experiment, to_json
from .report import render_html


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diagnose slow HTTP stages and proxy overhead")
    parser.add_argument("--url", default="https://example.com", help="HTTP(S) test URL")
    parser.add_argument("--proxy", help="Optional proxy URL, e.g. http://127.0.0.1:7890")
    parser.add_argument("--samples", type=int, default=3, help="Number of direct/proxy pairs (1-100)")
    parser.add_argument("--timeout", type=float, default=10, help="Per-request timeout in seconds")
    parser.add_argument("--interval", type=float, default=0.3, help="Pause between pairs in seconds")
    parser.add_argument("--ping-target", help="Optional IPv4 gateway/target for ICMP probes")
    parser.add_argument("--ping-samples", type=int, default=5, help="ICMP probes (1-100)")
    parser.add_argument("--baseline", type=Path, help="Compare with a saved JSON run of the same URL")
    parser.add_argument("--output", type=Path, help="Write JSON report to this path")
    parser.add_argument("--html", type=Path, help="Write an offline HTML diagnostics report")
    args = parser.parse_args(argv)

    try:
        if args.baseline and args.output and args.baseline.resolve() == args.output.resolve():
            raise ValueError("Use a different --output path to preserve the baseline")
        if args.baseline and args.html and args.baseline.resolve() == args.html.resolve():
            raise ValueError("Use a different --html path to preserve the baseline")
        baseline = read_baseline(args.baseline, args.url) if args.baseline else None
        report = run_experiment(args.url, samples=args.samples, timeout=args.timeout,
                                proxy=args.proxy, interval=args.interval,
                                ping_target=args.ping_target, ping_samples=args.ping_samples)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    analysis = report["analysis"]
    if baseline is not None:
        report["baseline_direct"] = baseline
        comparison = compare_baseline(baseline, analysis["summary"])
        if any(finding["level"] == "warning" for finding in comparison):
            analysis["findings"] = [
                finding for finding in analysis["findings"] if finding["stage"] != "none"
            ]
        analysis["findings"].extend(comparison)
        analysis["limitations"].append(
            "Baseline comparisons need the same network and endpoint. VPN state is set by the user."
        )
    print(f"TunnelScope v{report['version']} | {report['target']}")
    for mode, info in analysis["summary"].items():
        median = info["median_total_ms"]
        print(f"  {mode}: {info['successful']}/{info['attempts']} succeeded | "
              f"median {median if median is not None else 'N/A'} ms")
        if info["median_stages_ms"]:
            print("    " + " | ".join(f"{name}={time_ms}ms"
                                     for name, time_ms in info["median_stages_ms"].items()))
    for finding in analysis["findings"]:
        print(f"  [{finding['level']}] {finding['stage']}: {finding['reason']}")
    if "ping" in report:
        ping = report["ping"]
        loss = f"{ping['loss_pct']}%" if ping["loss_pct"] is not None else "N/A"
        print(f"  ping {ping['target']}: {ping['received']}/{ping['sent']} replies "
              f"| loss {loss} | median RTT {ping['median_rtt_ms']} ms")

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(to_json(report) + "\n", encoding="utf-8")
        print(f"Saved report: {args.output}")
    if args.html:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(render_html(report), encoding="utf-8")
        print(f"Saved HTML: {args.html}")

    if all(not sample["success"] for sample in report["samples"]):
        print("All requests failed. Check curl, connectivity, URL, and proxy configuration.", file=sys.stderr)
        return 1
    return 0
