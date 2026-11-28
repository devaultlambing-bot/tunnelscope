"""Portable dependency-free HTML report, with all user data escaped."""

from __future__ import annotations

from html import escape


_STAGES = ("dns", "tcp_connect", "tls_handshake", "response_wait", "transfer")


def render_html(report: dict) -> str:
    summary = report["analysis"]["summary"]
    findings = report["analysis"]["findings"]
    maxima = [v for item in summary.values() for v in item["median_stages_ms"].values()]
    scale = max(maxima, default=1) or 1

    sections = []
    for mode, values in summary.items():
        median = values["median_total_ms"]
        rows = []
        for stage in _STAGES:
            if stage not in values["median_stages_ms"]:
                continue
            ms = values["median_stages_ms"][stage]
            width = round(ms / scale * 100, 1)
            rows.append(
                f'<div class="metric"><span>{escape(stage.replace("_", " "))}</span>'
                f'<div class="track"><div class="fill" style="width:{width}%"></div></div>'
                f'<strong>{ms:.1f} ms</strong></div>'
            )
        sections.append(
            f'<section><h2>{escape(mode.title())} requests</h2>'
            f'<p>{values["successful"]}/{values["attempts"]} succeeded · '
            f'Median total: {median if median is not None else "N/A"} ms</p>'
            f'{"".join(rows) or "<p>No successful measurements.</p>"}</section>'
        )

    notes = "".join(
        f'<li><strong>{escape(f["stage"])}</strong>: {escape(f["reason"])}</li>'
        for f in findings
    )
    caveats = "".join(f"<li>{escape(note)}</li>" for note in report["analysis"]["limitations"])
    ping = report.get("ping")
    ping_html = ""
    if ping:
        median_ping = ping["median_rtt_ms"]
        loss = f"{ping['loss_pct']}%" if ping["loss_pct"] is not None else "N/A"
        ping_html = (
            '<section><h2>ICMP connectivity</h2>'
            f'<p>Target: {escape(ping["target"])} · '
            f'Loss: {loss} · '
            f'Median RTT: {median_ping if median_ping is not None else "N/A"} ms</p>'
            f'<p class="muted">{escape(ping["note"])}</p></section>'
        )

    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TunnelScope diagnostic report</title>
<style>
:root{{color-scheme:dark;font-family:system-ui,-apple-system,Segoe UI,sans-serif}}
body{{background:#0b1020;color:#e7ecfa;max-width:920px;margin:40px auto;padding:0 20px}}
h1{{font-size:2.25rem;margin-bottom:8px}}h2{{font-size:1.15rem}}
section{{background:#151e34;border:1px solid #2a3552;border-radius:16px;padding:20px;margin:18px 0}}
p,.muted{{color:#a7b4d2}}.metric{{display:grid;grid-template-columns:140px 1fr 100px;gap:12px;align-items:center;margin:12px 0}}
.metric span{{font-size:.85rem}}.metric strong{{text-align:right;font-variant-numeric:tabular-nums}}
.track{{height:12px;border-radius:20px;background:#2a3552;overflow:hidden}}.fill{{height:100%;background:#55b5dc;border-radius:20px}}
li{{margin:10px 0;line-height:1.45}}footer{{color:#7c8caa;font-size:.8rem;margin:30px 0}}
@media(max-width:580px){{.metric{{grid-template-columns:110px 1fr 70px;gap:8px}}.metric strong{{font-size:.75rem}}}}
</style></head><body>
<h1>TunnelScope</h1>
<p>HTTP stage diagnostics · {escape(report["timestamp_utc"])}<br>Target: {escape(report["target"])}</p>
{''.join(sections)}
{ping_html}
<section><h2>Evidence-based findings</h2><ul>{notes}</ul></section>
<section><h2>Important limitations</h2><ul>{caveats}</ul></section>
<footer>Generated locally by TunnelScope. Thresholds are heuristic, not definitive fault attribution.</footer>
</body></html>'''
