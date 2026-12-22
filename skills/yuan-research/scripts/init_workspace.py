#!/usr/bin/env python3
"""Initialize a structured Yuan-Research v1.2 report workspace."""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize a Yuan-Research report workspace.")
    parser.add_argument("--dir", required=True, help="Target workspace directory")
    parser.add_argument("--title", default="待定研究报告主标题", help="Initial report title")
    parser.add_argument("--subtitle", default="", help="Initial subtitle / scope")
    parser.add_argument("--layout", choices=["a4-bento-dense", "a4-editorial", "16x9-consulting"], default="a4-bento-dense")
    parser.add_argument(
        "--theme",
        choices=["botanical-emerald", "cobalt-dd", "economist", "mckinsey-navy", "monocle-paper", "tech-slate"],
        default="botanical-emerald",
    )
    parser.add_argument("--playbook", default="commercial-forensics-dd", help="Primary playbook slug")
    args = parser.parse_args()

    root = Path(args.dir).resolve()
    for sub in ("evidence", "assets/charts", "assets/illustrations", "dist"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    today = date.today().isoformat()
    brief = {
        "title": args.title,
        "subtitle": args.subtitle or f"深度尽调、可行性证伪与财务精算报告 · {today}",
        "date": today,
        "governing_question": "",
        "initial_hypothesis": "",
        "primary_playbook": args.playbook,
        "addon_playbooks": ["market-entry", "financial-modeling"],
        "layout": args.layout,
        "theme": args.theme,
        "art_style": "monocle-isometric" if args.theme in ("botanical-emerald", "monocle-paper") else "economist-print",
        "scope": {"geography": "中国本土", "historical_window": "2024-2025", "forecast_window": "2026E-2028E", "currency": "CNY"},
        "issue_tree": [],
        "review_score_format": "0.0 / 10 – 10.0 / 10",
    }
    brief_path = root / "00-brief.json"
    if not brief_path.exists():
        brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ledger_path = root / "02-ledger.json"
    if not ledger_path.exists():
        ledger_path.write_text(
            json.dumps({"metrics": {}, "sources": [], "conflicts_and_gaps": []}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print(f"Initialized workspace at {root} (layout={args.layout}, theme={args.theme})")


if __name__ == "__main__":
    main()
