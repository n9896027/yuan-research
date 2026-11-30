#!/usr/bin/env python3
"""
quant_engine.py — Deterministic financial, market-sizing, brand-science, and statistical modeling engine.
Zero external dependencies (Python 3 standard library only).

Supported job types in input JSON (`{"jobs": [...]}`):
  1. cagr               — Exact CAGR, delta, and period series interpolation
  2. market_sizing      — Top-Down x Bottom-Up x Supply-Side triangulation & divergence guard
  3. unit_economics     — LTV, CAC, LTV/CAC, CAC Payback, contribution margin & break-even
  4. dcf_sensitivity    — FCFF projection, Gordon Growth / Exit Multiple DCF & 2D WACC x g matrix
  5. odi_opportunity    — Tony Ulwick Opportunity Score (Importance + max(Importance - Satisfaction, 0))
  6. brand_cep_metrics  — Ehrenberg-Bass MMS, Mental Penetration (MPen), Network Size (NS) & ESoS
  7. correspondence_ca  — Exact Correspondence Analysis (CA) 2D coordinates via pure-Python Jacobi SVD
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any


def job_cagr(job: dict[str, Any]) -> dict[str, Any]:
    start = float(job["start_value"])
    end = float(job["end_value"])
    periods = float(job["periods"])
    if start <= 0 or end <= 0 or periods <= 0:
        raise ValueError(f"cagr job '{job.get('id')}' requires positive start_value, end_value, periods")
    rate = (end / start) ** (1.0 / periods) - 1.0
    return {
        "cagr": round(rate, 6),
        "cagr_pct": round(rate * 100.0, 2),
        "absolute_change": round(end - start, 4),
        "multiple": round(end / start, 3),
    }


def _eval_factors(factors: list[dict[str, Any]]) -> float:
    val = 1.0
    for f in factors:
        val *= float(f["value"])
    return val


def job_market_sizing(job: dict[str, Any]) -> dict[str, Any]:
    rails: dict[str, float] = {}
    rail_notes: dict[str, str] = {}
    for rail_key in ("top_down", "bottom_up", "supply_side"):
        spec = job.get(rail_key)
        if spec is None:
            continue
        if isinstance(spec, (int, float)):
            rails[rail_key] = float(spec)
        elif isinstance(spec, dict):
            if "value" in spec:
                rails[rail_key] = float(spec["value"])
            elif "factors" in spec:
                div = float(spec.get("divisor", 1.0))
                rails[rail_key] = _eval_factors(spec["factors"]) / div
            if "note" in spec:
                rail_notes[rail_key] = str(spec["note"])
    if len(rails) < 2:
        raise ValueError(f"market_sizing job '{job.get('id')}' requires at least 2 independent rails for triangulation")

    vals = list(rails.values())
    mean_val = sum(vals) / len(vals)
    max_div = (max(vals) - min(vals)) / mean_val if mean_val > 0 else 0.0
    threshold = float(job.get("max_divergence", 0.25))
    weights = job.get("weights", {})
    if weights:
        w_sum = sum(float(weights.get(k, 1.0)) for k in rails)
        reconciled_tam = sum(v * float(weights.get(k, 1.0)) for k, v in rails.items()) / w_sum
    else:
        reconciled_tam = mean_val

    sam_ratio = float(job.get("sam_share_of_tam", 0.35))
    som_bottom_up = job.get("som_bottom_up_value")
    sam = reconciled_tam * sam_ratio
    som = float(som_bottom_up) if som_bottom_up is not None else sam * float(job.get("som_share_of_sam", 0.08))

    warnings: list[str] = []
    if max_div > threshold:
        warnings.append(
            f"TRIANGULATION_DIVERGENCE_HIGH: 独立测算轨道最大相对偏差 {max_div*100:.1f}% 超过阈值 {threshold*100:.0f}%，必须在正文披露口径差异并复核渗透率假设"
        )
    if som_bottom_up is None and float(job.get("som_share_of_sam", 0.08)) >= 0.20:
        warnings.append("SOM_AGGRESSIVE_WARNING: 未提供自下而上渠道产能支撑且 SOM/SAM >= 20%，存在“拍脑袋拿份额”风险")

    return {
        "rails": {k: round(v, 4) for k, v in rails.items()},
        "rail_notes": rail_notes,
        "max_relative_divergence_pct": round(max_div * 100.0, 2),
        "triangulation_passed": max_div <= threshold,
        "tam": round(reconciled_tam, 3),
        "sam": round(sam, 3),
        "som": round(som, 3),
        "unit": job.get("unit", "USD Million"),
        "warnings": warnings,
    }


def job_unit_economics(job: dict[str, Any]) -> dict[str, Any]:
    rev_per_period = float(job["revenue_per_customer_period"])  # e.g. monthly ARPU or annual net AOV * freq
    gross_margin = float(job["gross_margin"])  # 0..1
    cac = float(job["cac"])
    churn_rate = float(job["period_churn_rate"])  # per period (e.g. monthly or annual)
    period_unit = job.get("period_unit", "month")
    variable_fulfillment = float(job.get("variable_ops_rate", 0.0))
    fixed_costs = float(job.get("fixed_costs_per_period", 0.0))

    if not (0 < gross_margin <= 1.0) or not (0 < churn_rate <= 1.0) or cac <= 0:
        raise ValueError(f"unit_economics job '{job.get('id')}' has invalid margin/churn/cac")

    contrib_margin_rate = gross_margin - variable_fulfillment
    contrib_per_period = rev_per_period * contrib_margin_rate
    if contrib_per_period <= 0:
        raise ValueError(f"unit_economics job '{job.get('id')}' has non-positive contribution margin")

    ltv = (rev_per_period * gross_margin) / churn_rate
    contrib_ltv = contrib_per_period / churn_rate
    ltv_cac = contrib_ltv / cac
    payback_periods = cac / contrib_per_period
    breakeven_customers = math.ceil(fixed_costs / contrib_per_period) if fixed_costs > 0 else None

    verdict = "healthy" if ltv_cac >= 3.0 else ("marginal" if ltv_cac >= 1.5 else "unviable_burn")
    return {
        "gross_ltv": round(ltv, 2),
        "contribution_ltv": round(contrib_ltv, 2),
        "cac": round(cac, 2),
        "ltv_to_cac": round(ltv_cac, 2),
        "payback_periods": round(payback_periods, 2),
        "period_unit": period_unit,
        "contribution_margin_pct": round(contrib_margin_rate * 100.0, 2),
        "breakeven_active_customers": breakeven_customers,
        "health_verdict": verdict,
    }


def _dcf_ev(fcffs: list[float], wacc: float, g: float) -> tuple[float, float, float]:
    if g >= wacc:
        raise ValueError(f"Invalid Gordon Growth: terminal_growth ({g:.4f}) >= wacc ({wacc:.4f})")
    pv_explicit = sum(cf / ((1.0 + wacc) ** (idx + 1)) for idx, cf in enumerate(fcffs))
    terminal_cf = fcffs[-1] * (1.0 + g)
    tv = terminal_cf / (wacc - g)
    pv_tv = tv / ((1.0 + wacc) ** len(fcffs))
    ev = pv_explicit + pv_tv
    tv_share = pv_tv / ev if ev != 0 else 0.0
    return ev, pv_explicit, tv_share


def job_dcf_sensitivity(job: dict[str, Any]) -> dict[str, Any]:
    if "fcff_stream" in job:
        fcffs = [float(x) for x in job["fcff_stream"]]
    else:
        rev = float(job["base_revenue"])
        growths = [float(x) for x in job["growth_rates"]]
        margins = [float(x) for x in job["ebit_margins"]]
        tax = float(job.get("tax_rate", 0.20))
        da_pct = float(job.get("da_pct_rev", 0.03))
        capex_pct = float(job.get("capex_pct_rev", 0.04))
        nwc_pct = float(job.get("delta_nwc_pct_rev", 0.02))
        fcffs = []
        for gr, mg in zip(growths, margins):
            rev = rev * (1.0 + gr)
            nopat = rev * mg * (1.0 - tax)
            cf = nopat + rev * da_pct - rev * capex_pct - rev * nwc_pct
            fcffs.append(round(cf, 4))

    base_wacc = float(job["base_wacc"])
    base_g = float(job["base_terminal_growth"])
    max_gdp_g = float(job.get("max_nominal_gdp_growth", 0.04))
    net_debt = float(job.get("net_debt", 0.0))
    shares = float(job.get("diluted_shares", 1.0))

    warnings: list[str] = []
    if base_g > max_gdp_g:
        warnings.append(f"TERMINAL_GROWTH_HIGH: 永续增长率 {base_g*100:.2f}% 超过长期名义 GDP 锚点 {max_gdp_g*100:.2f}%")

    base_ev, pv_exp, tv_share = _dcf_ev(fcffs, base_wacc, base_g)
    if tv_share > 0.80:
        warnings.append(f"TERMINAL_VALUE_DOMINANCE: 终值占企业价值比重达 {tv_share*100:.1f}% (>80%)，估值对远期假设高度敏感")

    base_eq = base_ev - net_debt
    base_per_share = base_eq / shares

    wacc_grid = [float(x) for x in job.get("wacc_grid", [base_wacc - 0.02, base_wacc - 0.01, base_wacc, base_wacc + 0.01, base_wacc + 0.02])]
    g_grid = [float(x) for x in job.get("terminal_growth_grid", [base_g - 0.01, base_g - 0.005, base_g, base_g + 0.005, base_g + 0.01])]

    matrix: list[list[float | None]] = []
    for w in wacc_grid:
        row: list[float | None] = []
        for g in g_grid:
            if g >= w - 0.002:
                row.append(None)
            else:
                ev, _, _ = _dcf_ev(fcffs, w, g)
                val = (ev - net_debt) / shares if shares != 1.0 else (ev - net_debt)
                row.append(round(val, 2))
        matrix.append(row)

    return {
        "projected_fcff": [round(x, 2) for x in fcffs],
        "base_enterprise_value": round(base_ev, 2),
        "base_pv_explicit_fcff": round(pv_exp, 2),
        "terminal_value_share_pct": round(tv_share * 100.0, 2),
        "base_equity_value": round(base_eq, 2),
        "base_value_per_share": round(base_per_share, 2),
        "sensitivity_row_wacc_pct": [round(w * 100.0, 2) for w in wacc_grid],
        "sensitivity_col_g_pct": [round(g * 100.0, 2) for g in g_grid],
        "sensitivity_matrix": matrix,
        "warnings": warnings,
    }


def job_odi_opportunity(job: dict[str, Any]) -> dict[str, Any]:
    items = []
    for row in job["outcomes"]:
        imp = float(row["importance"])
        sat = float(row["satisfaction"])
        opp = imp + max(imp - sat, 0.0)
        tier = "underserved_high_priority" if opp > 12.0 else ("appropriately_served" if opp >= 10.0 else "overserved_cut_cost")
        items.append({
            "outcome": row["outcome"],
            "importance": round(imp, 2),
            "satisfaction": round(sat, 2),
            "gap": round(imp - sat, 2),
            "opportunity_score": round(opp, 2),
            "tier": tier,
        })
    items.sort(key=lambda x: x["opportunity_score"], reverse=True)
    return {"ranked_outcomes": items}


def job_brand_cep_metrics(job: dict[str, Any]) -> dict[str, Any]:
    """Compute Ehrenberg-Bass Mental Market Share (MMS), Mental Penetration (MPen), Network Size (NS) & ESoS."""
    brands: list[str] = job["brands"]
    # cep_links: dict[brand -> list[float]] where each entry is % of respondents (0..1) linking brand to CEP_j
    cep_links: dict[str, list[float]] = job["cep_recall_rates"]
    search_vols: dict[str, float] = job.get("search_volumes", {})
    market_shares: dict[str, float] = job.get("current_market_shares", {})
    provenance = str(job.get("data_provenance", "heuristic_proxy"))
    sample_n = job.get("sample_size_n")

    total_links_all = sum(sum(cep_links[b]) for b in brands)
    total_search = sum(search_vols.values()) if search_vols else 0.0

    results = []
    for b in brands:
        rates = [float(p) for p in cep_links[b]]
        link_sum = sum(rates)
        mms = link_sum / total_links_all if total_links_all > 0 else 0.0
        # Independent-cue lower-bound approximation if raw respondent matrix isn't provided, or explicit mpen if supplied
        explicit_mpen = job.get("explicit_mental_penetration", {}).get(b)
        if explicit_mpen is not None:
            mpen = float(explicit_mpen)
        else:
            prob_none = 1.0
            for p in rates:
                prob_none *= max(0.0, 1.0 - min(p, 0.99))
            mpen = 1.0 - prob_none
        ns = link_sum / mpen if mpen > 1e-6 else 0.0
        sos = (float(search_vols[b]) / total_search) if (total_search > 0 and b in search_vols) else None
        som = float(market_shares[b]) if b in market_shares else None
        esos = (sos - som) if (sos is not None and som is not None) else None
        results.append({
            "brand": b,
            "mental_market_share_pct": round(mms * 100.0, 2),
            "mental_penetration_pct": round(mpen * 100.0, 2),
            "network_size": round(ns, 2),
            "share_of_search_pct": round(sos * 100.0, 2) if sos is not None else None,
            "esos_pct_pts": round(esos * 100.0, 2) if esos is not None else None,
        })
    results.sort(key=lambda x: x["mental_market_share_pct"], reverse=True)
    warnings: list[str] = []
    if provenance == "heuristic_proxy" or not sample_n:
        warnings.append(
            "CEP_HEURISTIC_PROXY: CEP 关联率基于公开口碑/白皮书定性编码推演（非大样本随机抽样问卷），图表底注与边界章节必须显式注明 `VoC 定性编码代理`"
        )
    return {
        "data_provenance": provenance,
        "sample_size_n": sample_n,
        "methodology_label": (
            f"实证抽样/评论语料 (N={sample_n})" if sample_n and provenance != "heuristic_proxy" else "公开口碑定性编码代理 (Heuristic VoC Proxy)"
        ),
        "brand_metrics": results,
        "warnings": warnings,
    }


def _jacobi_eigen_symmetric(mat: list[list[float]], max_iter: int = 200, eps: float = 1e-11) -> tuple[list[float], list[list[float]]]:
    """Pure-Python symmetric eigenvalue solver (Jacobi rotations) for small contingency matrices."""
    n = len(mat)
    a = [row[:] for row in mat]
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for _ in range(max_iter):
        p, q, max_val = 0, 1, 0.0
        for i in range(n):
            for j in range(i + 1, n):
                if abs(a[i][j]) > max_val:
                    max_val = abs(a[i][j])
                    p, q = i, j
        if max_val < eps:
            break
        diff = a[q][q] - a[p][p]
        if abs(a[p][q]) < eps:
            t = 0.0
        else:
            phi = diff / (2.0 * a[p][q])
            t = 1.0 / (abs(phi) + math.sqrt(phi * phi + 1.0))
            if phi < 0:
                t = -t
        c = 1.0 / math.sqrt(t * t + 1.0)
        s = t * c
        tau = s / (1.0 + c)
        h = t * a[p][q]
        a[p][p] -= h
        a[q][q] += h
        a[p][q] = a[q][p] = 0.0
        for i in range(n):
            if i != p and i != q:
                g_ip, g_iq = a[i][p], a[i][q]
                a[i][p] = a[p][i] = g_ip - s * (g_iq + tau * g_ip)
                a[i][q] = a[q][i] = g_iq + s * (g_ip - tau * g_iq)
            v_ip, v_iq = v[i][p], v[i][q]
            v[i][p] = v_ip - s * (v_iq + tau * v_ip)
            v[i][q] = v_iq + s * (v_ip - tau * v_iq)
    evals = [a[i][i] for i in range(n)]
    order = sorted(range(n), key=lambda idx: evals[idx], reverse=True)
    sorted_evals = [max(0.0, evals[idx]) for idx in order]
    # columns of v sorted
    sorted_vecs = [[v[row_i][idx] for idx in order] for row_i in range(n)]
    return sorted_evals, sorted_vecs


def job_correspondence_ca(job: dict[str, Any]) -> dict[str, Any]:
    """Exact 2D Correspondence Analysis (CA) on Brand x Attribute contingency table."""
    brands: list[str] = job["brands"]
    attrs: list[str] = job["attributes"]
    table: list[list[float]] = [[float(x) for x in row] for row in job["contingency_table"]]
    n_r, n_c = len(brands), len(attrs)
    grand_total = sum(sum(r) for r in table)
    if grand_total <= 0 or n_r < 3 or n_c < 3:
        raise ValueError("correspondence_ca requires >=3 brands, >=3 attributes, and positive counts")

    P = [[x / grand_total for x in r] for r in table]
    r_mass = [sum(P[i]) for i in range(n_r)]
    c_mass = [sum(P[i][j] for i in range(n_r)) for j in range(n_c)]

    # Standardized residuals S_ij = (P_ij - r_i * c_j) / sqrt(r_i * c_j)
    S = [
        [
            (P[i][j] - r_mass[i] * c_mass[j]) / math.sqrt(max(r_mass[i] * c_mass[j], 1e-12))
            for j in range(n_c)
        ]
        for i in range(n_r)
    ]
    # Compute S^T S (n_c x n_c)
    sts = [
        [sum(S[k][i] * S[k][j] for k in range(n_r)) for j in range(n_c)]
        for i in range(n_c)
    ]
    evals, V = _jacobi_eigen_symmetric(sts)
    total_inertia = sum(evals)
    sigma1 = math.sqrt(evals[0]) if evals[0] > 0 else 1e-9
    sigma2 = math.sqrt(evals[1]) if len(evals) > 1 and evals[1] > 0 else 1e-9

    # U = S * V / sigma
    U1 = [sum(S[i][j] * V[j][0] for j in range(n_c)) / sigma1 for i in range(n_r)]
    U2 = [sum(S[i][j] * V[j][1] for j in range(n_c)) / sigma2 for i in range(n_r)]

    # Principal coordinates: F = D_r^{-1/2} U Sigma ; G = D_c^{-1/2} V Sigma
    brand_points = []
    for i, b in enumerate(brands):
        inv_sqrt_r = 1.0 / math.sqrt(max(r_mass[i], 1e-12))
        brand_points.append({
            "label": b,
            "kind": "brand",
            "x": round(inv_sqrt_r * U1[i] * sigma1, 4),
            "y": round(inv_sqrt_r * U2[i] * sigma2, 4),
            "mass": round(r_mass[i], 4),
        })
    attr_points = []
    for j, a_name in enumerate(attrs):
        inv_sqrt_c = 1.0 / math.sqrt(max(c_mass[j], 1e-12))
        attr_points.append({
            "label": a_name,
            "kind": "attribute",
            "x": round(inv_sqrt_c * V[j][0] * sigma1, 4),
            "y": round(inv_sqrt_c * V[j][1] * sigma2, 4),
            "mass": round(c_mass[j], 4),
        })

    dim1_pct = (evals[0] / total_inertia * 100.0) if total_inertia > 0 else 0.0
    dim2_pct = (evals[1] / total_inertia * 100.0) if total_inertia > 0 and len(evals) > 1 else 0.0
    provenance = str(job.get("data_provenance", "heuristic_proxy"))
    sample_n = job.get("sample_size_n")
    warnings: list[str] = []
    if provenance == "heuristic_proxy" or not sample_n:
        warnings.append(
            "CA_HEURISTIC_PROXY: 对应分析列联表源自公开口碑定性编码代理（非大样本随机抽样问卷），图表副标题/底注须标注 `VoC 定性编码代理`"
        )
    return {
        "data_provenance": provenance,
        "sample_size_n": sample_n,
        "methodology_label": (
            f"实证词频/问卷列联表 (N={sample_n})" if sample_n and provenance != "heuristic_proxy" else "公开口碑定性编码代理 (Heuristic VoC Proxy)"
        ),
        "total_inertia": round(total_inertia, 5),
        "dim1_explained_pct": round(dim1_pct, 2),
        "dim2_explained_pct": round(dim2_pct, 2),
        "cumulative_2d_pct": round(dim1_pct + dim2_pct, 2),
        "brand_coordinates": brand_points,
        "attribute_coordinates": attr_points,
        "warnings": warnings,
    }


def job_voc_corpus_coding(job: dict[str, Any]) -> dict[str, Any]:
    """Deterministically build empirical Brand x Attribute contingency tables & CA coordinates from raw VoC reviews (JSON/CSV)."""
    import csv

    records: list[dict[str, Any]] = list(job.get("records", []))
    if job.get("records_path"):
        rpath = Path(job["records_path"]).expanduser().resolve()
        if rpath.suffix.lower() == ".csv":
            with rpath.open("r", encoding="utf-8-sig") as f:
                records.extend(list(csv.DictReader(f)))
        else:
            loaded = json.loads(rpath.read_text(encoding="utf-8"))
            records.extend(loaded if isinstance(loaded, list) else loaded.get("records", []))

    if not records:
        raise ValueError(f"voc_corpus_coding job '{job.get('id')}' received 0 review records")

    attr_lexicon: dict[str, list[str]] = job["attribute_lexicon"]
    attrs = list(attr_lexicon.keys())
    brands: list[str] = job.get("brands") or sorted({str(r["brand"]).strip() for r in records if r.get("brand")})
    smoothing = float(job.get("laplace_smoothing", 0.5))

    brand_doc_counts = {b: 0 for b in brands}
    raw_counts = [[0 for _ in attrs] for _ in brands]
    b_idx_map = {b: i for i, b in enumerate(brands)}

    for rec in records:
        b = str(rec.get("brand", "")).strip()
        if b not in b_idx_map:
            continue
        txt = str(rec.get("text", ""))
        brand_doc_counts[b] += 1
        bi = b_idx_map[b]
        for ai, a_name in enumerate(attrs):
            kws = attr_lexicon[a_name]
            if any(kw in txt for kw in kws):
                raw_counts[bi][ai] += 1

    has_zero = any(c == 0 for row in raw_counts for c in row)
    smoothed_table = [
        [float(c) + (smoothing if has_zero else 0.0) for c in row]
        for row in raw_counts
    ]
    total_n = sum(brand_doc_counts.values())
    ca_res = job_correspondence_ca({
        "brands": brands,
        "attributes": attrs,
        "contingency_table": smoothed_table,
        "data_provenance": "empirical_voc_corpus",
        "sample_size_n": total_n,
    })

    warnings: list[str] = []
    if total_n < 60:
        warnings.append(f"VOC_SAMPLE_SMALL: 原始评论样本量 N={total_n} (<60)，建议扩充评论抓取样本以稳定奇异值坐标")

    return {
        "data_provenance": "empirical_voc_corpus",
        "sample_size_n": total_n,
        "brand_sample_counts": brand_doc_counts,
        "attributes": attrs,
        "raw_contingency_counts": raw_counts,
        "correspondence_ca": ca_res,
        "warnings": warnings,
    }


def job_multi_anchor_triangulation(job: dict[str, Any]) -> dict[str, Any]:
    """Cross-verify private-company GMV/scale using 3-5 independent physical/operational anchors."""
    anchors_out = []
    verified_vals: list[float] = []
    warnings: list[str] = []

    for anc in job["anchors"]:
        if "value" in anc:
            val = float(anc["value"])
        else:
            div = float(anc.get("divisor", 1.0))
            val = _eval_factors(anc["factors"]) / div
        stale = bool(anc.get("exclude_as_stale_outlier", False))
        if not stale:
            verified_vals.append(val)
        anchors_out.append({
            "id": anc.get("id", anc["name"]),
            "name": anc["name"],
            "tier": anc.get("tier", "A/B"),
            "implied_value": round(val, 2),
            "excluded_outlier": stale,
            "note": anc.get("note", ""),
        })

    if len(verified_vals) < 2:
        raise ValueError(f"multi_anchor_triangulation '{job.get('id')}' requires >=2 active anchors")

    mean_v = sum(verified_vals) / len(verified_vals)
    spread = (max(verified_vals) - min(verified_vals)) / mean_v if mean_v > 0 else 0.0
    max_tol = float(job.get("max_spread", 0.22))
    if spread > max_tol:
        warnings.append(
            f"ANCHOR_SPREAD_HIGH: 有效物理锚点间相对极差 {spread*100:.1f}% > {max_tol*100:.0f}%，需核查客单价或人效口径差异"
        )

    conservative = round(min(verified_vals) * float(job.get("conservative_haircut", 0.90)), 2)
    bull = round(max(verified_vals) * float(job.get("bull_uplift", 1.15)), 2)
    return {
        "unit": job.get("unit", "万元 RMB"),
        "anchors": anchors_out,
        "verified_anchor_count": len(verified_vals),
        "max_relative_spread_pct": round(spread * 100.0, 2),
        "converged": spread <= max_tol,
        "reconciled_base": round(mean_v, 2),
        "conservative_bound": conservative,
        "bull_bound": bull,
        "warnings": warnings,
    }


def job_channel_order_ue(job: dict[str, Any]) -> dict[str, Any]:
    """Full-cost per-order Unit Economics across Chinese/global channels (returns, KOL pure comm, overweight shipping, related-party markup)."""
    scenarios_out = []
    warnings: list[str] = []

    for sc in job["scenarios"]:
        price = float(sc["realized_price"])
        ret_rate = float(sc.get("return_rate", 0.10))
        bom = sc.get("bom_breakdown")
        if isinstance(bom, dict):
            odm_cogs = sum(float(v) for v in bom.values())
        else:
            odm_cogs = float(sc["odm_naked_cogs"])

        rel_markup = float(sc.get("related_party_markup", 0.0))
        royalty = price * float(sc.get("royalty_pct", 0.0))
        related_total = rel_markup + royalty

        cma_tax = float(sc.get("cma_and_tax_diff", 0.0))
        weight_kg = float(sc.get("parcel_weight_kg", 0.85))
        if "fulfillment_shipping" in sc:
            ship_base = float(sc["fulfillment_shipping"])
        else:
            ship_base = 5.2 + max(0.0, math.ceil(weight_kg - 1.0)) * 3.2
        # Effective per-retained-order reverse shipping / return spoilage uplift
        effective_ship = round(ship_base / max(1.0 - ret_rate, 0.2), 2) if sc.get("inflate_ship_by_returns", False) else ship_base

        fulfill_gp = price - odm_cogs - related_total - cma_tax - effective_ship
        fulfill_gm_pct = (fulfill_gp / price * 100.0) if price > 0 else 0.0

        plat_fee = price * float(sc.get("platform_fee_pct", 0.02))
        kol_comm = price * float(sc.get("kol_commission_pct", 0.0))
        paid_ad = float(sc["paid_traffic_cost"]) if "paid_traffic_cost" in sc else price * float(sc.get("paid_traffic_pct", 0.0))
        agency_fee = float(sc.get("agency_fixed_alloc", 0.0)) + price * float(sc.get("agency_revshare_pct", 0.0))

        channel_deduct = plat_fee + kol_comm + paid_ad + agency_fee
        net_cm = fulfill_gp - channel_deduct
        net_cm_pct = (net_cm / price * 100.0) if price > 0 else 0.0
        total_cost_pct = ((price - net_cm) / price * 100.0) if price > 0 else 0.0

        if net_cm < 0 and sc.get("is_baseline_proposal", False):
            warnings.append(
                f"PROPOSAL_UE_NEGATIVE [{sc['name']}]: 每成交一单净亏 {net_cm:.2f} ({net_cm_pct:.1f}%)，边际贡献为负，放量即加速破产"
            )
        if (related_total + agency_fee) / max(price, 1.0) > 0.12:
            warnings.append(
                f"RELATED_PARTY_DRAIN [{sc['name']}]: 关联供货加价/授权费/代运营抽成合计抽走 {(related_total + agency_fee)/price*100:.1f}% 实收净价"
            )

        scenarios_out.append({
            "name": sc["name"],
            "realized_price": round(price, 2),
            "return_rate_pct": round(ret_rate * 100.0, 1),
            "parcel_weight_kg": round(weight_kg, 2),
            "odm_naked_cogs": round(odm_cogs, 2),
            "related_party_and_royalty": round(related_total, 2),
            "cma_and_tax_diff": round(cma_tax, 2),
            "fulfillment_shipping": round(effective_ship, 2),
            "fulfillment_gross_profit": round(fulfill_gp, 2),
            "fulfillment_gross_margin_pct": round(fulfill_gm_pct, 1),
            "platform_fee": round(plat_fee, 2),
            "kol_commission": round(kol_comm, 2),
            "paid_traffic_cost": round(paid_ad, 2),
            "agency_extract": round(agency_fee, 2),
            "channel_tax_pct": round(channel_deduct / price * 100.0, 1) if price > 0 else 0.0,
            "net_cm": round(net_cm, 2),
            "net_cm_pct": round(net_cm_pct, 1),
            "total_cost_ratio_pct": round(total_cost_pct, 1),
        })

    return {"currency": job.get("currency", "RMB"), "scenarios": scenarios_out, "warnings": warnings}


def job_rolling_pnl_tranche(job: dict[str, Any]) -> dict[str, Any]:
    """36-month multi-stage simulated P&L, Break-Even Point (BEP), and Tranche capital sufficiency audit."""
    tax_rate = float(job.get("tax_rate", 0.20))
    return_rate_display = float(job.get("front_gmv_return_rate", 0.10))
    aov = float(job.get("net_aov", 150.0))
    tranche_1 = float(job.get("tranche_1_capital", 0.0))
    periods_out = []
    cum_ebit = 0.0
    min_cum_cash = 0.0

    for p in job["periods"]:
        net_rev = float(p["net_revenue"])
        front_gmv = net_rev / max(1.0 - return_rate_display, 0.2)
        cogs = net_rev * float(p["cogs_pct"])
        gp = net_rev - cogs
        mkt = net_rev * float(p["channel_mkt_pct"])
        net_cm = gp - mkt
        opex = float(p["fixed_opex"])
        ebit = net_cm - opex
        net_inc = ebit * (1.0 - tax_rate) if ebit > 0 else ebit
        hc = int(p.get("headcount", 0))
        months = float(p.get("months", 12.0))

        if p.get("include_in_cash_curve", True):
            cum_ebit += ebit
            min_cum_cash = min(min_cum_cash, cum_ebit)

        cm_margin = (net_cm / net_rev) if net_rev > 0 else 0.0
        bep_rev = (opex / cm_margin) if cm_margin > 0 else None
        bep_monthly_rev = (bep_rev / months) if bep_rev is not None and months > 0 else None

        periods_out.append({
            "id": p["id"],
            "label": p["label"],
            "months": months,
            "headcount": hc,
            "front_gmv_est": round(front_gmv, 1),
            "net_revenue": round(net_rev, 1),
            "cogs": round(-cogs, 1),
            "cogs_pct": round(float(p["cogs_pct"]) * 100.0, 1),
            "gross_profit": round(gp, 1),
            "gross_margin_pct": round(gp / net_rev * 100.0, 1) if net_rev > 0 else 0.0,
            "channel_marketing": round(-mkt, 1),
            "channel_mkt_pct": round(float(p["channel_mkt_pct"]) * 100.0, 1),
            "net_cm": round(net_cm, 1),
            "net_cm_pct": round(cm_margin * 100.0, 1),
            "fixed_opex": round(-opex, 1),
            "opex_pct": round(opex / net_rev * 100.0, 1) if net_rev > 0 else 0.0,
            "ebit": round(ebit, 1),
            "ebit_margin_pct": round(ebit / net_rev * 100.0, 1) if net_rev > 0 else 0.0,
            "net_income": round(net_inc, 1),
            "net_margin_pct": round(net_inc / net_rev * 100.0, 1) if net_rev > 0 else 0.0,
            "bep_net_revenue": round(bep_rev, 1) if bep_rev is not None else None,
            "bep_monthly_revenue": round(bep_monthly_rev, 1) if bep_monthly_rev is not None else None,
            "bep_monthly_orders": round((bep_monthly_rev * 10000.0) / aov) if bep_monthly_rev is not None else None,
            "rev_per_capita": round(net_rev / hc, 1) if hc > 0 else None,
        })

    warnings: list[str] = []
    peak_burn = abs(min_cum_cash)
    if tranche_1 > 0 and peak_burn > tranche_1 * 0.85:
        warnings.append(f"TRANCHE_1_TIGHT: 累计经营最大现金消耗 {peak_burn:.1f} 逼近或超过首期实缴 {tranche_1:.1f} 的 85% 警戒线")

    return {
        "unit": job.get("unit", "万元 RMB"),
        "periods": periods_out,
        "peak_operating_cash_trough": round(min_cum_cash, 1),
        "tranche_1_covers_j_curve": (tranche_1 > peak_burn * 1.2) if tranche_1 > 0 else None,
        "warnings": warnings,
    }


DISPATCH = {
    "cagr": job_cagr,
    "market_sizing": job_market_sizing,
    "multi_anchor_triangulation": job_multi_anchor_triangulation,
    "unit_economics": job_unit_economics,
    "channel_order_ue": job_channel_order_ue,
    "rolling_pnl_tranche": job_rolling_pnl_tranche,
    "dcf_sensitivity": job_dcf_sensitivity,
    "odi_opportunity": job_odi_opportunity,
    "brand_cep_metrics": job_brand_cep_metrics,
    "correspondence_ca": job_correspondence_ca,
    "voc_corpus_coding": job_voc_corpus_coding,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run deterministic quantitative jobs for Yuan-Research.")
    parser.add_argument("--input", required=True, help="Input JSON file containing {'jobs': [...]}")
    parser.add_argument("--out", required=True, help="Output JSON file for computed results")
    args = parser.parse_args()

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    results: dict[str, Any] = {}
    all_warnings: list[str] = []

    for job in payload.get("jobs", []):
        jid = job["id"]
        jtype = job["type"]
        if jtype not in DISPATCH:
            sys.exit(f"ERROR: Unsupported quant job type '{jtype}' in job '{jid}'")
        res = DISPATCH[jtype](job)
        results[jid] = res
        for w in res.get("warnings", []):
            all_warnings.append(f"[{jid}] {w}")

    out_obj = {"status": "ok", "results": results, "warnings": all_warnings}
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Quant engine finished {len(results)} job(s) -> {out_path} ({len(all_warnings)} warning(s))")
    for w in all_warnings:
        print(f"  WARN: {w}")


if __name__ == "__main__":
    main()
