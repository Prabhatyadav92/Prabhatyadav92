#!/usr/bin/env python3
"""Generate self-contained GitHub stats, languages, and contribution SVGs."""

import argparse
import html
import json
import os
import urllib.request
from pathlib import Path

QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      nodes {
        stargazerCount
        forkCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            date
          }
        }
      }
    }
  }
}
"""

PALETTE_COLORS = ["#2A827A", "#C47B52", "#111827", "#4B5563", "#7C9A92", "#D9A07E"]


def fetch_graphql(username: str, token: str) -> dict:
    payload = json.dumps({"query": QUERY, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "profile-stats-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_from_file(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    return json.loads(raw[raw.index("{"):])


def render_stats_svg(user: dict) -> str:
    repos = user["repositories"]["nodes"]
    total_repos = user["repositories"]["totalCount"]
    stars = sum(r["stargazerCount"] for r in repos)
    forks = sum(r["forkCount"] for r in repos)
    cc = user["contributionsCollection"]
    commits = cc["totalCommitContributions"]
    prs = cc["totalPullRequestContributions"]
    total_1y = cc["contributionCalendar"]["totalContributions"]

    rows = [
        ("Total Stars Earned", str(stars), "#C47B52"),
        ("Commits (Last 1Y)", str(commits), "#2A827A"),
        ("Total Contributions (1Y)", str(total_1y), "#2A827A"),
        ("Pull Requests", str(prs), "#C47B52"),
        ("Public Repositories", f"{total_repos} ({forks} forks)", "#111827"),
    ]

    items = []
    for i, (label, value, dot_color) in enumerate(rows):
        y = 66 + i * 22
        items.append(
            f'  <circle cx="32" cy="{y - 4}" r="3.5" fill="{dot_color}"/>\n'
            f'  <text x="46" y="{y}" fill="#596273" font-family="Arial,sans-serif" font-size="13">{html.escape(label)}</text>\n'
            f'  <text x="458" y="{y}" text-anchor="end" fill="#111827" font-family="monospace" font-size="13" font-weight="700">{html.escape(value)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="490" height="175" viewBox="0 0 490 175">
  <rect width="490" height="175" rx="12" fill="#F5F2EA"/>
  <rect x="0" y="0" width="5" height="175" rx="2.5" fill="#2A827A"/>
  <text x="26" y="34" fill="#2A827A" font-family="Arial,sans-serif" font-size="16" font-weight="700">GitHub Statistics</text>
  <text x="458" y="34" text-anchor="end" fill="#C47B52" font-family="monospace" font-size="11">LIVE / 1Y</text>
  <line x1="26" y1="45" x2="464" y2="45" stroke="#111827" stroke-opacity="0.08"/>
{chr(10).join(items)}
</svg>
"""


def render_languages_svg(user: dict) -> str:
    langs: dict[str, int] = {}
    for r in user["repositories"]["nodes"]:
        for e in r["languages"]["edges"]:
            name = e["node"]["name"]
            langs[name] = langs.get(name, 0) + e["size"]

    total = sum(langs.values()) or 1
    top = sorted(langs.items(), key=lambda x: -x[1])[:6]

    bar_x = 26.0
    bar_w = 438.0
    segments = []
    for i, (name, size) in enumerate(top):
        w = (size / total) * bar_w
        color = PALETTE_COLORS[i % len(PALETTE_COLORS)]
        segments.append(f'  <rect x="{bar_x:.2f}" y="58" width="{max(w, 2.0):.2f}" height="10" fill="{color}"/>')
        bar_x += w

    legend = []
    for i, (name, size) in enumerate(top):
        pct = (size / total) * 100
        col = i % 2
        row = i // 2
        x = 26 + col * 224
        y = 96 + row * 25
        color = PALETTE_COLORS[i % len(PALETTE_COLORS)]
        legend.append(
            f'  <circle cx="{x + 5}" cy="{y - 4}" r="4.5" fill="{color}"/>\n'
            f'  <text x="{x + 17}" y="{y}" fill="#111827" font-family="Arial,sans-serif" font-size="12.5" font-weight="600">{html.escape(name)}</text>\n'
            f'  <text x="{x + 206}" y="{y}" text-anchor="end" fill="#596273" font-family="monospace" font-size="12">{pct:.1f}%</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="490" height="175" viewBox="0 0 490 175">
  <defs>
    <clipPath id="bar-clip">
      <rect x="26" y="58" width="438" height="10" rx="5"/>
    </clipPath>
  </defs>
  <rect width="490" height="175" rx="12" fill="#F5F2EA"/>
  <rect x="0" y="0" width="5" height="175" rx="2.5" fill="#C47B52"/>
  <text x="26" y="34" fill="#2A827A" font-family="Arial,sans-serif" font-size="16" font-weight="700">Most Used Languages</text>
  <text x="464" y="34" text-anchor="end" fill="#C47B52" font-family="monospace" font-size="11">BY CODE SIZE</text>
  <g clip-path="url(#bar-clip)">
{chr(10).join(segments)}
  </g>
{chr(10).join(legend)}
</svg>
"""


def render_contributions_svg(user: dict) -> str:
    cal = user["contributionsCollection"]["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    recent = days[-31:]
    max_c = max((d["contributionCount"] for d in recent), default=1) or 1
    total_31 = sum(d["contributionCount"] for d in recent)

    left, right = 54.0, 964.0
    top, bottom = 68.0, 194.0
    w = right - left
    h = bottom - top

    pts = []
    for i, d in enumerate(recent):
        x = left + (i / max(len(recent) - 1, 1)) * w
        y = bottom - (d["contributionCount"] / max_c) * h
        pts.append((x, y, d["contributionCount"], d["date"]))

    line_d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y, _, _ in pts)
    area_d = f"M {left:.1f} {bottom:.1f} L " + " L ".join(f"{x:.1f} {y:.1f}" for x, y, _, _ in pts) + f" L {right:.1f} {bottom:.1f} Z"

    grid_lines = []
    for frac in (0.0, 0.5, 1.0):
        gy = bottom - frac * h
        val = int(round(frac * max_c))
        grid_lines.append(
            f'  <line x1="{left:.0f}" y1="{gy:.1f}" x2="{right:.0f}" y2="{gy:.1f}" stroke="#111827" stroke-opacity="0.08" stroke-dasharray="3 3"/>\n'
            f'  <text x="{left - 10:.0f}" y="{gy + 4:.1f}" text-anchor="end" fill="#596273" font-family="monospace" font-size="10">{val}</text>'
        )

    dots = []
    for x, y, count, _ in pts:
        if count > 0:
            dots.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="#C47B52" stroke="#F5F2EA" stroke-width="1.2"/>')

    x_labels = []
    for idx in (0, 10, 20, len(pts) - 1):
        if 0 <= idx < len(pts):
            x, _, _, date_str = pts[idx]
            anchor = "start" if idx == 0 else ("end" if idx == len(pts) - 1 else "middle")
            x_labels.append(
                f'  <text x="{x:.1f}" y="218" text-anchor="{anchor}" fill="#596273" font-family="monospace" font-size="10">{date_str[5:]}</text>'
            )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="236" viewBox="0 0 1000 236">
  <defs>
    <linearGradient id="area-grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2A827A" stop-opacity="0.32"/>
      <stop offset="100%" stop-color="#2A827A" stop-opacity="0.02"/>
    </linearGradient>
  </defs>
  <rect width="1000" height="236" rx="14" fill="#F5F2EA"/>
  <rect x="0" y="0" width="6" height="236" rx="3" fill="#2A827A"/>
  <text x="32" y="34" fill="#111827" font-family="Arial,sans-serif" font-size="17" font-weight="700">Contribution Activity (Last 31 Days)</text>
  <text x="964" y="34" text-anchor="end" fill="#C47B52" font-family="monospace" font-size="12">{total_31} CONTRIBUTIONS (31D) · {cal["totalContributions"]} (1Y)</text>
{chr(10).join(grid_lines)}
  <path d="{area_d}" fill="url(#area-grad)"/>
  <path d="{line_d}" fill="none" stroke="#2A827A" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>
{chr(10).join(dots)}
{chr(10).join(x_labels)}
</svg>
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--username", default="Prabhatyadav92")
    parser.add_argument("--input", type=Path, help="Optional local GraphQL JSON file")
    parser.add_argument("--out-dir", type=Path, default=Path("assets"))
    args = parser.parse_args()

    if args.input:
        data = load_from_file(args.input)
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            raise SystemExit("GITHUB_TOKEN or --input is required")
        data = fetch_graphql(args.username, token)

    user = data["data"]["user"]
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "stats.svg").write_text(render_stats_svg(user), encoding="utf-8")
    (args.out_dir / "languages.svg").write_text(render_languages_svg(user), encoding="utf-8")
    (args.out_dir / "contributions.svg").write_text(render_contributions_svg(user), encoding="utf-8")
    print("Generated stats.svg, languages.svg, and contributions.svg")


if __name__ == "__main__":
    main()
