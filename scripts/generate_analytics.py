#!/usr/bin/env python3
"""Generate animated espresso-amber GitHub Analytics SVGs for lizzz-dev."""

from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GH_USERNAME", "lizzz-dev")
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

# Espresso Obsidian + Roasted Amber palette (matches Kroma Roasters profile)
BG = "#0c0a09"
SURFACE = "#141210"
BORDER = "#292524"
AMBER = "#d97706"
AMBER_LIGHT = "#f59e0b"
AMBER_DIM = "#78350f"
TEXT = "#f5f5f4"
MUTED = "#a8a29e"
FAINT = "#57534e"

LANG_COLORS = {
    "TypeScript": "#3b82f6",
    "Python": "#eab308",
    "JavaScript": "#facc15",
    "CSS": "#a855f7",
    "C++": "#f43f5e",
    "HTML": "#f97316",
    "SQL": "#14b8a6",
    "Shell": "#22c55e",
    "Jupyter Notebook": "#fb923c",
    "PLpgSQL": "#06b6d4",
}

FALLBACK_COLORS = ["#d97706", "#3b82f6", "#eab308", "#14b8a6", "#f43f5e", "#a8a29e"]


def api_get(url: str):
    headers = {
        "User-Agent": "lizzz-dev-analytics-generator",
        "Accept": "application/vnd.github+json",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        print(f"WARN HTTP {exc.code} for {url}", file=sys.stderr)
        return None
    except Exception as exc:
        print(f"WARN failed {url}: {exc}", file=sys.stderr)
        return None


def fetch_metrics() -> dict:
    user = api_get(f"https://api.github.com/users/{USERNAME}") or {}
    repos = api_get(f"https://api.github.com/users/{USERNAME}/repos?per_page=100&type=owner") or []
    own_repos = [r for r in repos if not r.get("fork")]

    stars = sum(int(r.get("stargazers_count", 0)) for r in own_repos)
    public_repos = int(user.get("public_repos", len(own_repos)))
    followers = int(user.get("followers", 0))

    # Languages across owned non-fork repos
    lang_bytes: dict[str, int] = {}
    for repo in own_repos:
        langs = api_get(repo["languages_url"]) or {}
        for name, size in langs.items():
            lang_bytes[name] = lang_bytes.get(name, 0) + int(size)

    total_bytes = sum(lang_bytes.values()) or 1
    top_langs = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)[:6]
    languages = [
        {
            "name": name,
            "pct": (size / total_bytes) * 100.0,
            "color": LANG_COLORS.get(name, FALLBACK_COLORS[i % len(FALLBACK_COLORS)]),
        }
        for i, (name, size) in enumerate(top_langs)
    ]

    # Monthly commit counts over last 12 months (real commits via REST API)
    now = dt.datetime.now(dt.timezone.utc)
    month_keys: list[str] = []
    y, m = now.year, now.month
    for _ in range(12):
        month_keys.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    month_keys.reverse()
    monthly = {k: 0 for k in month_keys}
    since_iso = f"{month_keys[0]}-01T00:00:00Z"

    seen_shas: set[str] = set()
    for repo in own_repos:
        if repo.get("size", 0) == 0:
            continue
        name = repo["name"]
        url = f"https://api.github.com/repos/{USERNAME}/{name}/commits?since={since_iso}&per_page=100"
        commits = api_get(url)
        if not isinstance(commits, list):
            continue
        for c in commits:
            sha = c.get("sha")
            if not sha or sha in seen_shas:
                continue
            seen_shas.add(sha)
            date_str = ((c.get("commit") or {}).get("author") or {}).get("date", "")
            key = date_str[:7]
            if key in monthly:
                monthly[key] += 1

    # Total PRs via public search API
    pr_res = api_get(f"https://api.github.com/search/issues?q=author:{USERNAME}+type:pr+is:public&per_page=1")
    total_prs = int(pr_res.get("total_count", 0)) if isinstance(pr_res, dict) else 0

    total_commits = sum(monthly.values())
    active_months = sum(1 for v in monthly.values() if v > 0)

    month_labels = []
    for k in month_keys:
        yy, mm = map(int, k.split("-"))
        month_labels.append(dt.date(yy, mm, 1).strftime("%b"))

    series = [
        {"key": k, "label": lbl, "commits": monthly[k]}
        for k, lbl in zip(month_keys, month_labels)
    ]

    return {
        "username": USERNAME,
        "display_name": user.get("name") or "Leeza Nawaz",
        "followers": followers,
        "public_repos": public_repos,
        "stars": stars,
        "total_prs": total_prs,
        "total_commits": total_commits,
        "active_months": active_months,
        "active_pct": (active_months / 12.0) * 100.0,
        "languages": languages,
        "series": series,
        "updated_at": now.strftime("%Y-%m-%d"),
    }


def smooth_path(points: list[tuple[float, float]]) -> str:
    if not points:
        return ""
    if len(points) == 1:
        return f"M {points[0][0]:.1f} {points[0][1]:.1f}"
    parts = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
    for i in range(len(points) - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[i + 2] if i + 2 < len(points) else p2
        cp1x = p1[0] + (p2[0] - p0[0]) / 6.0
        cp1y = p1[1] + (p2[1] - p0[1]) / 6.0
        cp2x = p2[0] - (p3[0] - p1[0]) / 6.0
        cp2y = p2[1] - (p3[1] - p1[1]) / 6.0
        parts.append(f"C {cp1x:.1f} {cp1y:.1f}, {cp2x:.1f} {cp2y:.1f}, {p2[0]:.1f} {p2[1]:.1f}")
    return " ".join(parts)


def render_stats_svg(data: dict) -> str:
    w, h = 495, 224
    perim = 2 * (w - 2) + 2 * (h - 2) - 16
    rank_r = 44
    rank_circ = 2 * math.pi * rank_r
    rank_offset = rank_circ * (1 - data["active_pct"] / 100.0)

    rows = [
        ("Commits (12M)", str(data["total_commits"]), "M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2Zm0 6v4l3 2"),
        ("Pull Requests", str(data["total_prs"]), "M6 3v12M18 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM18 9a9 9 0 0 1-9 9"),
        ("Public Repos", str(data["public_repos"]), "M4 5a2 2 0 0 1 2-2h12v18H6a2 2 0 0 1-2-2Zm0 13h14"),
        ("Followers", str(data["followers"]), "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 7a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 21v-2a4 4 0 0 0-3-3.87"),
        ("Stars Earned", str(data["stars"]), "M12 2l2.9 6.26L22 9.27l-5 4.87L18.18 22 12 18.56 5.82 22 7 14.14 2 9.27l7.1-1.01Z"),
    ]

    row_svg = []
    for idx, (label, value, icon_d) in enumerate(rows):
        y = 70 + idx * 29
        delay = 0.08 + idx * 0.1
        row_svg.append(
            f"""
    <g class="row" style="animation-delay:{delay:.2f}s">
      <g transform="translate(24, {y - 11}) scale(0.56)">
        <path d="{icon_d}" fill="none" stroke="{AMBER}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>
      </g>
      <text x="46" y="{y}" class="label">{html.escape(label)}</text>
      <text x="272" y="{y}" text-anchor="end" class="value">{html.escape(value)}</text>
      {f'<line x1="24" y1="{y + 10}" x2="272" y2="{y + 10}" stroke="{BORDER}" stroke-width="0.7" opacity="0.65"/>' if idx < len(rows) - 1 else ''}
    </g>"""
        )

    # Outer compass ticks for rank dial
    ticks = []
    for i in range(24):
        ang = math.radians(i * 15)
        r1 = 56
        r2 = 60 if i % 3 == 0 else 58
        x1, y1 = r1 * math.cos(ang), r1 * math.sin(ang)
        x2, y2 = r2 * math.cos(ang), r2 * math.sin(ang)
        col = AMBER if i % 3 == 0 else FAINT
        op = "0.85" if i % 3 == 0 else "0.55"
        ticks.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{col}" stroke-width="1.2" opacity="{op}"/>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Leeza Nawaz GitHub Stats">
  <defs>
    <clipPath id="cardClip">
      <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="12"/>
    </clipPath>
    <linearGradient id="sheenGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#f59e0b" stop-opacity="0"/>
      <stop offset="50%" stop-color="#f5f5f4" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#f59e0b" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="amberArc" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{AMBER_LIGHT}"/>
      <stop offset="100%" stop-color="{AMBER}"/>
    </linearGradient>
  </defs>

  <style>
    .bg {{ fill: {BG}; stroke: {BORDER}; stroke-width: 1; }}
    .title {{ font: 600 15.5px -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; fill: {AMBER_LIGHT}; letter-spacing: -0.2px; }}
    .handle {{ font: 500 11px ui-monospace, SFMono-Regular, Menlo, monospace; fill: {MUTED}; }}
    .label {{ font: 400 12.2px -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; fill: {MUTED}; }}
    .value {{ font: 600 13.5px ui-monospace, SFMono-Regular, Menlo, monospace; fill: {TEXT}; font-variant-numeric: tabular-nums; }}
    .grade {{ font: 700 26px -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; fill: {TEXT}; letter-spacing: -0.5px; }}
    .rankLbl {{ font: 600 8.5px ui-monospace, SFMono-Regular, Menlo, monospace; fill: {AMBER}; letter-spacing: 2px; }}

    .row {{ opacity: 0; transform: translateX(-8px); animation: slideIn 0.65s cubic-bezier(0.16, 1, 0.3, 1) forwards; }}
    .runner {{
      fill: none;
      stroke: {AMBER};
      stroke-width: 1.5;
      stroke-dasharray: 110 {perim - 110:.0f};
      stroke-linecap: round;
      animation: traceFrame 9s linear infinite;
      opacity: 0.75;
    }}
    .sheen {{
      animation: sweepSheen 8.5s ease-in-out infinite;
    }}
    .dial-outer {{
      transform-box: fill-box;
      transform-origin: center;
      animation: spinCW 26s linear infinite;
    }}
    .dial-mid {{
      transform-box: fill-box;
      transform-origin: center;
      animation: spinCCW 16s linear infinite;
    }}
    .rank-arc {{
      stroke-dasharray: {rank_circ:.1f};
      stroke-dashoffset: {rank_circ:.1f};
      transform-box: fill-box;
      transform-origin: center;
      transform: rotate(-90deg);
      animation: fillRank 1.6s 0.25s cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }}
    .eq1 {{ transform-box: fill-box; transform-origin: bottom; animation: eq 1.4s ease-in-out infinite; }}
    .eq2 {{ transform-box: fill-box; transform-origin: bottom; animation: eq 1.4s 0.25s ease-in-out infinite; }}
    .eq3 {{ transform-box: fill-box; transform-origin: bottom; animation: eq 1.4s 0.5s ease-in-out infinite; }}
    .eq4 {{ transform-box: fill-box; transform-origin: bottom; animation: eq 1.4s 0.75s ease-in-out infinite; }}

    @keyframes slideIn {{
      to {{ opacity: 1; transform: translateX(0); }}
    }}
    @keyframes traceFrame {{
      from {{ stroke-dashoffset: {perim:.0f}; }}
      to {{ stroke-dashoffset: 0; }}
    }}
    @keyframes sweepSheen {{
      0%, 20% {{ transform: translateX(-180px) skewX(-18deg); opacity: 0; }}
      40% {{ opacity: 1; }}
      65%, 100% {{ transform: translateX({w + 180}px) skewX(-18deg); opacity: 0; }}
    }}
    @keyframes spinCW {{
      from {{ transform: rotate(0deg); }}
      to {{ transform: rotate(360deg); }}
    }}
    @keyframes spinCCW {{
      from {{ transform: rotate(360deg); }}
      to {{ transform: rotate(0deg); }}
    }}
    @keyframes fillRank {{
      to {{ stroke-dashoffset: {rank_offset:.1f}; }}
    }}
    @keyframes eq {{
      0%, 100% {{ transform: scaleY(0.35); opacity: 0.5; }}
      50% {{ transform: scaleY(1); opacity: 1; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .runner, .sheen, .dial-outer, .dial-mid, .eq1, .eq2, .eq3, .eq4 {{ animation: none; }}
      .row {{ opacity: 1; transform: none; animation: none; }}
      .rank-arc {{ stroke-dashoffset: {rank_offset:.1f}; animation: none; }}
    }}
  </style>

  <!-- Card shell -->
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="12" class="bg"/>

  <!-- Subtle diagonal sheen sweep -->
  <g clip-path="url(#cardClip)">
    <rect class="sheen" x="0" y="-20" width="120" height="{h + 40}" fill="url(#sheenGrad)"/>
  </g>

  <!-- Perimeter amber runner trace -->
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="12" class="runner"/>

  <!-- Header -->
  <text x="24" y="34" class="title">{html.escape(data["display_name"].lower())}'s GitHub Stats</text>
  <text x="24" y="49" class="handle">@{html.escape(data["username"])}  ·  updated {data["updated_at"]}</text>

  <!-- Mini animated telemetry bars -->
  <g transform="translate({w - 50}, 21)">
    <rect class="eq1" x="0" y="0" width="3" height="14" rx="1.5" fill="{AMBER}"/>
    <rect class="eq2" x="6" y="0" width="3" height="14" rx="1.5" fill="{AMBER_LIGHT}"/>
    <rect class="eq3" x="12" y="0" width="3" height="14" rx="1.5" fill="{AMBER}"/>
    <rect class="eq4" x="18" y="0" width="3" height="14" rx="1.5" fill="{AMBER_DIM}"/>
  </g>

  <!-- Metric divider -->
  <line x1="296" y1="60" x2="296" y2="{h - 24}" stroke="{BORDER}" stroke-width="0.9"/>

  <!-- Left metric rows -->
  {''.join(row_svg)}

  <!-- Right precision orbital rank dial -->
  <g transform="translate(396, 128)">
    <g class="dial-outer">
      {''.join(ticks)}
    </g>
    <circle class="dial-mid" r="51" fill="none" stroke="{AMBER_DIM}" stroke-width="1" stroke-dasharray="10 8 4 8" opacity="0.8"/>
    <circle r="{rank_r}" fill="{SURFACE}" stroke="{BORDER}" stroke-width="5"/>
    <circle class="rank-arc" r="{rank_r}" fill="none" stroke="url(#amberArc)" stroke-width="5" stroke-linecap="round"/>
    <text y="6" text-anchor="middle" class="grade">{data["active_months"]}/12</text>
    <text y="23" text-anchor="middle" class="rankLbl">ACTIVE MO</text>
  </g>
</svg>
"""


def render_languages_svg(data: dict) -> str:
    w, h = 440, 224
    perim = 2 * (w - 2) + 2 * (h - 2) - 16
    langs = data["languages"]
    bar_x, bar_y, bar_w, bar_h = 24, 62, w - 48, 10

    # Stacked top bar segments
    segments = []
    cx = bar_x
    for idx, lang in enumerate(langs):
        seg_w = max(4.0, (lang["pct"] / 100.0) * bar_w)
        if idx == len(langs) - 1:
            seg_w = max(2.0, bar_x + bar_w - cx)
        delay = 0.1 + idx * 0.1
        segments.append(
            f'<rect class="seg" style="animation-delay:{delay:.2f}s" x="{cx:.2f}" y="{bar_y}" width="{seg_w:.2f}" height="{bar_h}" fill="{lang["color"]}"/>'
        )
        cx += seg_w

    # Individual animated language rows
    lang_rows = []
    for idx, lang in enumerate(langs):
        y = 97 + idx * 20
        track_x, track_w = 136, 212
        fill_w = max(4.0, (lang["pct"] / 100.0) * track_w)
        delay = 0.18 + idx * 0.1
        lang_rows.append(
            f"""
    <g class="lrow" style="animation-delay:{delay:.2f}s">
      <circle cx="29" cy="{y - 4}" r="4" fill="{lang["color"]}"/>
      <text x="41" y="{y}" class="lname">{html.escape(lang["name"])}</text>
      <rect x="{track_x}" y="{y - 7.5}" width="{track_w}" height="6" rx="3" fill="{SURFACE}" stroke="{BORDER}" stroke-width="0.6"/>
      <rect class="lfill" style="animation-delay:{delay + 0.15:.2f}s" x="{track_x}" y="{y - 7.5}" width="{fill_w:.1f}" height="6" rx="3" fill="{lang["color"]}"/>
      <text x="{w - 24}" y="{y}" text-anchor="end" class="lpct">{lang["pct"]:.2f}%</text>
    </g>"""
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Most Used Languages">
  <defs>
    <clipPath id="cardClipL">
      <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="12"/>
    </clipPath>
    <clipPath id="barClip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5"/>
    </clipPath>
    <linearGradient id="barShimmer" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0.35"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="sheenGradL" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#f59e0b" stop-opacity="0"/>
      <stop offset="50%" stop-color="#f5f5f4" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#f59e0b" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <style>
    .bg {{ fill: {BG}; stroke: {BORDER}; stroke-width: 1; }}
    .title {{ font: 600 15.5px -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; fill: {AMBER_LIGHT}; letter-spacing: -0.2px; }}
    .sub {{ font: 500 11px ui-monospace, SFMono-Regular, Menlo, monospace; fill: {MUTED}; }}
    .lname {{ font: 500 11.8px -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; fill: {TEXT}; }}
    .lpct {{ font: 600 11.5px ui-monospace, SFMono-Regular, Menlo, monospace; fill: {MUTED}; font-variant-numeric: tabular-nums; }}

    .runner {{
      fill: none;
      stroke: {AMBER};
      stroke-width: 1.5;
      stroke-dasharray: 98 {perim - 98:.0f};
      stroke-linecap: round;
      animation: traceFrame 9s -4.5s linear infinite;
      opacity: 0.75;
    }}
    .sheen {{ animation: sweepSheen 8.5s -2.5s ease-in-out infinite; }}
    .bar-pass {{ animation: barGlint 5.5s ease-in-out infinite; }}
    .seg {{
      transform-box: fill-box;
      transform-origin: left center;
      transform: scaleX(0);
      animation: growX 0.9s cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }}
    .lrow {{ opacity: 0; transform: translateY(6px); animation: riseIn 0.55s cubic-bezier(0.16, 1, 0.3, 1) forwards; }}
    .lfill {{
      transform-box: fill-box;
      transform-origin: left center;
      transform: scaleX(0);
      animation: growX 1.05s cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }}
    .orbit-dot {{
      transform-box: fill-box;
      transform-origin: center;
      animation: spinCW 8s linear infinite;
    }}

    @keyframes traceFrame {{ from {{ stroke-dashoffset: {perim:.0f}; }} to {{ stroke-dashoffset: 0; }} }}
    @keyframes sweepSheen {{
      0%, 20% {{ transform: translateX(-180px) skewX(-18deg); opacity: 0; }}
      40% {{ opacity: 1; }}
      65%, 100% {{ transform: translateX({w + 180}px) skewX(-18deg); opacity: 0; }}
    }}
    @keyframes barGlint {{
      0%, 25% {{ transform: translateX(-110px); opacity: 0; }}
      50% {{ opacity: 1; }}
      75%, 100% {{ transform: translateX({bar_w + 110}px); opacity: 0; }}
    }}
    @keyframes growX {{ to {{ transform: scaleX(1); }} }}
    @keyframes riseIn {{ to {{ opacity: 1; transform: translateY(0); }} }}
    @keyframes spinCW {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}

    @media (prefers-reduced-motion: reduce) {{
      .runner, .sheen, .bar-pass, .orbit-dot {{ animation: none; }}
      .seg, .lfill {{ transform: scaleX(1); animation: none; }}
      .lrow {{ opacity: 1; transform: none; animation: none; }}
    }}
  </style>

  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="12" class="bg"/>
  <g clip-path="url(#cardClipL)">
    <rect class="sheen" x="0" y="-20" width="120" height="{h + 40}" fill="url(#sheenGradL)"/>
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="12" class="runner"/>

  <text x="24" y="34" class="title">Most Used Languages</text>
  <text x="24" y="49" class="sub">{data["public_repos"]} repositories  ·  weighted by bytes</text>

  <!-- Subtle spinning reticle -->
  <g transform="translate({w - 34}, 30)">
    <circle r="8" fill="none" stroke="{BORDER}" stroke-width="1"/>
    <g class="orbit-dot">
      <circle cx="0" cy="-8" r="2" fill="{AMBER_LIGHT}"/>
    </g>
    <circle r="2" fill="{AMBER}"/>
  </g>

  <!-- Stacked composition bar with glint pass -->
  <g clip-path="url(#barClip)">
    <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" fill="{SURFACE}"/>
    {''.join(segments)}
    <rect class="bar-pass" x="{bar_x}" y="{bar_y}" width="90" height="{bar_h}" fill="url(#barShimmer)"/>
  </g>

  <!-- Detailed rows -->
  {''.join(lang_rows)}
</svg>
"""


def render_wave_svg(data: dict) -> str:
    w, h = 950, 172
    perim = 2 * (w - 2) + 2 * (h - 2) - 16
    series = data["series"]
    counts = [pt["commits"] for pt in series]
    peak = max(counts) if counts else 1
    active_months = sum(1 for c in counts if c > 0)
    y_max = max(10, int(math.ceil(peak * 1.25 / 5.0) * 5))

    pad_l, pad_r, pad_t, pad_b = 44, 32, 62, 34
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    pts = []
    for i, pt in enumerate(series):
        x = pad_l + (i / max(1, len(series) - 1)) * plot_w
        y = pad_t + plot_h - (pt["commits"] / y_max) * plot_h
        pts.append((x, y))

    line_d = smooth_path(pts)
    area_d = f"{line_d} L {pts[-1][0]:.1f} {pad_t + plot_h:.1f} L {pts[0][0]:.1f} {pad_t + plot_h:.1f} Z"

    # Approximate path length for smooth stroke draw
    path_len = 0.0
    for i in range(len(pts) - 1):
        path_len += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
    path_len = path_len * 1.25

    grid_lines = []
    for step in range(4):
        val = int(round(y_max * step / 3))
        gy = pad_t + plot_h - (step / 3) * plot_h
        grid_lines.append(
            f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w - pad_r}" y2="{gy:.1f}" stroke="{BORDER}" stroke-width="0.7" stroke-dasharray="3 4"/>'
            f'<text x="{pad_l - 8}" y="{gy + 3.5:.1f}" text-anchor="end" class="axis">{val}</text>'
        )

    month_labels = []
    dots = []
    for i, (pt, (px, py)) in enumerate(zip(series, pts)):
        delay = 0.15 + i * 0.11
        month_labels.append(
            f'<text x="{px:.1f}" y="{h - 12}" text-anchor="middle" class="axis">{html.escape(pt["label"])}</text>'
        )
        r = 4.2 if pt["commits"] == peak and peak > 0 else (3.1 if pt["commits"] > 0 else 2.0)
        fill = AMBER_LIGHT if pt["commits"] == peak and peak > 0 else (AMBER if pt["commits"] > 0 else FAINT)
        dots.append(
            f'<g class="dot" style="animation-delay:{delay:.2f}s">'
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r:.1f}" fill="{fill}" stroke="{BG}" stroke-width="1.5"/>'
            + (f'<text x="{px:.1f}" y="{py - 9:.1f}" text-anchor="middle" class="peakLbl">{pt["commits"]}</text>' if pt["commits"] == peak and peak > 0 else '')
            + '</g>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="12-Month Commit Velocity">
  <defs>
    <linearGradient id="waveFill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{AMBER}" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="{AMBER}" stop-opacity="0.01"/>
    </linearGradient>
    <linearGradient id="scanGlow" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{AMBER}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{AMBER_LIGHT}" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="{AMBER}" stop-opacity="0"/>
    </linearGradient>
    <clipPath id="plotClip">
      <rect x="{pad_l}" y="{pad_t - 10}" width="{plot_w}" height="{plot_h + 14}"/>
    </clipPath>
  </defs>

  <style>
    .bg {{ fill: {BG}; stroke: {BORDER}; stroke-width: 1; }}
    .title {{ font: 600 14.5px -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; fill: {AMBER_LIGHT}; letter-spacing: -0.2px; }}
    .meta {{ font: 500 11px ui-monospace, SFMono-Regular, Menlo, monospace; fill: {MUTED}; font-variant-numeric: tabular-nums; }}
    .metaVal {{ fill: {TEXT}; font-weight: 600; }}
    .axis {{ font: 500 9.5px ui-monospace, SFMono-Regular, Menlo, monospace; fill: {FAINT}; }}
    .peakLbl {{ font: 700 9.5px ui-monospace, SFMono-Regular, Menlo, monospace; fill: {AMBER_LIGHT}; }}

    .runner {{
      fill: none;
      stroke: {AMBER};
      stroke-width: 1.5;
      stroke-dasharray: 145 {perim - 145:.0f};
      stroke-linecap: round;
      animation: traceFrame 11s linear infinite;
      opacity: 0.7;
    }}
    .wave-line {{
      fill: none;
      stroke: {AMBER_LIGHT};
      stroke-width: 2.3;
      stroke-linecap: round;
      stroke-linejoin: round;
      stroke-dasharray: {path_len:.0f};
      stroke-dashoffset: {path_len:.0f};
      animation: drawWave 2.1s 0.1s cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }}
    .wave-area {{
      opacity: 0;
      animation: fadeIn 1.4s 0.45s ease-out forwards;
    }}
    .dot {{
      opacity: 0;
      transform-box: fill-box;
      transform-origin: center;
      transform: scale(0.3);
      animation: popIn 0.45s cubic-bezier(0.34, 1.56, 0.64, 1) forwards;
    }}
    .scanner {{
      animation: scanX 10s ease-in-out infinite alternate;
    }}

    @keyframes traceFrame {{ from {{ stroke-dashoffset: {perim:.0f}; }} to {{ stroke-dashoffset: 0; }} }}
    @keyframes drawWave {{ to {{ stroke-dashoffset: 0; }} }}
    @keyframes fadeIn {{ to {{ opacity: 1; }} }}
    @keyframes popIn {{ to {{ opacity: 1; transform: scale(1); }} }}
    @keyframes scanX {{
      from {{ transform: translateX(0px); }}
      to {{ transform: translateX({plot_w - 40}px); }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .runner, .scanner {{ animation: none; }}
      .wave-line {{ stroke-dashoffset: 0; animation: none; }}
      .wave-area, .dot {{ opacity: 1; transform: none; animation: none; }}
    }}
  </style>

  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="12" class="bg"/>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="12" class="runner"/>

  <text x="24" y="31" class="title">Commit Velocity</text>
  <text x="24" y="46" class="meta">12-month public commit activity</text>

  <text x="{w - 28}" y="35" text-anchor="end" class="meta">
    Total <tspan class="metaVal">{data["total_commits"]}</tspan>
    &#160;&#160;Peak <tspan class="metaVal">{peak}/mo</tspan>
    &#160;&#160;Active <tspan class="metaVal">{active_months}/12 mo</tspan>
  </text>

  {''.join(grid_lines)}

  <g clip-path="url(#plotClip)">
    <rect class="scanner" x="{pad_l}" y="{pad_t - 6}" width="40" height="{plot_h + 10}" fill="url(#scanGlow)"/>
    <line class="scanner" x1="{pad_l + 20}" y1="{pad_t - 6}" x2="{pad_l + 20}" y2="{pad_t + plot_h}" stroke="{AMBER_LIGHT}" stroke-width="0.9" opacity="0.45"/>
  </g>

  <path d="{area_d}" fill="url(#waveFill)" class="wave-area"/>
  <path d="{line_d}" class="wave-line"/>

  <!-- Traveling amber pulse riding the exact commit curve -->
  <circle r="3.6" fill="#fffbeb" stroke="{AMBER}" stroke-width="1.6">
    <animateMotion dur="7.5s" repeatCount="indefinite" path="{line_d}"/>
  </circle>

  {''.join(dots)}
  {''.join(month_labels)}
</svg>
"""


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    data = fetch_metrics()
    print(
        f"Fetched {data['username']}: {data['total_commits']} commits, "
        f"{data['total_prs']} PRs, {data['public_repos']} repos, "
        f"{data['followers']} followers, {data['stars']} stars, "
        f"{data['active_months']}/12 active months"
    )
    print("Languages:", [(l["name"], round(l["pct"], 2)) for l in data["languages"]])
    print("Series:", [(p["label"], p["commits"]) for p in data["series"]])

    (ASSETS / "github-stats.svg").write_text(render_stats_svg(data), encoding="utf-8")
    (ASSETS / "top-languages.svg").write_text(render_languages_svg(data), encoding="utf-8")
    (ASSETS / "commit-wave.svg").write_text(render_wave_svg(data), encoding="utf-8")
    print("Wrote assets/github-stats.svg, assets/top-languages.svg, assets/commit-wave.svg")


if __name__ == "__main__":
    main()
