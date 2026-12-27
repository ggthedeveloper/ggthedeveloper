#!/usr/bin/env python3
"""Sync GitHub contributions into a zero-cache Obsidian & Gold SVG (IST)."""

from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USER", "ggthedeveloper")
IST = timezone(timedelta(hours=5, minutes=30))
LEVEL_COLORS = {
    0: "#1a1408",
    1: "#5c3d09",
    2: "#9a630b",
    3: "#d99212",
    4: "#ffc83d",
}


def fetch_via_graphql(token: str) -> tuple[int, list[tuple[str, int, int]]]:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    level_map = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4,
    }
    body = json.dumps({"query": query, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "ggthedeveloper-telemetry-sync",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    days: list[tuple[str, int, int]] = []
    for week in cal["weeks"]:
        for d in week["contributionDays"]:
            lvl = level_map.get(d.get("contributionLevel", "NONE"), 0)
            days.append((d["date"], int(d["contributionCount"]), lvl))
    days.sort(key=lambda x: x[0])
    return int(cal["totalContributions"]), days


def fetch_via_public_html() -> tuple[int, list[tuple[str, int, int]]]:
    url = f"https://github.com/users/{USERNAME}/contributions"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8")
    m_tot = re.search(r"([\d,]+)\s+contributions\s+in\s+the\s+last\s+year", html)
    total = int(m_tot.group(1).replace(",", "")) if m_tot else 0
    raw = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', html)
    counts = dict(re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*>\s*<span[^>]*>\s*(\d+|No)\s+contribution', html))
    days = []
    for dt, lvl_s in sorted(set(raw)):
        c_raw = counts.get(dt, "")
        cnt = int(c_raw) if c_raw.isdigit() else (int(lvl_s) * 2 if int(lvl_s) > 0 else 0)
        days.append((dt, cnt, int(lvl_s)))
    return total, days


def compute_streaks(days: list[tuple[str, int, int]], today_ist: str) -> tuple[int, int]:
    active = {d for d, cnt, lvl in days if (cnt > 0 or lvl > 0) and d <= today_ist}
    if not active:
        return 0, 0
    sorted_days = sorted(active)
    longest = 1
    run = 1
    for i in range(1, len(sorted_days)):
        d1 = datetime.strptime(sorted_days[i - 1], "%Y-%m-%d").date()
        d2 = datetime.strptime(sorted_days[i], "%Y-%m-%d").date()
        if (d2 - d1).days == 1:
            run += 1
            longest = max(longest, run)
        else:
            run = 1

    today_dt = datetime.strptime(today_ist, "%Y-%m-%d").date()
    anchor = today_dt if today_ist in active else (today_dt - timedelta(days=1))
    curr = 0
    while anchor.strftime("%Y-%m-%d") in active:
        curr += 1
        anchor -= timedelta(days=1)
    return curr, longest


def render_svg(total: int, days: list[tuple[str, int, int]], now_ist: datetime) -> str:
    today_ist = now_ist.strftime("%Y-%m-%d")
    curr_streak, longest_streak = compute_streaks(days, today_ist)
    recent_week = sum(cnt for dt, cnt, _ in days[-7:])
    active_days = sum(1 for _, cnt, lvl in days if cnt > 0 or lvl > 0)

    # Align Sunday=0..Saturday=6 calendar rows across 52 weeks
    grid_days = days[-364:]
    if grid_days:
        first_dt = datetime.strptime(grid_days[0][0], "%Y-%m-%d").date()
        # Sunday=0 .. Saturday=6
        first_row = (first_dt.weekday() + 1) % 7
    else:
        first_row = 0

    rects = []
    cell = 12
    gap = 3
    start_x = 24
    start_y = 66
    for idx, (dt, cnt, lvl) in enumerate(grid_days):
        pos = first_row + idx
        col = pos // 7
        row = pos % 7
        if col >= 53:
            continue
        x = start_x + col * (cell + gap)
        y = start_y + row * (cell + gap)
        color = LEVEL_COLORS.get(lvl, LEVEL_COLORS[0])
        stroke = "#ffc83d" if dt == today_ist else "none"
        sw = "1" if dt == today_ist else "0"
        rects.append(
            f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2.5" '
            f'fill="{color}" stroke="{stroke}" stroke-width="{sw}">'
            f'<title>{dt}: {cnt} contributions</title></rect>'
        )

    sync_label = now_ist.strftime("%d %b %Y, %H:%M IST")
    width = 838
    height = 224
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">
  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12" fill="#0d0a05" stroke="#523c10" stroke-width="1.5" />
  <text x="24" y="34" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="14" font-weight="700" fill="#ffc83d">CONTRIBUTION MATRIX (52 WEEKS · IST)</text>
  <rect x="572" y="16" width="228" height="24" rx="12" fill="#1f1708" stroke="#856218" stroke-width="1" />
  <circle cx="586" cy="28" r="4" fill="#ffc83d" />
  <text x="598" y="32" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11" font-weight="600" fill="#ffe08a">Synced {sync_label}</text>
  <text x="24" y="52" font-family="system-ui, -apple-system, sans-serif" font-size="11.5" fill="#b8a888">{total} contributions (last 12m)  •  {curr_streak}d active streak  •  {longest_streak}d max  •  {active_days} active days  •  +{recent_week} last 7d</text>
  {''.join(rects)}
  <text x="24" y="196" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5" fill="#8f7e5e">github.com/{USERNAME} · zero-cache live sync</text>
  <text x="662" y="196" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5" fill="#8f7e5e">Less</text>
  <rect x="694" y="186" width="11" height="11" rx="2" fill="#1a1408" />
  <rect x="709" y="186" width="11" height="11" rx="2" fill="#5c3d09" />
  <rect x="724" y="186" width="11" height="11" rx="2" fill="#9a630b" />
  <rect x="739" y="186" width="11" height="11" rx="2" fill="#d99212" />
  <rect x="754" y="186" width="11" height="11" rx="2" fill="#ffc83d" />
  <text x="771" y="196" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5" fill="#8f7e5e">More</text>
</svg>
"""


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        try:
            total, days = fetch_via_graphql(token)
        except Exception:
            total, days = fetch_via_public_html()
    else:
        total, days = fetch_via_public_html()
    now_ist = datetime.now(IST)
    svg = render_svg(total, days, now_ist)
    out = Path(__file__).resolve().parents[2] / "profile" / "contributions.svg"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    print(f"Updated {out} ({total} contributions, synced {now_ist.isoformat()})")


if __name__ == "__main__":
    main()
