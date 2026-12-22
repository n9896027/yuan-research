#!/usr/bin/env python3
"""
quant_engine.py — Deterministic financial, market-sizing, brand-science, and statistical modeling engine.
Zero external dependencies (Python 3 standard library only).

Supported job types in input JSON (`{"jobs": [...]}`):
  1. cagr               — CAGR, delta and growth multiple
  2. market_sizing      — Top-Down x Bottom-Up x Supply-Side triangulation & divergence guard
  3. unit_economics     — LTV, CAC, LTV/CAC, CAC Payback, contribution margin & break-even
  4. dcf_sensitivity    — FCFF projection, Gordon Growth DCF & 2D WACC x g matrix
  5. odi_opportunity    — Tony Ulwick Opportunity Score (Importance + max(Importance - Satisfaction, 0))
  6. brand_cep_metrics  — Ehrenberg-Bass MMS, Mental Penetration (MPen), Network Size (NS) & ESoS
  7. correspondence_ca  — Exact Correspondence Analysis (CA) 2D coordinates via pure-Python Jacobi SVD
  8. voc_corpus_coding  — Review-level keyword counts and CA
  9. multi_anchor_triangulation — Independent operating estimates
 10. channel_order_ue   — Channel-specific per-order contribution
 11. rolling_pnl_tranche — Period P&L, break-even and cash trough
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from decimal import Decimal
from functools import wraps
from pathlib import Path
from typing import Any

from numeric import check_finite, count, items, labels, number, rate, retained


def checked_job(fn):
    """Keep the same error and finite-result contract for library and CLI callers."""
    @wraps(fn)
    def checked(job):
        try:
            check_finite(job)
            result = fn(job)
            check_finite(result)
            return result
        except KeyError as exc:
            raise ValueError(f"MISSING_FIELD: {exc}") from None
        except (TypeError, AttributeError, IndexError):
            raise ValueError(f"INVALID_STRUCTURE: {fn.__name__}") from None
        except ArithmeticError:
            raise ValueError(f"NUMERIC_RANGE: {fn.__name__}") from None
    return checked


def flag(obj: dict, key: str, default: bool = False) -> bool:
    value = obj.get(key, default)
    if type(value) is not bool:
        raise ValueError(f"INVALID_BOOLEAN: {key}")
    return value


def growth_rate(value: Any, field: str) -> float:
    n = number(value, field)
    if n <= -1:
        raise ValueError(f"OUT_OF_RANGE: {field} must exceed -1")
    return n


@checked_job
def job_cagr(job: dict[str, Any]) -> dict[str, Any]:
    start = number(job["start_value"], "start_value", positive=True)
    end = number(job["end_value"], "end_value", positive=True)
    periods = number(job["periods"], "periods", positive=True)
    multiple = number(end / start, "multiple", positive=True)
    rate = math.expm1(math.log(multiple) / periods)
    return {
        "cagr": round(rate, 6),
        "cagr_pct": round(rate * 100.0, 2),
        "absolute_change": round(end - start, 4),
        "multiple": round(multiple, 3),
    }


def _estimate(spec: dict) -> float:
    if "value" in spec:
        if "factors" in spec or "divisor" in spec:
            raise ValueError("AMBIGUOUS_ESTIMATE: supply value or factors with divisor")
        return number(spec["value"], "value", positive=True)
    divisor = number(spec.get("divisor", 1), "divisor", positive=True)
    product = math.prod(number(f["value"], "factor", positive=True)
                        for f in items(spec["factors"], "factors"))
    return number(product / divisor, "estimate", positive=True)


@checked_job
def job_market_sizing(job: dict[str, Any]) -> dict[str, Any]:
    rails: dict[str, float] = {}
    rail_notes: dict[str, str] = {}
    for rail_key in ("top_down", "bottom_up", "supply_side"):
        if rail_key not in job:
            continue
        spec = job[rail_key]
        if isinstance(spec, dict):
            rails[rail_key] = _estimate(spec)
            if "note" in spec:
                rail_notes[rail_key] = str(spec["note"])
        else:
            rails[rail_key] = number(spec, rail_key, positive=True)
    if len(rails) < 2:
        raise ValueError(f"market_sizing job '{job.get('id')}' requires at least 2 independent rails for triangulation")

    vals = list(rails.values())
    mean_val = math.fsum(vals) / len(vals)
    max_div = (max(vals) - min(vals)) / mean_val
    threshold = number(job.get("max_divergence", 0.25), "max_divergence", minimum=0)
    weights = job.get("weights", {})
    if not isinstance(weights, dict) or weights.keys() - rails.keys():
        raise ValueError("INVALID_WEIGHTS: unknown rail or invalid mapping")
    w = {k: number(weights.get(k, 1), "weight", minimum=0) for k in rails}
    w_sum = number(math.fsum(w.values()), "weight sum", positive=True)
    reconciled_tam = number(math.fsum(v * w[k] for k, v in rails.items()) / w_sum,
                            "tam", positive=True)

    sam_ratio = rate(job.get("sam_share_of_tam", 0.35), "sam_share_of_tam")
    som_ratio = rate(job.get("som_share_of_sam", 0.08), "som_share_of_sam")
    som_bottom_up = job.get("som_bottom_up_value")
    sam = reconciled_tam * sam_ratio
    som = (number(som_bottom_up, "som_bottom_up_value", minimum=0, maximum=sam)
           if som_bottom_up is not None else sam * som_ratio)

    warnings: list[str] = []
    if max_div > threshold:
        warnings.append(
            f"TRIANGULATION_DIVERGENCE_HIGH: 独立测算轨道最大相对偏差 {max_div*100:.1f}% 超过阈值 {threshold*100:.0f}%，必须在正文披露口径差异并复核渗透率假设"
        )
    if som_bottom_up is None and som_ratio >= 0.20:
        warnings.append("SOM_AGGRESSIVE_WARNING: 未提供自下而上渠道产能支撑且 SOM/SAM >= 20%，份额假设缺乏依据")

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


@checked_job
def job_unit_economics(job: dict[str, Any]) -> dict[str, Any]:
    rev_per_period = number(job["revenue_per_customer_period"], "revenue_per_customer_period", positive=True)  # e.g. monthly ARPU or annual net AOV * freq
    gross_margin = rate(job["gross_margin"], "gross_margin")  # 0..1
    cac = number(job["cac"], "cac", positive=True)
    churn_rate = rate(job["period_churn_rate"], "period_churn_rate")  # per period (e.g. monthly or annual)
    period_unit = job.get("period_unit", "month")
    variable_fulfillment = rate(job.get("variable_ops_rate", 0.0), "variable_ops_rate")
    fixed_costs = number(job.get("fixed_costs_per_period", 0.0), "fixed_costs_per_period", minimum=0)

    if not gross_margin or not churn_rate:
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
    wacc = number(wacc, "wacc", positive=True)
    g = growth_rate(g, "terminal_growth")
    if g >= wacc or math.isclose(wacc, g, rel_tol=1e-12):
        raise ValueError("DCF_SPREAD: WACC must exceed terminal growth with a stable positive spread")
    flows = [number(cf, "fcff") for cf in items(fcffs, "fcff_stream")]
    pv_explicit = math.fsum(cf / (1.0 + wacc) ** year for year, cf in enumerate(flows, 1))
    terminal_cf = flows[-1] * (1.0 + g)
    tv = terminal_cf / (wacc - g)
    pv_tv = tv / ((1.0 + wacc) ** len(fcffs))
    ev = number(pv_explicit + pv_tv, "enterprise value")
    if abs(ev) <= 1e-12 * max(abs(pv_explicit), abs(pv_tv)):
        raise ValueError("DCF_ZERO_EV: terminal value share undefined")
    tv_share = pv_tv / ev
    return ev, pv_explicit, tv_share


def _axis_percentages(axis: list[float]) -> list[float]:
    # Two-decimal labels can merge distinct scenarios near the Gordon boundary.
    values = [number(x * 100, "grid percentage") for x in axis]
    labels_pct = [float(f"{x:.12g}") for x in values]
    if len(set(labels_pct)) != len(axis):
        raise ValueError("DCF_GRID: repeated or indistinguishable axis values")
    return labels_pct


@checked_job
def job_dcf_sensitivity(job: dict[str, Any]) -> dict[str, Any]:
    if "fcff_stream" in job:
        fcffs = [number(x, "fcff") for x in items(job["fcff_stream"], "fcff_stream")]
    else:
        rev = number(job["base_revenue"], "base_revenue", positive=True)
        growths = [growth_rate(x, "growth") for x in items(job["growth_rates"], "growth_rates")]
        margins = [number(x, "margin") for x in items(job["ebit_margins"], "ebit_margins")]
        if len(growths) != len(margins):
            raise ValueError("DCF_LENGTH: growth_rates and ebit_margins must align")
        tax = rate(job.get("tax_rate", 0.20), "tax_rate")
        da_pct = number(job.get("da_pct_rev", 0.03), "da_pct_rev", minimum=0)
        capex_pct = number(job.get("capex_pct_rev", 0.04), "capex_pct_rev", minimum=0)
        nwc_pct = number(job.get("delta_nwc_pct_rev", 0.02), "delta_nwc_pct_rev")
        fcffs = []
        for gr, mg in zip(growths, margins):
            rev = rev * (1.0 + gr)
            nopat = rev * mg * (1.0 - tax)
            cf = nopat + rev * da_pct - rev * capex_pct - rev * nwc_pct
            fcffs.append(number(cf, "projected_fcff"))

    base_wacc = number(job["base_wacc"], "base_wacc", positive=True)
    base_g = growth_rate(job["base_terminal_growth"], "base_terminal_growth")
    max_gdp_g = number(job.get("max_nominal_gdp_growth", 0.04), "max_nominal_gdp_growth")
    net_debt = number(job.get("net_debt", 0.0), "net_debt")
    shares = number(job.get("diluted_shares", 1.0), "diluted_shares", positive=True)

    warnings: list[str] = []
    if base_g > max_gdp_g:
        warnings.append(f"TERMINAL_GROWTH_HIGH: 永续增长率 {base_g*100:.2f}% 超过长期名义 GDP 锚点 {max_gdp_g*100:.2f}%")

    base_ev, pv_exp, tv_share = _dcf_ev(fcffs, base_wacc, base_g)
    if tv_share > 0.80:
        warnings.append(f"TERMINAL_VALUE_DOMINANCE: 终值占企业价值比重达 {tv_share*100:.1f}% (>80%)，估值对远期假设高度敏感")

    base_eq = base_ev - net_debt
    base_per_share = base_eq / shares

    # Narrow only generated axes near the boundary. Never silently mask a supplied cell.
    step = min(0.01, (base_wacc - base_g) / 4, base_wacc / 3, (1 + base_g) / 2)
    offsets = range(-2, 3)
    wacc_grid = items(job.get("wacc_grid", [base_wacc + i * step for i in offsets]), "wacc_grid")
    g_grid = items(job.get("terminal_growth_grid", [base_g + i * step / 2 for i in offsets]), "terminal_growth_grid")
    wacc_grid = [number(w, "wacc_grid", positive=True) for w in wacc_grid]
    g_grid = [growth_rate(g, "terminal_growth_grid") for g in g_grid]
    row_percentages = _axis_percentages(wacc_grid)
    col_percentages = _axis_percentages(g_grid)
    if min(row_percentages) <= max(col_percentages):
        raise ValueError("DCF_SPREAD: every WACC must exceed every terminal growth rate")
    matrix = []
    for w in wacc_grid:
        row = []
        for g in g_grid:
            ev, _, _ = _dcf_ev(fcffs, w, g)
            row.append(round((ev - net_debt) / shares, 2))
        matrix.append(row)

    return {
        "projected_fcff": [round(x, 2) for x in fcffs],
        "base_enterprise_value": round(base_ev, 2),
        "base_pv_explicit_fcff": round(pv_exp, 2),
        "terminal_value_share_pct": round(tv_share * 100.0, 2),
        "base_equity_value": round(base_eq, 2),
        "base_value_per_share": round(base_per_share, 2),
        "sensitivity_row_wacc_pct": row_percentages,
        "sensitivity_col_g_pct": col_percentages,
        "sensitivity_matrix": matrix,
        "warnings": warnings,
    }


@checked_job
def job_odi_opportunity(job: dict[str, Any]) -> dict[str, Any]:
    ranked = []
    outcomes = items(job["outcomes"], "outcomes")
    labels([row["outcome"] for row in outcomes], "outcomes")
    for row in outcomes:
        imp = number(row["importance"], "importance", minimum=1, maximum=10)
        sat = number(row["satisfaction"], "satisfaction", minimum=1, maximum=10)
        opp = imp + max(imp - sat, 0.0)
        tier = "underserved_high_priority" if opp > 12.0 else ("appropriately_served" if opp >= 10.0 else "overserved_cut_cost")
        ranked.append({
            "outcome": row["outcome"],
            "importance": round(imp, 2),
            "satisfaction": round(sat, 2),
            "gap": round(imp - sat, 2),
            "opportunity_score": round(opp, 2),
            "tier": tier,
        })
    ranked.sort(key=lambda x: x["opportunity_score"], reverse=True)
    return {"ranked_outcomes": ranked}


@checked_job
def job_brand_cep_metrics(job: dict[str, Any]) -> dict[str, Any]:
    """Compute Ehrenberg-Bass Mental Market Share (MMS), Mental Penetration (MPen), Network Size (NS) & ESoS."""
    brands = labels(job["brands"], "brands")
    links = job["cep_recall_rates"]
    volumes = job.get("search_volumes", {})
    shares = job.get("current_market_shares", {})
    explicit = job.get("explicit_mental_penetration", {})
    if any(not isinstance(m, dict) or m.keys() - set(brands) for m in (links, volumes, shares, explicit)):
        raise ValueError("CEP_MAPPING: expected brand-keyed mappings")
    if "search_volumes" in job and set(volumes) != set(brands):
        raise ValueError("CEP_SEARCH: volumes must cover the full comparison set")
    provenance = str(job.get("data_provenance", "heuristic_proxy"))
    sample_n = count(job["sample_size_n"], "sample_size_n") if "sample_size_n" in job else None
    if provenance != "heuristic_proxy" and sample_n is None:
        raise ValueError("MISSING_SAMPLE: observed data requires sample_size_n")

    recall = {b: [rate(p, "recall") for p in items(links[b], "cep_recall_rates")] for b in brands}
    if len({len(row) for row in recall.values()}) != 1:
        raise ValueError("CEP_SHAPE: inconsistent recall lengths")
    total_links_all = number(math.fsum(map(math.fsum, recall.values())), "total links", positive=True)
    search = {b: number(v, "search_volumes", minimum=0) for b, v in volumes.items()}
    total_search = number(math.fsum(search.values()), "total search", positive=True) if search else None

    results = []
    for b in brands:
        rates = recall[b]
        link_sum = math.fsum(rates)
        mms = link_sum / total_links_all
        if b in explicit:
            mpen = rate(explicit[b], "mental penetration")
            if mpen < max(rates) or mpen > link_sum:
                raise ValueError("CEP_PENETRATION: inconsistent with recall rates")
        else:
            # Probability of at least one independent cue, including rare and certain events.
            mpen = 1.0 if 1 in rates else -math.expm1(math.fsum(math.log1p(-p) for p in rates))
        ns = link_sum / number(mpen, "mental penetration", positive=True)
        sos = search[b] / total_search if search else None
        som = rate(shares[b], "current_market_shares") if b in shares else None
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
    else:
        raise ValueError("CA_NON_CONVERGENCE: Jacobi rotation limit exceeded")
    evals = [a[i][i] for i in range(n)]
    order = sorted(range(n), key=lambda idx: evals[idx], reverse=True)
    sorted_evals = [max(0.0, evals[idx]) for idx in order]
    # columns of v sorted
    sorted_vecs = [[v[row_i][idx] for idx in order] for row_i in range(n)]
    return sorted_evals, sorted_vecs


@checked_job
def job_correspondence_ca(job: dict[str, Any]) -> dict[str, Any]:
    """Exact 2D Correspondence Analysis (CA) on Brand x Attribute contingency table."""
    brands = labels(job["brands"], "brands")
    attrs = labels(job["attributes"], "attributes")
    table = [[number(x, "count", minimum=0) for x in items(row, "row")]
             for row in items(job["contingency_table"], "contingency_table")]
    n_r, n_c = len(brands), len(attrs)
    if n_r < 3 or n_c < 3 or len(table) != n_r or any(len(r) != n_c for r in table):
        raise ValueError("CA_SHAPE: expected matching rows and columns of at least 3 x 3")
    grand_total = number(math.fsum(map(math.fsum, table)), "grand_total", positive=True)
    P = [[x / grand_total for x in r] for r in table]
    r_mass = list(map(math.fsum, P))
    c_mass = list(map(math.fsum, zip(*P)))
    if min(r_mass + c_mass) <= 0:
        raise ValueError("CA_ZERO_MASS: empty row or column")

    # Standardized residuals S_ij = (P_ij - r_i * c_j) / sqrt(r_i * c_j)
    S = [
        [
            (P[i][j] - r_mass[i] * c_mass[j]) / (math.sqrt(r_mass[i]) * math.sqrt(c_mass[j]))
            for j in range(n_c)
        ]
        for i in range(n_r)
    ]
    # Compute S^T S (n_c x n_c)
    sts = [
        [sum(S[k][i] * S[k][j] for k in range(n_r)) for j in range(n_c)]
        for i in range(n_c)
    ]
    trace = math.fsum(sts[i][i] for i in range(n_c))
    if trace <= 1e-14:
        raise ValueError("CA_NO_INERTIA: no identifiable association")
    evals, V = _jacobi_eigen_symmetric(sts, max_iter=max(200, 10 * n_c**2), eps=trace * 1e-13)
    total_inertia = math.fsum(evals)
    if evals[1] <= total_inertia * 1e-10:
        raise ValueError("CA_RANK: two independent dimensions required")
    sigma1, sigma2 = math.sqrt(evals[0]), math.sqrt(evals[1])

    # U = S * V / sigma
    U1 = [sum(S[i][j] * V[j][0] for j in range(n_c)) / sigma1 for i in range(n_r)]
    U2 = [sum(S[i][j] * V[j][1] for j in range(n_c)) / sigma2 for i in range(n_r)]

    # Principal coordinates: F = D_r^{-1/2} U Sigma ; G = D_c^{-1/2} V Sigma
    brand_points = []
    for i, b in enumerate(brands):
        inv_sqrt_r = 1.0 / math.sqrt(r_mass[i])
        brand_points.append({
            "label": b,
            "kind": "brand",
            "x": round(inv_sqrt_r * U1[i] * sigma1, 4),
            "y": round(inv_sqrt_r * U2[i] * sigma2, 4),
            "mass": round(r_mass[i], 4),
        })
    attr_points = []
    for j, a_name in enumerate(attrs):
        inv_sqrt_c = 1.0 / math.sqrt(c_mass[j])
        attr_points.append({
            "label": a_name,
            "kind": "attribute",
            "x": round(inv_sqrt_c * V[j][0] * sigma1, 4),
            "y": round(inv_sqrt_c * V[j][1] * sigma2, 4),
            "mass": round(c_mass[j], 4),
        })

    dim1_pct = evals[0] / total_inertia * 100.0
    dim2_pct = evals[1] / total_inertia * 100.0
    provenance = str(job.get("data_provenance", "heuristic_proxy"))
    sample_n = count(job["sample_size_n"], "sample_size_n") if "sample_size_n" in job else None
    if provenance != "heuristic_proxy" and sample_n is None:
        raise ValueError("MISSING_SAMPLE: observed data requires sample_size_n")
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
        "total_inertia": total_inertia,
        "dim1_explained_pct": round(dim1_pct, 2),
        "dim2_explained_pct": round(dim2_pct, 2),
        "cumulative_2d_pct": round(dim1_pct + dim2_pct, 2),
        "brand_coordinates": brand_points,
        "attribute_coordinates": attr_points,
        "warnings": warnings,
    }


@checked_job
def job_voc_corpus_coding(job: dict[str, Any]) -> dict[str, Any]:
    """Deterministically build empirical Brand x Attribute contingency tables & CA coordinates from raw VoC reviews (JSON/CSV)."""
    import csv

    if not isinstance(job.get("records", []), list):
        raise ValueError("VOC_RECORDS: expected list")
    records = list(job.get("records", []))
    if job.get("records_path"):
        rpath = Path(job["records_path"]).expanduser().resolve()
        if rpath.suffix.lower() not in (".json", ".csv") or rpath.name.startswith(".env"):
            raise ValueError("VOC_FILE: expected JSON or CSV")
        if rpath.suffix.lower() == ".csv":
            with rpath.open("r", encoding="utf-8-sig") as f:
                records.extend(list(csv.DictReader(f)))
        else:
            loaded = json.loads(rpath.read_text(encoding="utf-8"))
            records.extend(loaded if isinstance(loaded, list) else loaded.get("records", []))

    if not records:
        raise ValueError(f"voc_corpus_coding job '{job.get('id')}' received 0 review records")

    attr_lexicon: dict[str, list[str]] = job["attribute_lexicon"]
    attrs = labels(list(attr_lexicon), "attributes")
    for attr in attrs:
        labels(attr_lexicon[attr], "keywords")
    for record in records:
        for key in ("brand", "text"):
            if not isinstance(record.get(key), str) or not record[key].strip():
                raise ValueError(f"VOC_RECORD: missing or empty {key}")
    observed = sorted({r["brand"].strip() for r in records})
    brands = labels(job.get("brands", observed), "brands")
    smoothing = number(job.get("laplace_smoothing", 0.5), "laplace_smoothing", minimum=0)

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

    if not all(brand_doc_counts.values()):
        raise ValueError("VOC_EMPTY_BRAND: selected brand has no records")
    has_zero = any(c == 0 for row in raw_counts for c in row)
    total_n = sum(brand_doc_counts.values())
    ca_input = {
        "brands": brands,
        "attributes": attrs,
        "contingency_table": raw_counts,
        "data_provenance": "empirical_voc_corpus",
        "sample_size_n": total_n,
    }
    # Smoothing must not create missing evidence or a second dimension.
    ca_res = job_correspondence_ca(ca_input)
    if has_zero and smoothing:
        ca_input["contingency_table"] = [[c + smoothing for c in row] for row in raw_counts]
        ca_res = job_correspondence_ca(ca_input)

    warnings: list[str] = []
    if total_n < 60:
        warnings.append(f"VOC_SAMPLE_SMALL: 原始评论样本量 N={total_n} (<60)，建议扩充评论抓取样本以稳定奇异值坐标")

    return {
        "data_provenance": "empirical_voc_corpus",
        "sample_size_n": total_n,
        "brands": brands,
        "brand_sample_counts": brand_doc_counts,
        "attributes": attrs,
        "raw_contingency_counts": raw_counts,
        "correspondence_ca": ca_res,
        "warnings": warnings,
    }


@checked_job
def job_multi_anchor_triangulation(job: dict[str, Any]) -> dict[str, Any]:
    """Cross-verify private-company GMV/scale using 3-5 independent physical/operational anchors."""
    anchors_out = []
    verified_vals: list[float] = []
    warnings: list[str] = []

    anchors = items(job["anchors"], "anchors")
    labels([a.get("id", a["name"]) for a in anchors], "anchors")
    for anc in anchors:
        val = _estimate(anc)
        stale = flag(anc, "exclude_as_stale_outlier")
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

    mean_v = math.fsum(verified_vals) / len(verified_vals)
    spread = (max(verified_vals) - min(verified_vals)) / mean_v
    max_tol = number(job.get("max_spread", 0.22), "max_spread", minimum=0)
    if spread > max_tol:
        warnings.append(
            f"ANCHOR_SPREAD_HIGH: 有效物理锚点间相对极差 {spread*100:.1f}% > {max_tol*100:.0f}%，需核查客单价或人效口径差异"
        )

    conservative = round(min(verified_vals) * rate(job.get("conservative_haircut", 0.90), "conservative_haircut"), 2)
    bull = round(max(verified_vals) * number(job.get("bull_uplift", 1.15), "bull_uplift", minimum=1), 2)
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


@checked_job
def job_channel_order_ue(job: dict[str, Any]) -> dict[str, Any]:
    """Full-cost per-order Unit Economics across Chinese/global channels (returns, KOL pure comm, overweight shipping, related-party markup)."""
    scenarios_out = []
    warnings: list[str] = []

    scenarios = items(job["scenarios"], "scenarios")
    labels([sc["name"] for sc in scenarios], "scenario names")
    for sc in scenarios:
        price = number(sc["realized_price"], "realized_price", positive=True)
        retention = retained(sc.get("return_rate", 0.10), "return_rate")
        bom = sc.get("bom_breakdown")
        if "bom_breakdown" in sc:
            if not isinstance(bom, dict) or not bom:
                raise ValueError("INVALID_BOM: expected non-empty cost mapping")
            odm_cogs = math.fsum(number(v, "bom cost", minimum=0) for v in bom.values())
        else:
            odm_cogs = number(sc["odm_naked_cogs"], "odm_naked_cogs", minimum=0)

        rel_markup = number(sc.get("related_party_markup", 0.0), "related_party_markup", minimum=0)
        royalty = price * rate(sc.get("royalty_pct", 0.0), "royalty_pct")
        related_total = rel_markup + royalty

        cma_tax = number(sc.get("cma_and_tax_diff", 0.0), "cma_and_tax_diff", minimum=0)
        weight_kg = number(sc.get("parcel_weight_kg", 0.85), "parcel_weight_kg", positive=True)
        if "fulfillment_shipping" in sc:
            ship_base = number(sc["fulfillment_shipping"], "fulfillment_shipping", minimum=0)
        else:
            ship_base = 5.2 + max(0.0, math.ceil(weight_kg - 1.0)) * 3.2
        # Effective per-retained-order reverse shipping / return spoilage uplift
        effective_ship = round(ship_base / retention, 2) if flag(sc, "inflate_ship_by_returns") else ship_base

        fulfill_gp = price - odm_cogs - related_total - cma_tax - effective_ship
        fulfill_gm_pct = (fulfill_gp / price * 100.0)

        plat_fee = price * rate(sc.get("platform_fee_pct", 0.02), "platform_fee_pct")
        kol_comm = price * rate(sc.get("kol_commission_pct", 0.0), "kol_commission_pct")
        paid_ad = number(sc["paid_traffic_cost"], "paid_traffic_cost", minimum=0) if "paid_traffic_cost" in sc else price * rate(sc.get("paid_traffic_pct", 0.0), "paid_traffic_pct")
        agency_fee = number(sc.get("agency_fixed_alloc", 0.0), "agency_fixed_alloc", minimum=0) + price * rate(sc.get("agency_revshare_pct", 0.0), "agency_revshare_pct")

        channel_deduct = plat_fee + kol_comm + paid_ad + agency_fee
        net_cm = fulfill_gp - channel_deduct
        net_cm_pct = (net_cm / price * 100.0)
        total_cost_pct = ((price - net_cm) / price * 100.0)

        if flag(sc, "is_baseline_proposal") and net_cm < 0:
            warnings.append(
                f"PROPOSAL_UE_NEGATIVE [{sc['name']}]: 每成交一单净亏 {net_cm:.2f} ({net_cm_pct:.1f}%)，边际贡献为负，扩大销量将增加经营亏损"
            )
        if (related_total + agency_fee) / price > 0.12:
            warnings.append(
                f"RELATED_PARTY_DRAIN [{sc['name']}]: 关联供货加价/授权费/代运营抽成合计占 {(related_total + agency_fee)/price*100:.1f}% 实收净价"
            )

        scenarios_out.append({
            "name": sc["name"],
            "realized_price": round(price, 2),
            "return_rate_pct": round((1 - retention) * 100.0, 1),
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
            "channel_tax_pct": round(channel_deduct / price * 100.0, 1),
            "net_cm": round(net_cm, 2),
            "net_cm_pct": round(net_cm_pct, 1),
            "total_cost_ratio_pct": round(total_cost_pct, 1),
        })

    return {"currency": job.get("currency", "RMB"), "scenarios": scenarios_out, "warnings": warnings}


@checked_job
def job_rolling_pnl_tranche(job: dict[str, Any]) -> dict[str, Any]:
    """36-month multi-stage simulated P&L, Break-Even Point (BEP), and Tranche capital sufficiency audit."""
    tax_rate = rate(job.get("tax_rate", 0.20), "tax_rate")
    retention = retained(job.get("front_gmv_return_rate", 0.10), "front_gmv_return_rate")
    aov = number(job.get("net_aov", 150.0), "net_aov", positive=True)
    tranche_1 = number(job.get("tranche_1_capital", 0.0), "tranche_1_capital", minimum=0)
    # The legacy model expresses revenue in ten-thousands, AOV in individual units.
    unit = job.get("unit", "万元 RMB")
    if unit not in ("万元 RMB", "万元", "万元人民币", "人民币万元") and "revenue_unit_multiplier" not in job:
        raise ValueError("PNL_UNIT: specify revenue_unit_multiplier for non-default revenue units")
    multiplier = number(job.get("revenue_unit_multiplier", 10000), "revenue_unit_multiplier", positive=True)
    periods_out = []
    cum_ebit = 0.0
    min_cum_cash = 0.0

    periods = items(job["periods"], "periods")
    labels([p["id"] for p in periods], "period ids")
    if not any(flag(p, "include_in_cash_curve", True) for p in periods):
        raise ValueError("EMPTY_CASH_CURVE: include at least one period")
    for p in periods:
        net_rev = number(p["net_revenue"], "net_revenue", positive=True)
        front_gmv = net_rev / retention
        cogs_rate = rate(p["cogs_pct"], "cogs_pct")
        cogs = net_rev * cogs_rate
        gp = net_rev - cogs
        mkt_rate = rate(p["channel_mkt_pct"], "channel_mkt_pct")
        mkt = net_rev * mkt_rate
        # Compute the margin from the quoted decimal rates before multiplying.
        # Subtracting two rounded amounts can make a zero margin look positive.
        decimal_margin = Decimal(1) - Decimal(str(cogs_rate)) - Decimal(str(mkt_rate))
        cm_margin = float(decimal_margin)
        net_cm = net_rev * cm_margin
        opex = number(p["fixed_opex"], "fixed_opex", minimum=0)
        ebit = net_cm - opex
        net_inc = ebit * (1.0 - tax_rate) if ebit > 0 else ebit
        hc = count(p.get("headcount", 0), "headcount", 0)
        months = count(p.get("months", 12), "months")

        if flag(p, "include_in_cash_curve", True):
            cum_ebit = number(cum_ebit + ebit, "cumulative EBIT")
            min_cum_cash = min(min_cum_cash, cum_ebit)

        bep_rev = (opex / cm_margin) if cm_margin > 0 else None
        bep_monthly_rev = (bep_rev / months) if bep_rev is not None else None

        orders = None
        if decimal_margin > 0:
            orders = math.ceil(Decimal(str(opex)) * Decimal(str(multiplier))
                               / (decimal_margin * months * Decimal(str(aov))))

        periods_out.append({
            "id": p["id"],
            "label": p["label"],
            "months": months,
            "headcount": hc,
            "front_gmv_est": round(front_gmv, 1),
            "net_revenue": round(net_rev, 1),
            "cogs": round(-cogs, 1),
            "cogs_pct": round(cogs_rate * 100.0, 1),
            "gross_profit": round(gp, 1),
            "gross_margin_pct": round(gp / net_rev * 100.0, 1),
            "channel_marketing": round(-mkt, 1),
            "channel_mkt_pct": round(mkt_rate * 100.0, 1),
            "net_cm": round(net_cm, 1),
            "net_cm_pct": round(cm_margin * 100.0, 1),
            "fixed_opex": round(-opex, 1),
            "opex_pct": round(opex / net_rev * 100.0, 1),
            "ebit": round(ebit, 1),
            "ebit_margin_pct": round(ebit / net_rev * 100.0, 1),
            "net_income": round(net_inc, 1),
            "net_margin_pct": round(net_inc / net_rev * 100.0, 1),
            "bep_net_revenue": round(bep_rev, 1) if bep_rev is not None else None,
            "bep_monthly_revenue": round(bep_monthly_rev, 1) if bep_monthly_rev is not None else None,
            "bep_monthly_orders": orders,
            "rev_per_capita": round(net_rev / hc, 1) if hc > 0 else None,
        })

    warnings: list[str] = []
    peak_burn = abs(min_cum_cash)
    if tranche_1 > 0 and peak_burn > tranche_1 * 0.85:
        warnings.append(f"TRANCHE_1_TIGHT: 累计经营最大现金消耗 {peak_burn:.1f} 逼近或超过首期实缴 {tranche_1:.1f} 的 85% 警戒线")

    return {
        "unit": unit,
        "revenue_unit_multiplier": multiplier,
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
    check_finite(payload)
    results: dict[str, Any] = {}
    all_warnings: list[str] = []

    jobs = items(payload.get("jobs"), "jobs")
    labels([job["id"] for job in jobs], "job ids")
    for job in jobs:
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
    out_path.write_text(json.dumps(out_obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Quant engine finished {len(results)} job(s) -> {out_path} ({len(all_warnings)} warning(s))")
    for w in all_warnings:
        print(f"  WARN: {w}")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, AttributeError, TypeError) as exc:
        sys.exit(f"QUANT_ERROR: {exc}")
