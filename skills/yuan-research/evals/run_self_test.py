#!/usr/bin/env python3
"""End-to-end offline deterministic pipeline self-test for yuan-research v1.2."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_DIR / "scripts"


def run_cmd(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(f"Command failed: {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}\n")
        sys.exit(1)


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp_str:
        ws = Path(tmp_str) / "demo-report"
        run_cmd([sys.executable, str(SCRIPTS / "init_workspace.py"), "--dir", str(ws), "--title", "自检研报：多锚点与单笔订单验算", "--layout", "a4-bento-dense", "--theme", "botanical-emerald"])

        q_in = {
            "jobs": [
                {
                    "id": "rev_triangulation",
                    "type": "multi_anchor_triangulation",
                    "unit": "万元 RMB",
                    "anchors": [
                        {"name": "行业协会公示", "value": 19500},
                        {"name": "渠道实收加总", "value": 20800},
                        {"name": "300人人效反推", "value": 20400},
                    ],
                },
                {
                    "id": "voc_empirical",
                    "type": "voc_corpus_coding",
                    "attribute_lexicon": {"真实自然": ["自然", "清幽"], "礼盒体面": ["送礼", "礼盒"], "极致性价比": ["便宜", "划算"]},
                    "records": (
                        [{"brand": "品牌A", "text": "送礼礼盒体面而且味道自然"} for _ in range(24)]
                        + [{"brand": "品牌B", "text": "价格便宜划算适合自用"} for _ in range(24)]
                        + [{"brand": "品牌C", "text": "香气清幽自然"} for _ in range(24)]
                    ),
                },
            ]
        }
        (ws / "01-quant-inputs.json").write_text(json.dumps(q_in, ensure_ascii=False, indent=2), encoding="utf-8")
        run_cmd([sys.executable, str(SCRIPTS / "quant_engine.py"), "--input", str(ws / "01-quant-inputs.json"), "--out", str(ws / "02-quant-outputs.json")])

        results = json.loads((ws / "02-quant-outputs.json").read_text(encoding="utf-8"))["results"]
        if (results["rev_triangulation"]["reconciled_base"] != 20233.33
                or not results["rev_triangulation"]["converged"]
                or results["voc_empirical"]["sample_size_n"] != 72
                or results["voc_empirical"]["correspondence_ca"]["cumulative_2d_pct"] != 100):
            raise RuntimeError("Unexpected triangulation or corpus results")

        c_spec = {
            "charts": [
                {
                    "id": "chart-01",
                    "chart_type": "combo_bar_line",
                    "action_title": "三物理锚点收敛于 2.02 亿元，2026E 增速稳步回升至 14.5%",
                    "subtitle": "实收净营收（百万元 RMB）与同比增速（%）",
                    "categories": ["2024", "2025", "2026E"],
                    "bar_values": [178.0, 202.3, 231.6],
                    "line_values": [11.2, 13.6, 14.5],
                    "cagr_badge": "CAGR 14.1%",
                    "line_label": "同比增速",
                    "source": "quant_engine 确定性测算",
                    "confidence": "高",
                }
            ]
        }
        (ws / "03-charts-spec.json").write_text(json.dumps(c_spec, ensure_ascii=False, indent=2), encoding="utf-8")
        run_cmd([sys.executable, str(SCRIPTS / "render_charts.py"), "--spec", str(ws / "03-charts-spec.json"), "--theme", "botanical-emerald", "--out-dir", str(ws / "assets" / "charts")])

        ledger = {
            "sources": [{"id": "S1", "tier": "A", "title": "官方行业协会年报", "url": "https://example.org/report-2026"}],
            "metrics": {
                "net_rev": {
                    "label": "校准实收净营收",
                    "value": 202.3,
                    "unit": "百万元 RMB",
                    "period": "2025",
                    "confidence": "high",
                    "sources": ["S1"],
                }
            },
        }
        (ws / "02-ledger.json").write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
        (ws / "04-draft.md").write_text("2025 年校准实收净营收为 202.3 百万元 [1]，2026E 达 231.6 百万元。\n", encoding="utf-8")
        (ws / "05-polished.md").write_text("三组物理锚点将 2025 年实收净营收锁定在 202.3 百万元 [1]，预计 2026E 增至 231.6 百万元。\n", encoding="utf-8")

        for layout in ("a4-bento-dense", "a4-editorial", "16x9-consulting"):
            doc = {
                "blind_review_score": "8.5 / 10",
                "meta": {
                    "title": "自检研报：多锚点净营收校准与单笔订单验算",
                    "subtitle": "端到端确定性流水线回归验证",
                    "layout": layout,
                    "theme": "botanical-emerald",
                    "date": "2026-11-30",
                    "governing_thesis": "实收净营收锚定 202.3 百万元 [1]。",
                },
                "cockpit_kpis": [{"label": "校准净营收", "value": "¥2.02亿", "note": "三锚极差 6.4% [1]", "tone": "positive"}],
                "sections": [
                    {
                        "id": "sec-01",
                        "kicker": "REVENUE AUDIT",
                        "action_title": "三组独立物理锚点将实收净营收锁定在 2.02 亿元，剔除退货与折让影响",
                        "lead_summary": "剔除退货折让后极差仅 6.4% [1]。",
                        "blocks": [
                            {"type": "chart", "svg_path": "assets/charts/chart-01.svg"},
                            {"type": "prose", "paragraphs": ["三组物理锚点将 2025 年实收净营收锁定在 202.3 百万元 [1]。"]},
                        ],
                    }
                ],
                "limitations_and_gaps": ["未上市主体税表需在尽调阶段核验。"],
                "references": [{"tier": "A", "title": "官方行业协会年报", "publisher": "协会", "date": "2026-04", "url": "https://example.org/report-2026"}],
            }
            doc_path = ws / f"06-doc-{layout}.json"
            doc_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
            run_cmd([
                sys.executable,
                str(SCRIPTS / "validate_ledger.py"),
                "--ledger", str(ws / "02-ledger.json"),
                "--draft", str(ws / "04-draft.md"),
                "--polished", str(ws / "05-polished.md"),
                "--report-spec", str(doc_path),
                "--quant-out", str(ws / "02-quant-outputs.json"),
                "--offline",
            ])
            out_html = ws / "dist" / f"report-{layout}.html"
            run_cmd([sys.executable, str(SCRIPTS / "assemble_html.py"), "--doc", str(doc_path), "--out", str(out_html)])
            if out_html.stat().st_size <= 8000 or "三组独立物理锚点" not in out_html.read_text(encoding="utf-8"):
                raise RuntimeError(f"Invalid HTML output for {layout}")

    print("=== Yuan-Research Self-Test PASSED (quant_engine + render_charts + validate_ledger + 3 layouts HTML) ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
