"""One-decimal ten-point quality review contract across report entry points."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/yuan-research/scripts"
sys.path.insert(0, str(SCRIPTS))
import assemble_html
import render_charts
import review_scores
import validate_ledger


class ReviewTests(unittest.TestCase):
    def test_score_bounds_and_precision(self):
        for score in ["0.0 / 10", "8.5 / 10", "10.0 / 10"]:
            self.assertTrue(review_scores.valid_score(score))
            self.assertFalse(review_scores.invalid_review({"blind_review": {"score": score}}))
        for score in ["8 / 10", "9.50 / 10", "-0.1 / 10", "10.1 / 10", "8.5/10",
                      "8.5 / 100", 8.5, None, False]:
            with self.subTest(score=score):
                self.assertFalse(review_scores.valid_score(score))
                self.assertTrue(review_scores.invalid_review({"quality_score": score}))

    def test_legacy_ratings_and_labeled_prose(self):
        for snippet in ["盲审评分 9/10", "质量评分：8.0 / 100", "审校评分为 8.55 / 10",
                        chr(0x2605) * 4, "五" + "星制", "5" + "-star", "4.5 / " + "5"]:
            with self.subTest(snippet=snippet):
                self.assertTrue(review_scores.invalid_review(snippet))
        for snippet in ["质量评分为 8.5 / 10。", "Blind review score: 9.0 / 10.", "ODI 机会值 14.5",
                        "来源等级 A，市场占比 10.5%", "2026/5/12"]:
            self.assertFalse(review_scores.invalid_review(snippet))

    def test_report_and_ledger_nested_scores(self):
        invalid = {"meta": {"blind_review_score": "8.55 / 10"}}
        for validate in [validate_ledger.validate_ledger_obj, lambda doc: validate_ledger.validate_report_doc(doc, 0)]:
            self.assertIn(review_scores.SCORE_ERROR, validate(invalid)[0])
            valid = {"review": {"score": "8.5 / 10"}, "opportunity_score": 17.4}
            self.assertNotIn(review_scores.SCORE_ERROR, validate(valid)[0])

    def test_html_assembly_applies_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "审校.json"
            src.write_text(json.dumps({"review_score": "10 / 10"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "REVIEW_SCORE"):
                assemble_html.render_doc(src, Path(tmp) / "out.html")

    def test_heatmap_preserves_decimal_and_units(self):
        spec = dict(chart_type="heatmap_matrix", quality_scores=True, row_labels=["证据"],
                    col_labels=["甲", "乙"], matrix=[["8.0 / 10", "9.5 / 10"]])
        svg = render_charts.render_single(spec)
        self.assertIn(">8.0 / 10<", svg)
        self.assertIn(">9.5 / 10<", svg)
        with self.assertRaisesRegex(ValueError, "REVIEW_SCORE"):
            render_charts.render_single(dict(spec, matrix=[[8, 9]]))

    def test_brief_template_does_not_assign_a_rating(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(SCRIPTS / "init_workspace.py"), "--dir", tmp],
                           check=True, capture_output=True)
            brief = json.loads((Path(tmp) / "00-brief.json").read_text(encoding="utf-8"))
            self.assertEqual(brief["review_score_format"], "0.0 / 10 – 10.0 / 10")
            self.assertNotIn("review_score", brief)
