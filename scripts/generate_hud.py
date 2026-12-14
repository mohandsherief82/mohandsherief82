#!/usr/bin/env python3
"""Generate custom TUI header and system telemetry HUD SVGs for GitHub profile."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "mohandsherief82")
TOKEN = os.environ.get("HUD_GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
OUTPUT_DIR = Path("assets")

# Palette Option 1: Midnight Navy + Soft Violet + Burnished Copper + Emerald Graph Glow
BG_CANVAS = "#0B1021"
BG_PANEL = "#121933"
BG_BAR_TRACK = "#1A2342"
BORDER = "#253058"
TEXT_PRIMARY = "#E8ECF8"
TEXT_MUTED = "#94A0C4"
COPPER = "#D98A4E"
BRONZE = "#B87333"
VIOLET = "#A78BFA"
EMERALD = "#34D399"
EMERALD_SOFT = "#6EE7B7"


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def github_graphql(query: str, variables: dict[str, object]) -> dict:
    url = "https://api.github.com/graphql"
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": f"{USERNAME}-hud-generator",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"

    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data and data["errors"]:
        raise RuntimeError(f"GraphQL error: {data['errors']}")
    return data["data"]


def compute_streaks(days: list[dict]) -> tuple[int, int, int]:
    """Return (current_streak, longest_streak, active_days) from daily contribution dicts."""
    if not days:
        return 0, 0, 0

    # Sort chronologically by YYYY-MM-DD
    ordered = sorted(days, key=lambda d: d["date"])
    active_days = sum(1 for d in ordered if d["contributionCount"] > 0)

    longest = 0
    running = 0
    for item in ordered:
        if item["contributionCount"] > 0:
            running += 1
            longest = max(longest, running)
        else:
            running = 0

    # Current streak: allow today to still be 0 if yesterday was active
    today_str = dt.datetime.now(dt.timezone.utc).date().isoformat()
    counts_by_date = {item["date"]: item["contributionCount"] for item in ordered}
    dates_sorted = [item["date"] for item in ordered]

    current = 0
    idx = len(dates_sorted) - 1
    if idx >= 0 and dates_sorted[idx] == today_str and counts_by_date[dates_sorted[idx]] == 0:
        idx -= 1

    while idx >= 0 and counts_by_date[dates_sorted[idx]] > 0:
        current += 1
        idx -= 1

    return current, longest, active_days


def fetch_telemetry() -> dict:
    now_utc = dt.datetime.now(dt.timezone.utc)
    from_iso = (now_utc - dt.timedelta(days=365)).strftime("%Y-%m-%dT00:00:00Z")
    to_iso = now_utc.strftime("%Y-%m-%dT23:59:59Z")

    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
        repositories(
          first: 50
          ownerAffiliations: OWNER
          privacy: PUBLIC
          orderBy: { field: PUSHED_AT, direction: DESC }
        ) {
          totalCount
          nodes {
            stargazerCount
            languages(first: 8, orderBy: { field: SIZE, direction: DESC }) {
              edges {
                size
                node {
                  name
                }
              }
            }
          }
        }
      }
    }
    """

    data = github_graphql(query, {"login": USERNAME, "from": from_iso, "to": to_iso})
    user = data.get("user") or {}
    calendar = user.get("contributionsCollection", {}).get("contributionCalendar", {})
    total_contributions = int(calendar.get("totalContributions", 0))

    all_days: list[dict] = []
    for week in calendar.get("weeks", []):
        for day in week.get("contributionDays", []):
            all_days.append(
                {
                    "date": day["date"],
                    "contributionCount": int(day["contributionCount"]),
                }
            )

    current_streak, longest_streak, active_days = compute_streaks(all_days)
    last_30 = sorted(all_days, key=lambda d: d["date"])[-30:]
    if not last_30:
        last_30 = [{"date": "", "contributionCount": 0} for _ in range(30)]

    repos_data = user.get("repositories", {})
    public_repo_count = int(repos_data.get("totalCount", 0))
    repo_nodes = repos_data.get("nodes", [])
    total_stars = sum(int(r.get("stargazerCount", 0)) for r in repo_nodes)

    lang_bytes: dict[str, int] = {}
    for repo in repo_nodes:
        for edge in repo.get("languages", {}).get("edges", []):
            name = (edge.get("node") or {}).get("name")
            size = int(edge.get("size") or 0)
            if name and size > 0:
                lang_bytes[name] = lang_bytes.get(name, 0) + size

    total_bytes = sum(lang_bytes.values())
    top_langs: list[tuple[str, float]] = []
    if total_bytes > 0:
        ranked = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)[:5]
        top_langs = [(name, (size / total_bytes) * 100.0) for name, size in ranked]

    return {
        "total_contributions": total_contributions,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "active_days": active_days,
        "last_30": last_30,
        "public_repos": public_repo_count,
        "total_stars": total_stars,
        "top_langs": top_langs,
        "synced_utc": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
    }


def build_header_svg() -> str:
    phrases = [
        "LOW LEVEL SYSTEMS",
        "SOFTWARE ARCHITECTURE",
        "AI AND INFERENCE ENGINEERING",
        "SYSTEMS TINKERER",
    ]
    # 12s total cycle -> 3s per phrase
    cycle_seconds = 12
    step = 1.0 / len(phrases)
    animated_lines = []

    for idx, phrase in enumerate(phrases):
        t0 = idx * step
        t1 = min(t0 + 0.03, 0.999)
        t2 = min(t0 + step - 0.03, 0.999)
        t3 = min(t0 + step, 1.0)
        key_times = f"0;{t0:.3f};{t1:.3f};{t2:.3f};{t3:.3f};1"
        values = f"0;0;1;1;0;0"
        animated_lines.append(
            f"""      <g opacity="0">
        <animate attributeName="opacity" dur="{cycle_seconds}s" repeatCount="indefinite"
                 keyTimes="{key_times}" values="{values}" />
        <text x="28" y="124" fill="{COPPER}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="16" font-weight="700" letter-spacing="1.5">> {esc(phrase)}</text>
        <rect x="{38 + len(phrase) * 9.8:.1f}" y="109" width="9" height="18" fill="{VIOLET}">
          <animate attributeName="opacity" values="1;1;0;0;1" dur="1.1s" repeatCount="indefinite" />
        </rect>
      </g>"""
        )

    phrases_svg = "\n".join(animated_lines)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="182" viewBox="0 0 860 182" role="img" aria-label="Mohand Sherief Terminal Header">
  <defs>
    <linearGradient id="hdrBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{BG_CANVAS}" />
      <stop offset="100%" stop-color="{BG_PANEL}" />
    </linearGradient>
    <linearGradient id="topAccent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{VIOLET}" />
      <stop offset="55%" stop-color="{COPPER}" />
      <stop offset="100%" stop-color="{BRONZE}" />
    </linearGradient>
  </defs>

  <rect x="1" y="1" width="858" height="180" rx="10" fill="url(#hdrBg)" stroke="{BORDER}" stroke-width="1.5" />
  <rect x="1" y="1" width="858" height="3" rx="2" fill="url(#topAccent)" />

  <!-- Top TUI Bar -->
  <rect x="16" y="14" width="828" height="28" rx="6" fill="{BG_CANVAS}" stroke="{BORDER}" stroke-width="1" />
  <circle cx="32" cy="28" r="4.5" fill="{COPPER}" />
  <circle cx="47" cy="28" r="4.5" fill="{VIOLET}" />
  <circle cx="62" cy="28" r="4.5" fill="{EMERALD}" />
  <text x="80" y="32" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="12">
    {esc(USERNAME)}@alexandria-eng:~/profile — [SYSTEM ONLINE]
  </text>
  <text x="832" y="32" text-anchor="end" fill="{VIOLET}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="11" font-weight="600">
    TUI v2.6
  </text>

  <!-- Identity + Cycling Role -->
  <text x="28" y="82" fill="{TEXT_PRIMARY}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="28" font-weight="700" letter-spacing="1">
    MOHAND SHERIEF
  </text>
  <text x="832" y="80" text-anchor="end" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="12">
    COMP & SYS ENG // ALEXANDRIA UNIV
  </text>

{phrases_svg}

  <!-- Bottom Telemetry Strip -->
  <line x1="24" y1="146" x2="836" y2="146" stroke="{BORDER}" stroke-width="1" stroke-dasharray="4 4" />
  <text x="28" y="166" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="11.5">
    FOCUS: <tspan fill="{TEXT_PRIMARY}">BARE-METAL -> AI</tspan>
    <tspan fill="{BORDER}">  |  </tspan>
    CRAFT: <tspan fill="{VIOLET}">INTENTIONAL CODE</tspan>
    <tspan fill="{BORDER}">  |  </tspan>
    STATE: <tspan fill="{COPPER}">ALWAYS EXPLORING & BUILDING</tspan>
  </text>
</svg>
"""


def build_system_hud_svg(data: dict) -> str:
    counts_30 = [d["contributionCount"] for d in data["last_30"]]
    max_val = max(max(counts_30), 1)

    # Graph box coordinates: x in [44, 412], y in [96, 206]
    gx0, gx1 = 44.0, 412.0
    gy0, gy1 = 96.0, 206.0
    n_pts = max(len(counts_30) - 1, 1)

    points: list[tuple[float, float]] = []
    for i, val in enumerate(counts_30):
        px = gx0 + (i / n_pts) * (gx1 - gx0)
        ratio = val / max_val
        py = gy1 - ratio * (gy1 - gy0)
        points.append((round(px, 1), round(py, 1)))

    line_coords = " ".join(f"{x},{y}" for x, y in points)
    area_coords = (
        f"{gx0},{gy1} "
        + " ".join(f"{x},{y}" for x, y in points)
        + f" {gx1},{gy1}"
    )

    # Language progress bars (up to 4 items in right panel)
    lang_colors = [VIOLET, COPPER, EMERALD, BRONZE]
    lang_rows_svg = []
    langs = data["top_langs"][:4]
    if not langs:
        lang_rows_svg.append(
            f'<text x="456" y="128" fill="{TEXT_MUTED}" font-family="monospace" font-size="12">No public language data available</text>'
        )
    else:
        for idx, (name, pct) in enumerate(langs):
            y_top = 98 + idx * 34
            bar_w = max(8.0, min(330.0, (pct / 100.0) * 330.0))
            color = lang_colors[idx % len(lang_colors)]
            lang_rows_svg.append(
                f"""      <text x="456" y="{y_top + 11}" fill="{TEXT_PRIMARY}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="12">{esc(name)}</text>
      <text x="816" y="{y_top + 11}" text-anchor="end" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="11.5">{pct:.1f}%</text>
      <rect x="456" y="{y_top + 16}" width="360" height="7" rx="3.5" fill="{BG_BAR_TRACK}" />
      <rect x="456" y="{y_top + 16}" width="{bar_w:.1f}" height="7" rx="3.5" fill="{color}" />"""
            )

    langs_block = "\n".join(lang_rows_svg)
    sum_30 = sum(counts_30)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="390" viewBox="0 0 860 390" role="img" aria-label="System Telemetry HUD">
  <defs>
    <linearGradient id="hudBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{BG_CANVAS}" />
      <stop offset="100%" stop-color="{BG_PANEL}" />
    </linearGradient>
    <linearGradient id="greenShadow" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{EMERALD}" stop-opacity="0.28" />
      <stop offset="70%" stop-color="{EMERALD_SOFT}" stop-opacity="0.08" />
      <stop offset="100%" stop-color="{EMERALD}" stop-opacity="0.0" />
    </linearGradient>
    <linearGradient id="lineStroke" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{VIOLET}" />
      <stop offset="50%" stop-color="{EMERALD}" />
      <stop offset="100%" stop-color="{COPPER}" />
    </linearGradient>
  </defs>

  <!-- Outer Frame -->
  <rect x="1" y="1" width="858" height="388" rx="10" fill="url(#hudBg)" stroke="{BORDER}" stroke-width="1.5" />

  <!-- Top HUD Header -->
  <text x="24" y="28" fill="{VIOLET}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="13" font-weight="700" letter-spacing="1">
    ┌─ SYSTEM TELEMETRY HUD ────────────────────────────────────────────────────────┐
  </text>

  <!-- Top-Left: Streak & Contribution Metrics -->
  <rect x="24" y="42" width="402" height="242" rx="8" fill="{BG_CANVAS}" stroke="{BORDER}" stroke-width="1" />
  <text x="40" y="64" fill="{COPPER}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="12" font-weight="700">
    [STREAK & CONTRIBUTION LOGS]
  </text>

  <text x="40" y="96" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="11.5">CURRENT STREAK</text>
  <text x="40" y="122" fill="{COPPER}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="22" font-weight="700">{data["current_streak"]}d</text>

  <text x="225" y="96" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="11.5">LONGEST STREAK</text>
  <text x="225" y="122" fill="{VIOLET}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="22" font-weight="700">{data["longest_streak"]}d</text>

  <line x1="40" y1="140" x2="410" y2="140" stroke="{BORDER}" stroke-width="1" />

  <text x="40" y="168" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="11.5">CONTRIBUTIONS (365D, INCL. PRIVATE)</text>
  <text x="40" y="194" fill="{TEXT_PRIMARY}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="20" font-weight="700">{data["total_contributions"]}</text>

  <text x="225" y="168" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="11.5">ACTIVE DAYS (365D)</text>
  <text x="225" y="194" fill="{EMERALD}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="20" font-weight="700">{data["active_days"]}d</text>

  <line x1="40" y1="214" x2="410" y2="214" stroke="{BORDER}" stroke-width="1" stroke-dasharray="3 3" />
  <text x="40" y="236" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="11">
    PUBLIC REPOS: <tspan fill="{TEXT_PRIMARY}">{data["public_repos"]}</tspan>
    <tspan fill="{BORDER}">  |  </tspan>
    STARS: <tspan fill="{COPPER}">{data["total_stars"]}</tspan>
    <tspan fill="{BORDER}">  |  </tspan>
    30D: <tspan fill="{EMERALD}">{sum_30}</tspan>
  </text>
  <text x="40" y="256" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="10.5">
    PRIVACY: AGGREGATE COUNTS ONLY (PRIVATE REPO NAMES HIDDEN)
  </text>

  <!-- Top-Right: Top Languages Progress Bars -->
  <rect x="438" y="42" width="398" height="242" rx="8" fill="{BG_CANVAS}" stroke="{BORDER}" stroke-width="1" />
  <text x="456" y="64" fill="{VIOLET}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="12" font-weight="700">
    [TOP LANGUAGES // PUBLIC REPOS]
  </text>
{langs_block}

  <!-- Bottom Wide Panel: 30-Day Activity Line Graph with Soft Green Shadow -->
  <rect x="24" y="294" width="812" height="58" rx="8" fill="{BG_CANVAS}" stroke="{BORDER}" stroke-width="1" />
  <text x="40" y="313" fill="{EMERALD}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="11" font-weight="700">
    30-DAY ACTIVITY WAVEFORM (PEAK: {max_val}/DAY)
  </text>
  <text x="820" y="313" text-anchor="end" fill="{TEXT_MUTED}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="10.5">
    SYNC: {esc(data["synced_utc"])}
  </text>

  <!-- Mini sparkline strip inside bottom panel -->
  <svg x="40" y="318" width="780" height="28" viewBox="44 96 368 110" preserveAspectRatio="none">
    <polygon points="{area_coords}" fill="url(#greenShadow)" />
    <polyline fill="none" stroke="url(#lineStroke)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="{line_coords}" />
  </svg>

  <!-- Bottom Frame Border -->
  <text x="24" y="374" fill="{VIOLET}" font-family="'JetBrains Mono', 'Fira Code', monospace" font-size="13" font-weight="700" letter-spacing="1">
    └────────────────────────────────────────────────────────────────────────────────┘
  </text>
</svg>
"""


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    header_svg = build_header_svg()
    (OUTPUT_DIR / "header-hud.svg").write_text(header_svg, encoding="utf-8")

    data = fetch_telemetry()
    hud_svg = build_system_hud_svg(data)
    (OUTPUT_DIR / "system-hud.svg").write_text(hud_svg, encoding="utf-8")


if __name__ == "__main__":
    main()
