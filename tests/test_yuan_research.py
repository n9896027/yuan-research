#!/usr/bin/env python3
"""Unit and security boundary test suite for yuan-research v1.2."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "skills" / "yuan-research" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import assemble_html  # noqa: E402
import quant_engine  # noqa: E402
import render_charts  # noqa: E402
import validate_ledger  # noqa: E402


class TestQuantEngine(unittest.TestCase):
    def test_multi_anchor_and_channel_ue(self) -> None:
        tri = quant_engine.job_multi_anchor_triangulation({
            "id": "rev",
            "anchors": [
                {"name": "A", "value": 19500},
                {"name": "B", "value": 20200},
                {"name": "C", "value": 21000},
                {"name": "PR_Outlier", "value": 250000, "exclude_as_stale_outlier": True},
            ],
        })
        self.assertTrue(tri["converged"])
        self.assertEqual(tri["verified_anchor_count"], 3)
        self.assertAlmostEqual(tri["reconciled_base"], 20233.33, places=1)

        ue = quant_engine.job_channel_order_ue({
            "scenarios": [
                {
                    "name": "Self-livestream",
                    "realized_price": 129.0,
                    "return_rate": 0.16,
                    "odm_naked_cogs": 26.0,
                    "cma_and_tax_diff": 3.5,
                    "parcel_weight_kg": 1.15,
                    "inflate_ship_by_returns": True,
                    "platform_fee_pct": 0.045,
                    "paid_traffic_pct": 0.24,
                }
            ]
        })
        sc = ue["scenarios"][0]
        self.assertGreater(sc["net_cm_pct"], 30.0)

    def test_voc_corpus_coding_and_ca_provenance(self) -> None:
        records = (
            [{"brand": "Alpha", "text": "natural aroma and nice gift box"} for _ in range(25)]
            + [{"brand": "Beta", "text": "strong diffusion and budget price"} for _ in range(25)]
            + [{"brand": "Gamma", "text": "luxury vessel but expensive price"} for _ in range(25)]
        )
        res = quant_engine.job_voc_corpus_coding({
            "id": "voc",
            "attribute_lexicon": {
                "Natural": ["natural", "aroma"],
                "Gift": ["gift", "box"],
                "Diffusion": ["diffusion"],
                "Budget": ["budget"],
                "Luxury": ["luxury", "expensive"],
            },
            "records": records,
        })
        self.assertEqual(res["data_provenance"], "empirical_voc_corpus")
        self.assertEqual(res["sample_size_n"], 75)
        self.assertGreater(res["correspondence_ca"]["cumulative_2d_pct"], 70.0)


class TestChartEngine(unittest.TestCase):
    def test_nice_ticks_and_zero_side_suppression(self) -> None:
        n_min, n_max, ticks = render_charts.nice_axis_ticks(0.0, 8216.0, target_intervals=4)
        self.assertEqual(n_min, 0.0)
        self.assertIn(n_max, (10000.0, 9000.0))
        for t in ticks:
            self.assertEqual(t % 500, 0.0)

        svg_div = render_charts.render_single(
            {
                "chart_type": "diverging_bar",
                "action_title": "Price tier YoY divergence shows sharp bifurcation",
                "base_value": 0,
                "unit": "%",
                "drivers": [
                    {"label": "Premium", "low_outcome": 0, "high_outcome": 85.2},
                    {"label": "Mass", "low_outcome": -26.5, "high_outcome": 0},
                ],
            },
            "monocle-paper",
        )
        self.assertIn("85.2%", svg_div)
        self.assertIn("-26.5%", svg_div)
        # Base: 0% is allowed in header, but no standalone >0%< bar-end ghost label
        self.assertNotIn(">0%<", svg_div)

    def test_all_14_chart_renderers(self) -> None:
        specs = [
            {"chart_type": "combo_bar_line", "action_title": "Combo chart test title", "categories": ["2024", "2025", "2026E"], "bar_values": [86.8, 110.9, 152.5], "line_values": [15.3, 13.5, 10.5], "cagr_badge": "CAGR 11.9%", "line_label": "YoY"},
            {"chart_type": "waterfall", "action_title": "Waterfall bridge test title", "steps": [{"label": "Gross", "value": 100, "kind": "total"}, {"label": "Returns", "value": -18}, {"label": "Net", "value": 82, "kind": "total"}]},
            {"chart_type": "marimekko", "action_title": "Marimekko profit pool test", "columns": [{"label": "SegA", "size": 60, "segments": [{"name": "Top", "share": 40}, {"name": "Rest", "share": 60}]}, {"label": "SegB", "size": 40, "segments": [{"name": "Top", "share": 70}, {"name": "Rest", "share": 30}]}]},
            {"chart_type": "tornado", "action_title": "Tornado sensitivity test", "base_value": 20, "unit": "%", "drivers": [{"label": "CAC", "low_outcome": 12, "high_outcome": 28}]},
            {"chart_type": "football_field", "action_title": "Football field range test", "reference_value": 202, "methods": [{"label": "Anchor A", "low": 185, "mid": 200, "high": 215}]},
            {"chart_type": "quadrant_biplot", "action_title": "Biplot repulsion test", "points": [{"label": "BrandA", "x": -0.5, "y": -0.2, "kind": "brand"}, {"label": "BrandB", "x": -0.48, "y": -0.22, "kind": "brand"}, {"label": "Attr1", "x": -0.49, "y": -0.21, "kind": "attribute"}, {"label": "Hero", "x": 0.6, "y": 0.5, "highlight": True}]},
            {"chart_type": "sankey", "action_title": "Sankey flow test title", "stages": [[{"id": "r", "label": "Rev", "value": 100}], [{"id": "gp", "label": "GP", "value": 70}, {"id": "c", "label": "COGS", "value": 30}]], "links": [{"source": "r", "target": "gp", "value": 70}, {"source": "r", "target": "c", "value": 30}]},
            {"chart_type": "slopegraph", "action_title": "Slopegraph rank shift test", "left_period": "2023", "right_period": "2025", "series": [{"name": "A", "start": 15, "end": 28, "highlight": True}, {"name": "B", "start": 30, "end": 22}]},
            {"chart_type": "small_multiples", "action_title": "Small multiples trend test", "categories": ["Q1", "Q2", "Q3"], "panels": [{"name": "P1", "values": [10, 14, 19]}, {"name": "P2", "values": [12, 11, 10]}]},
            {"chart_type": "heatmap_matrix", "action_title": "Heatmap WACC x g matrix test", "row_labels": ["9%", "10%"], "col_labels": ["2%", "3%"], "matrix": [[120, 135], [105, 118]], "highlight_cell": [0, 1]},
            {"chart_type": "odi_opportunity", "action_title": "ODI opportunity gap test", "outcomes": [{"outcome": "Even scent diffusion", "importance": 9.2, "satisfaction": 4.1}]},
            {"chart_type": "kpi_strip", "kpis": [{"label": "TAM", "value": "110.9B", "delta": "+13.5%", "sparkline": [64, 75, 86, 98, 110]}]},
            {"chart_type": "stacked_100_bar", "action_title": "Stacked 100+ UE breakdown test", "bars": [{"label": "Self", "end_note": "+34.7%", "segments": [{"name": "BOM", "value": 20.2, "tone": "cogs"}, {"name": "Ship", "value": 10.6, "tone": "neutral"}, {"name": "Traffic", "value": 34.5, "tone": "traffic"}, {"name": "CM", "value": 34.7, "tone": "profit"}]}, {"label": "Loss", "end_note": "-4.2%亏", "segments": [{"name": "BOM", "value": 35.0, "tone": "cogs"}, {"name": "Fee", "value": 69.2, "tone": "fee"}]}]},
        ]
        for sp in specs:
            svg = render_charts.render_single(sp, "botanical-emerald")
            self.assertTrue(svg.startswith("<svg"))
            self.assertTrue(svg.endswith("</svg>"))


class TestSecurityAndValidationGates(unittest.TestCase):
    def test_ssrf_guard_blocks_loopback_and_private_ips(self) -> None:
        ok1, r1 = validate_ledger.is_public_http_url("http://localhost:8080/secret")
        self.assertFalse(ok1)
        self.assertEqual(r1, "BLOCKED_LOCAL_HOST")

        ok2, r2 = validate_ledger.is_public_http_url("http://127.0.0.1/admin")
        self.assertFalse(ok2)
        self.assertEqual(r2, "BLOCKED_PRIVATE_IP")

        ok3, r3 = validate_ledger.is_public_http_url("http://169.254.169.254/latest/meta-data/")
        self.assertFalse(ok3)
        self.assertEqual(r3, "BLOCKED_PRIVATE_IP")

    def test_prompt_leak_and_secret_preflight_blocked(self) -> None:
        doc = {
            "meta": {"title": "Valid Report", "layout": "a4-bento-dense"},
            "sections": [
                {
                    "action_title": "Action title with causal mechanism and 34.7% margin",
                    "blocks": [
                        {
                            "type": "illustration",
                            "image_path": "a.jpg",
                            "caption": "Supply chain overview",
                            "provenance_note": "Monocle Isometric · Zero Text",
                        }
                    ],
                }
            ],
            "references": [{"title": "Ref", "tier": "A", "url": "https://example.com"}],
        }
        errs, _ = validate_ledger.validate_report_doc(doc, 1)
        self.assertTrue(any("leaks internal image-prompt metadata" in e for e in errs))

        # Test secret preflight exit code 2 without echoing secret
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "02-ledger.json"
            fake_tok = "sk-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3"
            p.write_text(json.dumps({"note": fake_tok, "sources": [], "metrics": {}}), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "validate_ledger.py"), "--ledger", str(p), "--offline"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertNotIn(fake_tok, proc.stdout + proc.stderr)

    def test_provenance_sanitization_in_html(self) -> None:
        self.assertEqual(assemble_html.sanitize_provenance("Monocle Isometric Cutaway · Zero Text"), "")
        self.assertEqual(assemble_html.sanitize_provenance("华测检测实验示意图"), "华测检测实验示意图")


if __name__ == "__main__":
    unittest.main()
