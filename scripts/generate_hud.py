#!/usr/bin/env python3
"""Generate clean, sanitizer-safe TUI header and system telemetry HUD SVGs."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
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
        "Accept": "application/json",
        "User-Agent": f"{USERNAME}-hud-generator",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"

    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data and data["errors"]:
        raise RuntimeError(f"GraphQL error: {data['errors']}")
    return data.get("data") or {}


def compute_streaks(days: list[dict]) -> tuple[int, int, int]:
    if not days:
        return 0, 0, 0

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


def compute_rank(total_contributions: int, total_prs: int, total_issues: int, streak: int) -> str:
    # Weighted activity score across contributions, PRs, issues, and consistency streak
    score = total_contributions + (total_prs * 5) + (total_issues * 3) + (streak * 4)
    if score >= 2500:
        return "S"
    if score >= 1500:
        return "A+"
    if score >= 900:
        return "A"
    if score >= 450:
        return "B+"
    if score >= 200:
        return "B"
    return "C"


def fetch_telemetry() -> dict:
    now_utc = dt.datetime.now(dt.timezone.utc)
    from_iso = (now_utc - dt.timedelta(days=365)).strftime("%Y-%m-%dT00:00:00Z")
    to_iso = now_utc.strftime("%Y-%m-%dT23:59:59Z")

    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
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
        pullRequests(first: 1) {
          totalCount
        }
        issues(first: 1) {
          totalCount
        }
        repositories(
          first: 100
          ownerAffiliations: OWNER
          privacy: PUBLIC
          orderBy: { field: PUSHED_AT, direction: DESC }
        ) {
          totalCount
          nodes {
            stargazerCount
            languages(first: 25, orderBy: { field: SIZE, direction: DESC }) {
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

    try:
        data = github_graphql(query, {"login": USERNAME, "from": from_iso, "to": to_iso})
    except Exception as exc:
        print(f"Warning: GraphQL fetch failed ({exc}). Using fallback empty telemetry.")
        data = {}

    user = data.get("user") or {}
    contrib = user.get("contributionsCollection", {})
    calendar = contrib.get("contributionCalendar", {})
    total_contributions = int(calendar.get("totalContributions", 0))

    commits_365 = int(contrib.get("totalCommitContributions", 0))
    prs_365 = int(contrib.get("totalPullRequestContributions", 0))
    issues_365 = int(contrib.get("totalIssueContributions", 0))
    total_prs = int((user.get("pullRequests") or {}).get("totalCount", prs_365))
    total_issues = int((user.get("issues") or {}).get("totalCount", issues_365))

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
    all_langs: list[tuple[str, float]] = []
    if total_bytes > 0:
        ranked = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)
        all_langs = [(name, (size / total_bytes) * 100.0) for name, size in ranked]

    rank = compute_rank(total_contributions, total_prs, total_issues, current_streak)

    return {
        "total_contributions": total_contributions,
        "commits_365": commits_365,
        "total_prs": max(total_prs, prs_365),
        "total_issues": max(total_issues, issues_365),
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "active_days": active_days,
        "last_30": last_30,
        "public_repos": public_repo_count,
        "total_stars": total_stars,
        "all_langs": all_langs,
        "rank": rank,
        "synced_date": now_utc.date().isoformat(),
    }


def build_header_svg() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="196" viewBox="0 0 860 196" role="img" aria-label="Mohand Sherief Terminal Header">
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

  <rect x="1" y="1" width="858" height="194" rx="10" fill="url(#hdrBg)" stroke="{BORDER}" stroke-width="1.5" />
  <rect x="1" y="1" width="858" height="3" rx="2" fill="url(#topAccent)" />

  <!-- Top TUI Bar -->
  <rect x="16" y="14" width="828" height="28" rx="6" fill="{BG_CANVAS}" stroke="{BORDER}" stroke-width="1" />
  <circle cx="32" cy="28" r="4.5" fill="{COPPER}" />
  <circle cx="47" cy="28" r="4.5" fill="{VIOLET}" />
  <circle cx="62" cy="28" r="4.5" fill="{EMERALD}" />
  <text x="80" y="32" fill="{TEXT_MUTED}" font-family="monospace" font-size="12">
    {esc(USERNAME)}@alexandria-eng:~/profile — [SYSTEM ONLINE]
  </text>
  <text x="832" y="32" text-anchor="end" fill="{VIOLET}" font-family="monospace" font-size="11" font-weight="700">
    TUI HUD
  </text>

  <!-- Identity -->
  <text x="28" y="80" fill="{TEXT_PRIMARY}" font-family="monospace" font-size="28" font-weight="700" letter-spacing="1">
    MOHAND SHERIEF
  </text>
  <text x="832" y="78" text-anchor="end" fill="{TEXT_MUTED}" font-family="monospace" font-size="12">
    COMP &amp; SYS ENG // ALEXANDRIA UNIV
  </text>

  <!-- Core Pillars -->
  <text x="28" y="114" fill="{COPPER}" font-family="monospace" font-size="14" font-weight="700">
    > LOW LEVEL SYSTEMS  //  SOFTWARE ARCHITECTURE
  </text>
  <text x="28" y="136" fill="{VIOLET}" font-family="monospace" font-size="14" font-weight="700">
    > AI &amp; INFERENCE ENGINEERING  //  SYSTEMS TINKERER
  </text>

  <!-- Bottom Telemetry Strip -->
  <line x1="24" y1="156" x2="836" y2="156" stroke="{BORDER}" stroke-width="1" stroke-dasharray="4 4" />
  <text x="28" y="177" fill="{TEXT_MUTED}" font-family="monospace" font-size="11.5">
    FOCUS: <tspan fill="{TEXT_PRIMARY}">BARE-METAL -> AI</tspan>
    <tspan fill="{BORDER}">  |  </tspan>
    CRAFT: <tspan fill="{VIOLET}">INTENTIONAL CODE</tspan>
    <tspan fill="{BORDER}">  |  </tspan>
    STATE: <tspan fill="{COPPER}">ALWAYS EXPLORING &amp; BUILDING</tspan>
  </text>
</svg>
"""


TOP_N_LANGUAGES = 6


def build_system_hud_svg(data: dict) -> str:
    counts_30 = [d["contributionCount"] for d in data["last_30"]]
    max_val = max(max(counts_30), 1)

    all_langs = data["all_langs"]
    total_lang_count = len(all_langs)
    langs = all_langs[:TOP_N_LANGUAGES]
    remainder_pct = sum(pct for _, pct in all_langs[TOP_N_LANGUAGES:])
    if remainder_pct > 0.05:
        langs = langs + [("Other", remainder_pct)]

    if total_lang_count <= TOP_N_LANGUAGES:
        langs_header_label = str(total_lang_count)
    else:
        langs_header_label = f"TOP {TOP_N_LANGUAGES} OF {total_lang_count}"

    row_step = 32
    langs_panel_height = max(248, 52 + max(len(langs), 1) * row_step)
    top_section_bottom = 42 + langs_panel_height

    wave_panel_y = top_section_bottom + 12
    wave_panel_h = 62
    gy0 = float(wave_panel_y + 24)
    gy1 = float(wave_panel_y + 52)
    gx0, gx1 = 44.0, 816.0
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

    footer_y = wave_panel_y + wave_panel_h + 20
    total_h = footer_y + 14

    lang_colors = [VIOLET, COPPER, EMERALD, BRONZE]
    lang_rows_svg = []
    max_pct = max((pct for _, pct in langs), default=1.0) or 1.0

    if not langs:
        lang_rows_svg.append(
            f'  <text x="456" y="104" fill="{TEXT_MUTED}" font-family="monospace" font-size="12">No public language data available</text>'
        )
    else:
        for idx, (name, pct) in enumerate(langs):
            y_top = 84 + idx * row_step
            rel_ratio = pct / max_pct
            bar_w = max(12.0, min(360.0, rel_ratio * 360.0))
            color = lang_colors[idx % len(lang_colors)]
            lang_rows_svg.append(
                f"""  <text x="456" y="{y_top + 10}" fill="{TEXT_PRIMARY}" font-family="monospace" font-size="11.5">{esc(name)}</text>
  <text x="816" y="{y_top + 10}" text-anchor="end" fill="{TEXT_MUTED}" font-family="monospace" font-size="11">{pct:.1f}%</text>
  <rect x="456" y="{y_top + 15}" width="360" height="6" rx="3" fill="{BG_BAR_TRACK}" />
  <rect x="456" y="{y_top + 15}" width="{bar_w:.1f}" height="6" rx="3" fill="{color}" />"""
            )

    langs_block = "\n".join(lang_rows_svg)
    sum_30 = sum(counts_30)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{total_h}" viewBox="0 0 860 {total_h}" role="img" aria-label="System Telemetry HUD">
  <defs>
    <linearGradient id="hudBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{BG_CANVAS}" />
      <stop offset="100%" stop-color="{BG_PANEL}" />
    </linearGradient>
    <linearGradient id="greenShadow" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{EMERALD}" stop-opacity="0.30" />
      <stop offset="75%" stop-color="{EMERALD_SOFT}" stop-opacity="0.08" />
      <stop offset="100%" stop-color="{EMERALD}" stop-opacity="0.0" />
    </linearGradient>
    <linearGradient id="lineStroke" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{VIOLET}" />
      <stop offset="50%" stop-color="{EMERALD}" />
      <stop offset="100%" stop-color="{COPPER}" />
    </linearGradient>
  </defs>

  <!-- Outer Frame -->
  <rect x="1" y="1" width="858" height="{total_h - 2}" rx="10" fill="url(#hudBg)" stroke="{BORDER}" stroke-width="1.5" />

  <!-- Top HUD Header -->
  <text x="24" y="28" fill="{VIOLET}" font-family="monospace" font-size="13" font-weight="700">
    [SYSTEM TELEMETRY HUD // {esc(USERNAME)}]
  </text>

  <!-- Left Panel: Streak, Contributions, Rank & Activity -->
  <rect x="24" y="42" width="402" height="{langs_panel_height}" rx="8" fill="{BG_CANVAS}" stroke="{BORDER}" stroke-width="1" />
  <text x="40" y="64" fill="{COPPER}" font-family="monospace" font-size="12" font-weight="700">
    [STREAK &amp; CONTRIBUTION LOGS]
  </text>

  <text x="40" y="96" fill="{TEXT_MUTED}" font-family="monospace" font-size="11.5">CURRENT STREAK</text>
  <text x="40" y="122" fill="{COPPER}" font-family="monospace" font-size="22" font-weight="700">{data["current_streak"]}d</text>

  <text x="225" y="96" fill="{TEXT_MUTED}" font-family="monospace" font-size="11.5">LONGEST STREAK</text>
  <text x="225" y="122" fill="{VIOLET}" font-family="monospace" font-size="22" font-weight="700">{data["longest_streak"]}d</text>

  <line x1="40" y1="140" x2="410" y2="140" stroke="{BORDER}" stroke-width="1" />

  <text x="40" y="168" fill="{TEXT_MUTED}" font-family="monospace" font-size="11.5">CONTRIBUTIONS</text>
  <text x="40" y="194" fill="{TEXT_PRIMARY}" font-family="monospace" font-size="20" font-weight="700">{data["total_contributions"]}</text>

  <text x="225" y="168" fill="{TEXT_MUTED}" font-family="monospace" font-size="11.5">RANK</text>
  <text x="225" y="194" fill="{COPPER}" font-family="monospace" font-size="20" font-weight="700">{esc(data["rank"])}</text>

  <line x1="40" y1="214" x2="410" y2="214" stroke="{BORDER}" stroke-width="1" stroke-dasharray="3 3" />

  <text x="40" y="238" fill="{TEXT_MUTED}" font-family="monospace" font-size="11">
    COMMITS: <tspan fill="{TEXT_PRIMARY}">{data["commits_365"]}</tspan>
    <tspan fill="{BORDER}">  |  </tspan>
    ISSUES: <tspan fill="{EMERALD}">{data["total_issues"]}</tspan>
  </text>

  <text x="40" y="262" fill="{TEXT_MUTED}" font-family="monospace" font-size="11">
    ACTIVE DAYS: <tspan fill="{EMERALD}">{data["active_days"]}d</tspan>
    <tspan fill="{BORDER}">  |  </tspan>
    REPOS: <tspan fill="{TEXT_PRIMARY}">{data["public_repos"]}</tspan>
    <tspan fill="{BORDER}">  |  </tspan>
    30D: <tspan fill="{TEXT_PRIMARY}">{sum_30}</tspan>
  </text>

  <!-- Right Panel: All Languages Progress Bars -->
  <rect x="438" y="42" width="398" height="{langs_panel_height}" rx="8" fill="{BG_CANVAS}" stroke="{BORDER}" stroke-width="1" />
  <text x="456" y="64" fill="{VIOLET}" font-family="monospace" font-size="12" font-weight="700">
    [LANGUAGES BREAKDOWN // {langs_header_label}]
  </text>
{langs_block}

  <!-- Bottom Wide Panel: 30-Day Activity Line Graph with Soft Green Shadow -->
  <rect x="24" y="{wave_panel_y}" width="812" height="{wave_panel_h}" rx="8" fill="{BG_CANVAS}" stroke="{BORDER}" stroke-width="1" />
  <text x="40" y="{wave_panel_y + 17}" fill="{EMERALD}" font-family="monospace" font-size="11" font-weight="700">
    30-DAY ACTIVITY WAVEFORM (PEAK: {max_val}/DAY)
  </text>

  <g>
    <polygon points="{area_coords}" fill="url(#greenShadow)" />
    <polyline fill="none" stroke="url(#lineStroke)" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" points="{line_coords}" />
  </g>

  <!-- Bottom Footer -->
  <text x="24" y="{footer_y}" fill="{VIOLET}" font-family="monospace" font-size="11.5" font-weight="700">
    [{esc(USERNAME.upper())} // TELEMETRY SUBSYSTEM]
  </text>
  <text x="836" y="{footer_y}" text-anchor="end" fill="{TEXT_MUTED}" font-family="monospace" font-size="11">
    SYNCED: {esc(data["synced_date"])}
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
    print(
        f"Generated SVGs successfully: total_contributions={data['total_contributions']}, "
        f"rank={data['rank']}, langs={len(data['all_langs'])}"
    )


if __name__ == "__main__":
    main()
