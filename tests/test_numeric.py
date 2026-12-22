"""Offline financial and statistical regression fixtures."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/yuan-research/scripts"
sys.path.insert(0, str(SCRIPTS))
import quant_engine as q
import render_charts as charts


class FinancialTests(unittest.TestCase):
    def reject(self, function, base, *changes):
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                function({**base, **change})

    def test_cagr_growth_and_decline(self):
        for end, pct in [(121, 10), (81, -10)]:
            result = q.job_cagr(dict(start_value=100, end_value=end, periods=2))
            self.assertEqual(result["cagr_pct"], pct)

    def test_invalid_numbers_and_overflow(self):
        self.reject(q.job_cagr, dict(start_value=1, periods=1, end_value=2),
                    *[dict(periods=v) for v in (0, -1, False, None, "NaN", float("inf"), "-Infinity")],
                    dict(start_value=1e-300, end_value=1e300), dict(end_value=1e300, periods=0.1))

    def test_market_rails_and_divergence(self):
        base = dict(top_down={"factors": [{"value": 125}, {"value": 100}], "divisor": 100},
                    bottom_up=75, weights={"top_down": 3, "bottom_up": 1})
        result = q.job_market_sizing(base)
        self.assertFalse(result["triangulation_passed"])
        self.assertEqual(result["tam"], 112.5)
        self.reject(q.job_market_sizing, base, dict(top_down=0), dict(bottom_up=-2),
                    dict(weights={"top_down": 0, "bottom_up": 0}), dict(weights={"top_down": -1}),
                    dict(sam_share_of_tam=1.1), dict(som_bottom_up_value=120),
                    dict(top_down={"factors": []}), dict(top_down={"factors": [{"value": 1}], "divisor": 0}))

    def test_anchor_bad_denominators(self):
        for bad in [dict(value=-1), dict(factors=[{"value": 2}], divisor=0), dict(value=0),
                    dict(value="inf"), dict(value=2, exclude_as_stale_outlier="false")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                q.job_multi_anchor_triangulation(dict(anchors=[dict(name="甲", value=2), dict(name="乙", **bad)]))

    def test_subscription_ue(self):
        base = dict(revenue_per_customer_period=50, period_churn_rate=0.1, gross_margin=0.8, cac=100)
        self.assertEqual(q.job_unit_economics(base)["ltv_to_cac"], 4)
        self.reject(q.job_unit_economics, base, dict(cac=0), dict(period_churn_rate=0),
                    dict(revenue_per_customer_period=-1), dict(variable_ops_rate=-0.1),
                    dict(variable_ops_rate=0.8), dict(fixed_costs_per_period=-1), dict(cac=1e-320))

    def test_channel_returns_and_real_losses(self):
        sc = dict(name="渠道", realized_price=25, odm_naked_cogs=10, fulfillment_shipping=3,
                  return_rate=0.9, inflate_ship_by_returns=True, is_baseline_proposal=True)
        out = q.job_channel_order_ue(dict(scenarios=[sc]))
        self.assertEqual(out["scenarios"][0]["fulfillment_shipping"], 30)
        self.assertEqual(out["scenarios"][0]["net_cm"], -15.5)
        self.assertIn("PROPOSAL_UE_NEGATIVE", out["warnings"][0])

    def test_channel_invalid(self):
        base = dict(name="渠道", realized_price=25, odm_naked_cogs=10)
        changes = [dict(realized_price=0), dict(realized_price=-5), dict(return_rate=1), dict(return_rate=-1),
                   dict(bom_breakdown={}), dict(bom_breakdown={"甲": -1}), dict(royalty_pct=1.1),
                   dict(paid_traffic_cost=-1), dict(parcel_weight_kg=0), dict(fulfillment_shipping="NaN")]
        self.reject(q.job_channel_order_ue, {}, dict(scenarios=[]),
                    *[dict(scenarios=[{**base, **change}]) for change in changes])

    period = dict(id="Y1", label="第一年", net_revenue=100, fixed_opex=50, channel_mkt_pct=0.3, cogs_pct=0.4)

    def test_36_month_cash_trough_and_break_even(self):
        periods = [self.period, dict(self.period, id="Y2", net_revenue=150),
                   dict(self.period, id="Y3", net_revenue=300)]
        result = q.job_rolling_pnl_tranche(dict(periods=periods, tranche_1_capital=29, front_gmv_return_rate=0.9))
        self.assertEqual(sum(row["months"] for row in result["periods"]), 36)
        self.assertEqual(result["peak_operating_cash_trough"], -25)
        self.assertFalse(result["tranche_1_covers_j_curve"])
        self.assertEqual(result["periods"][0]["front_gmv_est"], 1000)
        loss = q.job_rolling_pnl_tranche(dict(periods=[dict(self.period, cogs_pct=0.8)]))
        self.assertIsNone(loss["periods"][0]["bep_monthly_orders"])

    def test_exact_zero_margin_has_no_break_even(self):
        period = dict(self.period, net_revenue=0.1, fixed_opex=1, cogs_pct=0.7, channel_mkt_pct=0.3)
        row = q.job_rolling_pnl_tranche(dict(periods=[period]))["periods"][0]
        self.assertEqual(row["net_cm"], 0)
        self.assertIsNone(row["bep_monthly_orders"])
        self.assertIsNone(row["bep_monthly_revenue"])

    def test_break_even_units_and_rounding(self):
        job = dict(periods=[self.period], net_aov=6, unit="USD")
        with self.assertRaisesRegex(ValueError, "PNL_UNIT"):
            q.job_rolling_pnl_tranche(job)
        out = q.job_rolling_pnl_tranche(dict(job, revenue_unit_multiplier=1))
        self.assertEqual(out["periods"][0]["bep_monthly_orders"], 3)

    def test_invalid_pnl(self):
        invalid = [dict(months=0), dict(months=1.5), dict(headcount=-1), dict(headcount=1.2),
                   dict(include_in_cash_curve=False), dict(cogs_pct=-1), dict(channel_mkt_pct=1.1),
                   dict(net_revenue=0), dict(fixed_opex=-1), dict(net_revenue="Inf")]
        self.reject(q.job_rolling_pnl_tranche, dict(periods=[self.period]), dict(periods=[]),
                    dict(net_aov=0), dict(front_gmv_return_rate=1), dict(tranche_1_capital=-1),
                    *[dict(periods=[{**self.period, **change}]) for change in invalid])

    dcf = dict(fcff_stream=[10, 10], base_wacc=0.1, base_terminal_growth=0, diluted_shares=2)

    def test_constant_perpetuity(self):
        out = q.job_dcf_sensitivity(self.dcf)
        self.assertEqual(out["base_enterprise_value"], 100)
        self.assertEqual(out["sensitivity_matrix"][2][2], 50)
        self.assertEqual(out["terminal_value_share_pct"], 82.64)

    def test_close_dcf_axes_stay_distinct(self):
        out = q.job_dcf_sensitivity(dict(self.dcf, base_wacc=0.02001, base_terminal_growth=0.02))
        w, g = out["sensitivity_row_wacc_pct"], out["sensitivity_col_g_pct"]
        self.assertEqual((len(set(w)), len(set(g))), (5, 5))
        self.assertGreater(min(w), max(g))
        with self.assertRaisesRegex(ValueError, "DCF_GRID"):
            q.job_dcf_sensitivity(dict(self.dcf, wacc_grid=[0.1, 0.1]))

    def test_invalid_dcf_grid_and_base(self):
        self.reject(q.job_dcf_sensitivity, self.dcf, dict(fcff_stream=[]), dict(fcff_stream=[0]),
                    dict(base_wacc=0), dict(base_wacc=-1), dict(base_terminal_growth=-1),
                    dict(base_terminal_growth=0.1), dict(base_terminal_growth=0.11), dict(diluted_shares=0),
                    dict(wacc_grid=[]), dict(terminal_growth_grid=[0, 0.1]), dict(wacc_grid=[0.1, -1]),
                    dict(wacc_grid=["NaN"]), dict(fcff_stream=[1e308]))

    def test_projection_length(self):
        with self.assertRaisesRegex(ValueError, "DCF_LENGTH"):
            q.job_dcf_sensitivity(dict(base_revenue=100, growth_rates=[0, 0], ebit_margins=[0.2],
                                       base_wacc=0.1, base_terminal_growth=0.02))

    def test_cli_no_output_on_empty_duplicate_or_bad_batch(self):
        job = dict(type="dcf_sensitivity", id="估值", **self.dcf)
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "输入.json", Path(tmp) / "结果.json"
            for jobs in [[], [job, job], [job, dict(job, id="乙", base_wacc=float("nan"))]]:
                src.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
                proc = subprocess.run([sys.executable, str(SCRIPTS / "quant_engine.py"), "--input",
                                       str(src), "--out", str(dst)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 1)
                self.assertIn("QUANT_ERROR", proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)
                self.assertFalse(dst.exists())


class StatisticsTests(unittest.TestCase):
    ca = dict(brands=["甲", "乙", "丙"], attributes=["清新", "浓郁", "持久"])
    voc = dict(brands=ca["brands"], attribute_lexicon={"清新": ["清新", "清爽"], "浓郁": ["浓郁"], "持久": ["持久"]},
               records=[{"brand": "甲", "text": "清新又清爽，清新"}, {"brand": "乙", "text": "浓郁"},
                        {"brand": "丙", "text": "持久"}])

    def test_ca_inertia_and_scale(self):
        for scale in (1, 1e-50, 1e50):
            table = [[scale, 0, 0], [0, scale, 0], [0, 0, scale]]
            out = q.job_correspondence_ca(dict(self.ca, contingency_table=table))
            self.assertAlmostEqual(out["total_inertia"], 2)
            self.assertEqual(out["dim2_explained_pct"], 50)

    def test_ca_shape_and_mass(self):
        for table in [[], [[1, 2]] * 3, [[1, 2, 3]] * 2, [[1, 2, 3], [0, 1], [2, 3, 4]],
                      [[0, 1, 2]] * 3, [[0, 0, 0], [1, 2, 3], [2, 1, 3]], [[1, -1, 3]] * 3,
                      [["NaN", 2, 3]] * 3]:
            with self.subTest(table=table), self.assertRaises(ValueError):
                q.job_correspondence_ca(dict(self.ca, contingency_table=table))

    def test_ca_rank_and_solver(self):
        for table in [[[1, 1, 1]] * 3, [[1, 2, 3], [2, 1, 1], [2, 4, 6]]]:
            with self.assertRaisesRegex(ValueError, "CA_NO_INERTIA|CA_RANK"):
                q.job_correspondence_ca(dict(self.ca, contingency_table=table))
        with self.assertRaisesRegex(ValueError, "CA_NON_CONVERGENCE"):
            q._jacobi_eigen_symmetric([[1, 1], [1, 2]], max_iter=0)

    def test_chinese_document_frequency_and_csv_bom(self):
        result = q.job_voc_corpus_coding(self.voc)
        self.assertEqual(result["raw_contingency_counts"], [[1, 0, 0], [0, 1, 0], [0, 0, 1]])
        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp) / "评论.csv"
            csv.write_text("brand,text\n甲,清爽\n乙,浓郁\n丙,持久\n", encoding="utf-8-sig")
            self.assertEqual(result, q.job_voc_corpus_coding(dict(self.voc, records=[], records_path=str(csv))))

    def test_voc_smoothing_cannot_invent_evidence(self):
        for override in [dict(records=[]), dict(brands=[]), dict(brands=["甲", "乙", "缺失"]),
                         dict(records=[dict(brand="甲", text=" ")]), dict(laplace_smoothing=-1),
                         dict(attribute_lexicon=dict(self.voc["attribute_lexicon"], 新增=["未命中"])),
                         dict(attribute_lexicon=dict(self.voc["attribute_lexicon"], 新增=[""]))]:
            with self.subTest(change=override), self.assertRaises(ValueError):
                q.job_voc_corpus_coding(dict(self.voc, **override))

    def test_empirical_label_requires_sample(self):
        with self.assertRaisesRegex(ValueError, "MISSING_SAMPLE"):
            q.job_brand_cep_metrics(dict(brands=["甲"], cep_recall_rates={"甲": [1]}, data_provenance="survey"))
        with self.assertRaisesRegex(ValueError, "MISSING_SAMPLE"):
            q.job_correspondence_ca(dict(self.ca, data_provenance="survey",
                                         contingency_table=[[1, 0, 0], [0, 1, 0], [0, 0, 1]]))

    def test_cep_certain_event(self):
        result = q.job_brand_cep_metrics(dict(brands=["甲"], cep_recall_rates={"甲": [1, 0.5]}))
        self.assertEqual(result["brand_metrics"][0]["mental_penetration_pct"], 100)
        self.assertEqual(result["brand_metrics"][0]["network_size"], 1.5)

    def test_cep_invalid_inputs(self):
        for override in [dict(brands=[]), dict(cep_recall_rates={"甲": [0]}), dict(sample_size_n=0),
                         dict(explicit_mental_penetration={"甲": 0}), dict(search_volumes={"甲": 0}),
                         dict(cep_recall_rates={"甲": [1.1]}), dict(current_market_shares={"甲": -1})]:
            with self.subTest(change=override), self.assertRaises(ValueError):
                q.job_brand_cep_metrics({"brands": ["甲"], "cep_recall_rates": {"甲": [1]}, **override})

    def test_odi_domain(self):
        row = dict(outcome="便于携带", importance=9, satisfaction=4)
        self.assertEqual(q.job_odi_opportunity(dict(outcomes=[row]))["ranked_outcomes"][0]["opportunity_score"], 14)
        for outcomes in [[], [dict(row, importance=11)], [dict(row, satisfaction=0)]]:
            with self.assertRaises(ValueError):
                q.job_odi_opportunity(dict(outcomes=outcomes))

    def test_invalid_charts_and_axis(self):
        for chart in [dict(chart_type="combo_bar_line", categories=["甲"], bar_values=["Inf"]),
                      dict(chart_type="heatmap_matrix", row_labels=["甲"], col_labels=["乙"], matrix=[[None]]),
                      dict(chart_type="marimekko", columns=[dict(size=0, segments=[])]),
                      dict(chart_type="sankey", stages=[[dict(value=0)]], links=[{}]),
                      dict(chart_type="kpi_strip", kpis=[])]:
            with self.subTest(chart=chart), self.assertRaises(ValueError):
                charts.render_single(chart)
        with self.assertRaises(ValueError):
            charts.nice_axis_ticks(0, 1, 0)
