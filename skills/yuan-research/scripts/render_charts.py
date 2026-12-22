#!/usr/bin/env python3
"""
render_charts.py — Consulting & Financial Publication-Grade Pure-Vector SVG Chart Engine.
Zero external dependencies (Python 3 standard library only).

Enforces FT Visual Vocabulary / Economist / McKinsey 4-Layer Chart Grammar:
  1. Action Title (bold causal/quantified conclusion)
  2. Subtitle (metric scope, currency/unit, period, sample size)
  3. De-cluttered vector canvas with direct data labels (no redundant box legends)
  4. Source & confidence methodology footnote

Supports all 12 chart types:
  - combo_bar_line    (bars + secondary growth line + automatic CAGR arch badge)
  - waterfall         (opening/closing pillars + +/- variance bridge + dashed connectors)
  - marimekko         (2D variable-width market/profit-pool structure chart)
  - tornado           (sorted bidirectional sensitivity bars around Base Case)
  - football_field    (valuation range bars + midpoint diamond + target/spot line)
  - quadrant_biplot   (2x2 strategic matrix / Correspondence Analysis perceptual biplot)
  - sankey            (multi-stage proportional flow diagram with cubic Bezier ribbons)
  - slopegraph        (two-period rank/share shift chart)
  - small_multiples   (grid of mini trend panels highlighting each focal series vs ghosted peers)
  - heatmap_matrix    (2D sensitivity / scorecard table with auto-contrast & Base Case frame)
  - odi_opportunity   (JTBD Importance vs Satisfaction dumbbell gap chart + ODI score pill)
  - kpi_strip         (executive metric cards with YoY badge & vector sparkline)
"""
from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

from review_scores import require_review_format, valid_score, SCORE_ERROR
from numeric import check_finite, count, items, labels, number

SKILL_ROOT = Path(__file__).resolve().parent.parent
THEMES = json.loads((SKILL_ROOT / "assets" / "themes" / "themes.json").read_text(encoding="utf-8"))


def esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def text_units(s: str) -> float:
    """Approximate visual width in em units (CJK = 1.0, ASCII = 0.56)."""
    total = 0.0
    for ch in str(s):
        total += 1.0 if ord(ch) > 127 else 0.56
    return total


def wrap_lines(s: str, max_units: float) -> list[str]:
    s = str(s).strip()
    if not s or text_units(s) <= max_units:
        return [s]
    lines: list[str] = []
    buf = ""
    u = 0.0
    # Tokenize keeping English words together and CJK characters splittable
    tokens: list[str] = []
    word = ""
    for ch in s:
        if ord(ch) > 127 or ch in " ，。；：、/|（）()":
            if word:
                tokens.append(word)
                word = ""
            tokens.append(ch)
        else:
            word += ch
    if word:
        tokens.append(word)

    for tk in tokens:
        tu = text_units(tk)
        if buf and u + tu > max_units:
            lines.append(buf.strip())
            buf = tk.lstrip()
            u = text_units(buf)
        else:
            buf += tk
            u += tu
    if buf.strip():
        lines.append(buf.strip())
    return lines[:3]


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def mix_hex(c1: str, c2: str, t: float) -> str:
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def rel_luminance(h: str) -> float:
    r, g, b = [v / 255.0 for v in hex_to_rgb(h)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def chart_shell(spec: dict[str, Any], theme: dict[str, Any], inner_svg: str, width: int = 760, canvas_h: int = 320) -> str:
    compact = bool(spec.get("compact", False))
    t_fs = 14.2 if compact else 16.0
    line_step = 19 if compact else 22
    title_lines = wrap_lines(spec.get("action_title", ""), max_units=(width - 40) / (t_fs + 0.5))
    subtitle = spec.get("subtitle", "")
    source = spec.get("source", "")
    confidence = spec.get("confidence", "")
    foot = (f"数据来源：{source}" if source else "") + (f" · 置信度：{confidence}" if confidence else "")

    top_rule_y = 2
    title_start_y = 22 if compact else 26
    title_h = len(title_lines) * line_step
    sub_y = title_start_y + title_h + 1
    canvas_top = sub_y + (15 if subtitle else 4)
    has_foot = bool(foot.strip())
    foot_y = canvas_top + canvas_h + (18 if has_foot else 4)
    total_h = foot_y + (10 if has_foot else 6)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {total_h}" width="100%" role="img" aria-label="{esc(spec.get("action_title", "chart"))}">',
        f'<style>'
        f'.ct-font {{ font-family: {theme["font_sans"]}; }}'
        f'.ct-mono {{ font-family: {theme["font_mono"]}; }}'
        f'</style>',
        f'<rect x="0" y="0" width="{width}" height="{total_h}" fill="{theme["surface"]}" rx="4"/>',
        f'<line x1="16" y1="{top_rule_y}" x2="{width - 16}" y2="{top_rule_y}" stroke="{theme["rule_heavy"]}" stroke-width="2"/>',
        f'<rect x="16" y="{top_rule_y}" width="48" height="3.5" fill="{theme["primary"]}"/>',
    ]
    for idx, line in enumerate(title_lines):
        parts.append(
            f'<text x="16" y="{title_start_y + idx * line_step}" class="ct-font" font-size="{t_fs}" font-weight="700" fill="{theme["ink"]}">{esc(line)}</text>'
        )
    if subtitle:
        parts.append(
            f'<text x="16" y="{sub_y}" class="ct-font" font-size="{10.5 if compact else 11.5}" fill="{theme["ink_muted"]}">{esc(subtitle)}</text>'
        )
    parts.append(f'<g transform="translate(16, {canvas_top})">{inner_svg}</g>')
    if has_foot:
        parts.append(f'<line x1="16" y1="{foot_y - 13}" x2="{width - 16}" y2="{foot_y - 13}" stroke="{theme["grid_line"]}" stroke-width="1"/>')
        parts.append(
            f'<text x="16" y="{foot_y}" class="ct-font" font-size="9.5" fill="{theme["ink_muted"]}">{esc(foot)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def fmt_num(v: float, decimals: int = 1, suffix: str = "") -> str:
    if abs(v - round(v)) < 1e-6 and decimals == 0:
        return f"{int(round(v)):,}{suffix}"
    s = f"{v:,.{decimals}f}".rstrip("0").rstrip(".") if decimals > 0 else f"{int(round(v)):,}"
    return f"{s}{suffix}"


def nice_step(raw_step: float) -> float:
    """Heckbert nice-number step rounding onto {1, 2, 2.5, 5, 10} * 10^k."""
    raw_step = number(raw_step, "axis step", minimum=1e-300, maximum=1e307)
    exp = math.floor(math.log10(raw_step))
    base = 10.0 ** exp
    frac = raw_step / base
    if frac <= 1.0 + 1e-9:
        nice_f = 1.0
    elif frac <= 2.0 + 1e-9:
        nice_f = 2.0
    elif frac <= 2.5 + 1e-9:
        nice_f = 2.5
    elif frac <= 5.0 + 1e-9:
        nice_f = 5.0
    else:
        nice_f = 10.0
    return nice_f * base


def nice_axis_ticks(v_min: float, v_max: float, target_intervals: int = 4) -> tuple[float, float, list[float]]:
    """Compute human-friendly round axis bounds and tick marks covering [v_min, v_max]."""
    v_min, v_max = number(v_min), number(v_max)
    if v_max < v_min:
        raise ValueError("INVALID_AXIS: reversed bounds")
    v_min = min(v_min, 0.0)
    if v_max == v_min:
        v_max = v_min + 1.0
    span = number(v_max - v_min, "axis span", positive=True)
    step = nice_step(span / count(target_intervals, "target_intervals"))
    n_min = math.floor(v_min / step + 1e-9) * step if v_min < 0 else 0.0
    n_max = math.ceil(v_max / step - 1e-9) * step
    # Keep tick count reasonable (4..6 intervals)
    if (n_max - n_min) / step > 6.1:
        step = nice_step((v_max - v_min) / 4.0 * 1.25)
        n_min = math.floor(v_min / step + 1e-9) * step if v_min < 0 else 0.0
        n_max = math.ceil(v_max / step - 1e-9) * step
    tick_count = int(round((n_max - n_min) / step))
    ticks = [n_min + i * step for i in range(tick_count + 1)]
    return n_min, n_max, ticks


def render_combo_bar_line(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    w, h = 720, 316
    cats = items(spec["categories"], "categories")
    bars = [number(x) for x in spec["bar_values"]]
    line_vals = [number(x) if x is not None else None for x in spec.get("line_values", [])]
    if len(bars) != len(cats) or (line_vals and len(line_vals) != len(cats)):
        raise ValueError("CHART_SHAPE: category/value length mismatch")
    highlight_from = int(spec.get("highlight_from_index", len(cats) - 2))
    decimals = int(spec.get("decimals", 1))
    line_suffix = spec.get("line_suffix", "%")

    has_line = any(v is not None for v in line_vals)
    has_cagr = bool(spec.get("cagr_badge"))
    line_lbl_txt = str(spec.get("line_label", ""))
    extra_r = int(text_units(line_lbl_txt) * 10.2 + 22) if line_lbl_txt else 28
    pad_l = 52
    pad_r = max(56, extra_r) if has_line else 24
    pad_t = 54 if (has_line and has_cagr) else (44 if (has_line or has_cagr) else 28)
    pad_b = 36
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b

    # Reserve upper band for growth line + CAGR arch and round axis max to clean Nice-Numbers
    raw_max_b = max(max(bars), 0.0) * (1.62 if has_line else 1.20) or 1.0
    _, max_b, y_ticks = nice_axis_ticks(0.0, raw_max_b, target_intervals=4)
    tick_dec = 1 if (len(y_ticks) >= 2 and abs((y_ticks[1] - y_ticks[0]) - round(y_ticks[1] - y_ticks[0])) > 1e-4) else 0

    elems: list[str] = []
    for gv in y_ticks:
        gy = pad_t + ph - (gv / max_b) * ph
        elems.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l + pw}" y2="{gy:.1f}" stroke="{theme["grid_line"]}" stroke-width="1"/>')
        elems.append(f'<text x="{pad_l - 8}" y="{gy + 3.8:.1f}" text-anchor="end" class="ct-mono" font-size="10" fill="{theme["ink_muted"]}">{fmt_num(gv, tick_dec)}</text>')

    step = pw / len(cats)
    bw = min(44.0, step * 0.52)
    centers: list[float] = []
    bar_tops: list[float] = []

    for idx, (cat, val) in enumerate(zip(cats, bars)):
        cx = pad_l + step * (idx + 0.5)
        centers.append(cx)
        bh = (val / max_b) * ph
        by = pad_t + ph - bh
        bar_tops.append(by)
        fill = theme["primary"] if idx >= highlight_from else theme["secondary"]
        opacity = "0.88" if str(cat).endswith("E") else "1"
        elems.append(f'<rect x="{cx - bw / 2:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{fill}" fill-opacity="{opacity}" rx="2"/>')
        elems.append(f'<text x="{cx:.1f}" y="{by - 6:.1f}" text-anchor="middle" class="ct-mono" font-size="10.5" font-weight="600" fill="{theme["ink"]}">{fmt_num(val, decimals)}</text>')
        elems.append(f'<text x="{cx:.1f}" y="{pad_t + ph + 18:.1f}" text-anchor="middle" class="ct-mono" font-size="10.5" fill="{theme["ink_secondary"]}">{esc(cat)}</text>')

    highest_bar_label_y = min(bar_tops) - 18.0 if bar_tops else (pad_t + ph * 0.4)
    line_top_y = pad_t + 10.0

    valid_line = [(i, v) for i, v in enumerate(line_vals) if v is not None]
    if valid_line:
        l_min = min(v for _, v in valid_line)
        l_max = max(v for _, v in valid_line)
        span = max(l_max - l_min, 1e-6)
        # Keep growth line band strictly above all bar value labels AND strictly below CAGR badge arch
        safe_ceiling = 40.0 if has_cagr else 22.0
        safe_floor = min(pad_t + ph * 0.30, highest_bar_label_y - 12.0)
        if safe_floor < safe_ceiling + 26.0:
            safe_floor = max(safe_ceiling + 26.0, highest_bar_label_y - 8.0)
        band_height = max(22.0, min(ph * 0.22, safe_floor - safe_ceiling))
        band_bottom = safe_ceiling + band_height
        pts = []
        for i, v in valid_line:
            lx = centers[i]
            norm = (v - l_min) / span if l_max > l_min else 0.5
            ly = band_bottom - norm * band_height
            # Per-column local repulsion if a specific tall bar approaches ly
            local_limit = bar_tops[i] - 24.0
            if ly > local_limit:
                ly = local_limit
            pts.append((lx, ly, v))
        line_top_y = min(ly - 16.0 for _, ly, _ in pts)
        poly = " ".join(f"{lx:.1f},{ly:.1f}" for lx, ly, _ in pts)
        elems.append(f'<polyline points="{poly}" fill="none" stroke="{theme["tertiary"]}" stroke-width="2.4"/>')
        for lx, ly, v in pts:
            elems.append(f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="3.6" fill="{theme["surface"]}" stroke="{theme["tertiary"]}" stroke-width="2.2"/>')
            elems.append(f'<text x="{lx:.1f}" y="{ly - 8:.1f}" text-anchor="middle" class="ct-mono" font-size="9.6" font-weight="600" fill="{theme["tertiary"]}">{fmt_num(v, 1, line_suffix)}</text>')
        if line_lbl_txt:
            lx_last, ly_last, _ = pts[-1]
            elems.append(f'<text x="{lx_last + 9:.1f}" y="{ly_last + 3.5:.1f}" class="ct-font" font-size="9.8" font-weight="600" fill="{theme["tertiary"]}">{esc(line_lbl_txt)}</text>')

    cagr_text = spec.get("cagr_badge")
    if cagr_text and len(centers) >= 2:
        x1, x2 = centers[0], centers[-1]
        arch_y = 13
        y_start = min(bar_tops[0] - 22, line_top_y - 2 if has_line else pad_t + 14)
        y_end = min(bar_tops[-1] - 22, line_top_y - 2 if has_line else pad_t - 4)
        y_start = max(arch_y + 6, y_start)
        y_end = max(arch_y + 6, y_end)
        elems.append(f'<path d="M {x1:.1f},{y_start:.1f} L {x1:.1f},{arch_y} L {x2:.1f},{arch_y} L {x2:.1f},{y_end:.1f}" fill="none" stroke="{theme["ink_secondary"]}" stroke-width="1.2" stroke-dasharray="3 3"/>')
        mid_x = (x1 + x2) / 2
        bw_pill = max(116, text_units(cagr_text) * 11 + 22)
        elems.append(f'<rect x="{mid_x - bw_pill / 2:.1f}" y="{arch_y - 11}" width="{bw_pill:.1f}" height="21" rx="10.5" fill="{theme["primary_soft"]}" stroke="{theme["primary"]}" stroke-width="1.2"/>')
        elems.append(f'<text x="{mid_x:.1f}" y="{arch_y + 3.5:.1f}" text-anchor="middle" class="ct-mono" font-size="10.5" font-weight="700" fill="{theme["primary"]}">{esc(cagr_text)}</text>')

    elems.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{pad_l + pw}" y2="{pad_t + ph}" stroke="{theme["rule_heavy"]}" stroke-width="1.2"/>')
    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_waterfall(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    w, h = 720, 290
    steps = items(spec["steps"], "steps")  # [{"label": "...", "value": 100, "kind": "total"|"delta"}]
    decimals = int(spec.get("decimals", 1))
    pad_l, pad_r, pad_t, pad_b = 50, 20, 28, 44
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b

    running = 0.0
    computed = []
    peaks = [0.0]
    for st in steps:
        kind = st.get("kind", "delta")
        v = number(st["value"])
        if kind == "total":
            low, high = 0.0, v
            running = v
        else:
            low, high = running, running + v
            running = high
        peaks.extend([low, high])
        computed.append((st["label"], v, kind, low, high))

    raw_min = min(0.0, min(peaks) * 1.12)
    raw_max = max(peaks) * 1.18 or 1.0
    y_min, y_max, y_ticks = nice_axis_ticks(raw_min, raw_max, target_intervals=4)
    tick_dec = 1 if (len(y_ticks) >= 2 and abs((y_ticks[1] - y_ticks[0]) - round(y_ticks[1] - y_ticks[0])) > 1e-4) else 0

    def y_pos(val: float) -> float:
        return pad_t + ph - ((val - y_min) / (y_max - y_min)) * ph

    elems: list[str] = []
    for gv in y_ticks:
        gy = y_pos(gv)
        elems.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l + pw}" y2="{gy:.1f}" stroke="{theme["grid_line"]}" stroke-width="1"/>')
        elems.append(f'<text x="{pad_l - 8}" y="{gy + 3.8:.1f}" text-anchor="end" class="ct-mono" font-size="10" fill="{theme["ink_muted"]}">{fmt_num(gv, tick_dec)}</text>')

    col_w = pw / len(computed)
    bw = min(48.0, col_w * 0.58)
    prev_end_y = None
    prev_right_x = None

    for idx, (lbl, val, kind, low, high) in enumerate(computed):
        cx = pad_l + col_w * (idx + 0.5)
        y1, y2 = y_pos(max(low, high)), y_pos(min(low, high))
        bh = max(2.5, y2 - y1)
        if kind == "total":
            fill = theme["secondary"] if idx == 0 else theme["primary"]
            txt = fmt_num(val, decimals)
        else:
            fill = theme["positive"] if val >= 0 else theme["negative"]
            sign = "+" if val >= 0 else ""
            txt = f"{sign}{fmt_num(val, decimals)}"
        if prev_end_y is not None and prev_right_x is not None:
            elems.append(f'<line x1="{prev_right_x:.1f}" y1="{prev_end_y:.1f}" x2="{cx - bw / 2:.1f}" y2="{prev_end_y:.1f}" stroke="{theme["ink_muted"]}" stroke-dasharray="3 2" stroke-width="1"/>')
        elems.append(f'<rect x="{cx - bw / 2:.1f}" y="{y1:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{fill}" rx="2"/>')
        lbl_y = y1 - 6 if val >= 0 or kind == "total" else y2 + 13
        elems.append(f'<text x="{cx:.1f}" y="{lbl_y:.1f}" text-anchor="middle" class="ct-mono" font-size="10.5" font-weight="600" fill="{fill if kind != "total" else theme["ink"]}">{esc(txt)}</text>')
        for l_i, line in enumerate(wrap_lines(lbl, max_units=col_w / 10.5)):
            elems.append(f'<text x="{cx:.1f}" y="{pad_t + ph + 16 + l_i * 13:.1f}" text-anchor="middle" class="ct-font" font-size="10" fill="{theme["ink_secondary"]}">{esc(line)}</text>')
        prev_end_y = y_pos(high)
        prev_right_x = cx + bw / 2

    elems.append(f'<line x1="{pad_l}" y1="{y_pos(0.0):.1f}" x2="{pad_l + pw}" y2="{y_pos(0.0):.1f}" stroke="{theme["rule_heavy"]}" stroke-width="1.2"/>')
    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_marimekko(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    w, h = 720, 305
    columns = items(spec["columns"], "columns")  # [{"label": "...", "size": 45, "segments": [{"name": "...", "share": 50}]}]
    pad_l, pad_r, pad_t, pad_b = 42, 16, 26, 44
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    total_size = math.fsum(number(c["size"], "size", positive=True) for c in columns)
    palette = theme["series"]

    seg_names: list[str] = []
    for c in columns:
        for s in c["segments"]:
            if s["name"] not in seg_names:
                seg_names.append(s["name"])
    color_map = {name: palette[i % len(palette)] for i, name in enumerate(seg_names)}

    elems: list[str] = []
    for pct in (0, 25, 50, 75, 100):
        gy = pad_t + ph - (ph * pct / 100.0)
        elems.append(f'<text x="{pad_l - 6}" y="{gy + 3.5:.1f}" text-anchor="end" class="ct-mono" font-size="9.5" fill="{theme["ink_muted"]}">{pct}%</text>')

    cur_x = number(pad_l)
    gap = 3.0
    usable_w = pw - gap * (len(columns) - 1)
    for col in columns:
        cw = (number(col["size"]) / total_size) * usable_w
        cur_y = number(pad_t)
        seg_sum = number(math.fsum(number(s["share"], "share", minimum=0) for s in col["segments"]), "total share", positive=True)
        for seg in col["segments"]:
            sh = (number(seg["share"]) / seg_sum) * ph
            col_hex = color_map[seg["name"]]
            elems.append(f'<rect x="{cur_x:.1f}" y="{cur_y:.1f}" width="{cw:.1f}" height="{sh:.1f}" fill="{col_hex}" stroke="{theme["surface"]}" stroke-width="1.2"/>')
            txt_col = "#FFFFFF" if rel_luminance(col_hex) < 0.48 else theme["ink"]
            if cw >= 58 and sh >= 24:
                elems.append(f'<text x="{cur_x + cw / 2:.1f}" y="{cur_y + sh / 2 - 1:.1f}" text-anchor="middle" class="ct-font" font-size="9.8" font-weight="600" fill="{txt_col}">{esc(seg["name"])}</text>')
                elems.append(f'<text x="{cur_x + cw / 2:.1f}" y="{cur_y + sh / 2 + 11:.1f}" text-anchor="middle" class="ct-mono" font-size="9.5" fill="{txt_col}">{fmt_num(number(seg["share"]), 0, "%")}</text>')
            elif cw >= 36 and sh >= 16:
                elems.append(f'<text x="{cur_x + cw / 2:.1f}" y="{cur_y + sh / 2 + 3.5:.1f}" text-anchor="middle" class="ct-mono" font-size="9" fill="{txt_col}">{fmt_num(number(seg["share"]), 0, "%")}</text>')
            cur_y += sh
        elems.append(f'<text x="{cur_x + cw / 2:.1f}" y="{pad_t - 7}" text-anchor="middle" class="ct-mono" font-size="9.5" font-weight="600" fill="{theme["ink_secondary"]}">{fmt_num(number(col["size"]), 1)}{esc(spec.get("size_unit", ""))}</text>')
        for li, ln in enumerate(wrap_lines(col["label"], max_units=max(4.0, cw / 11.0))):
            elems.append(f'<text x="{cur_x + cw / 2:.1f}" y="{pad_t + ph + 15 + li * 12:.1f}" text-anchor="middle" class="ct-font" font-size="9.8" fill="{theme["ink"]}">{esc(ln)}</text>')
        cur_x += cw + gap

    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_tornado(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    base = number(spec["base_value"])
    unit = spec.get("unit", "")
    drivers = sorted(
        spec["drivers"],
        key=lambda d: abs(number(d["high_outcome"]) - number(d["low_outcome"])),
        reverse=True,
    )
    row_h = 34
    pad_l, pad_r, pad_t, pad_b = 188, 56, 30, 26
    w = 720
    h = pad_t + pad_b + len(drivers) * row_h
    pw = w - pad_l - pad_r

    vals = [base] + [number(d["low_outcome"]) for d in drivers] + [number(d["high_outcome"]) for d in drivers]
    if min(vals) == max(vals):
        raise ValueError("CHART_RANGE: no spread in drivers")
    v_min = min(vals) - (max(vals) - min(vals)) * 0.14
    v_max = max(vals) + (max(vals) - min(vals)) * 0.14

    def x_pos(v: float) -> float:
        return pad_l + ((v - v_min) / (v_max - v_min)) * pw

    bx = x_pos(base)
    elems: list[str] = [
        f'<text x="{bx:.1f}" y="16" text-anchor="middle" class="ct-mono" font-size="10.5" font-weight="700" fill="{theme["ink"]}">Base: {fmt_num(base, 1, unit)}</text>'
    ]
    for idx, d in enumerate(drivers):
        cy = pad_t + idx * row_h + row_h / 2
        lo, hi = number(d["low_outcome"]), number(d["high_outcome"])
        x_lo, x_hi = x_pos(lo), x_pos(hi)
        elems.append(f'<line x1="{pad_l}" y1="{cy:.1f}" x2="{pad_l + pw}" y2="{cy:.1f}" stroke="{theme["grid_line"]}" stroke-width="1"/>')
        elems.append(f'<text x="{pad_l - 10}" y="{cy + 4:.1f}" text-anchor="end" class="ct-font" font-size="10.5" fill="{theme["ink"]}">{esc(d["label"])}</text>')

        left_v, right_v = min(lo, hi), max(lo, hi)
        if left_v < base - 1e-6:
            lx0, lx1 = x_pos(left_v), bx
            elems.append(f'<rect x="{lx0:.1f}" y="{cy - 9:.1f}" width="{max(2.0, lx1 - lx0):.1f}" height="18" fill="{theme["negative"]}" fill-opacity="0.84" rx="2"/>')
            elems.append(f'<text x="{lx0 - 6:.1f}" y="{cy + 3.5:.1f}" text-anchor="end" class="ct-mono" font-size="9.5" font-weight="600" fill="{theme["negative"]}">{fmt_num(left_v, 1, unit)}</text>')
        if right_v > base + 1e-6:
            rx0, rx1 = bx, x_pos(right_v)
            elems.append(f'<rect x="{rx0:.1f}" y="{cy - 9:.1f}" width="{max(2.0, rx1 - rx0):.1f}" height="18" fill="{theme["positive"]}" fill-opacity="0.86" rx="2"/>')
            elems.append(f'<text x="{rx1 + 6:.1f}" y="{cy + 3.5:.1f}" text-anchor="start" class="ct-mono" font-size="9.5" font-weight="600" fill="{theme["positive"]}">{fmt_num(right_v, 1, unit)}</text>')

    elems.append(f'<line x1="{bx:.1f}" y1="{pad_t - 6}" x2="{bx:.1f}" y2="{h - pad_b + 4}" stroke="{theme["rule_heavy"]}" stroke-width="1.5"/>')
    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_football_field(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    methods = items(spec["methods"], "methods")  # [{"label": "DCF (WACC 9%-11%)", "low": 18, "mid": 24, "high": 31}]
    unit = spec.get("unit", "")
    row_h = 38
    pad_l, pad_r, pad_t, pad_b = 195, 52, 28, 28
    w = 720
    h = pad_t + pad_b + len(methods) * row_h
    pw = w - pad_l - pad_r

    all_v = [number(m["low"]) for m in methods] + [number(m["high"]) for m in methods]
    ref_v = spec.get("reference_value")
    if ref_v is not None:
        all_v.append(number(ref_v))
    pad = (max(all_v) - min(all_v) or 1) * 0.15
    v_min, v_max = min(all_v) - pad, max(all_v) + pad

    def x_pos(v: float) -> float:
        return pad_l + ((v - v_min) / (v_max - v_min)) * pw

    elems: list[str] = []
    for idx, m in enumerate(methods):
        cy = pad_t + idx * row_h + row_h / 2
        xl, xh = x_pos(number(m["low"])), x_pos(number(m["high"]))
        xm = x_pos(number(m.get("mid", (number(m["low"]) + number(m["high"])) / 2)))
        col = theme["primary"] if idx == 0 else theme["secondary"]
        elems.append(f'<line x1="{pad_l}" y1="{cy:.1f}" x2="{pad_l + pw}" y2="{cy:.1f}" stroke="{theme["grid_line"]}" stroke-width="1"/>')
        elems.append(f'<text x="{pad_l - 12}" y="{cy + 4:.1f}" text-anchor="end" class="ct-font" font-size="10.5" fill="{theme["ink"]}">{esc(m["label"])}</text>')
        elems.append(f'<rect x="{xl:.1f}" y="{cy - 9:.1f}" width="{max(4.0, xh - xl):.1f}" height="18" fill="{col}" fill-opacity="0.22" stroke="{col}" stroke-width="1.5" rx="3"/>')
        elems.append(f'<polygon points="{xm:.1f},{cy - 6:.1f} {xm + 5:.1f},{cy:.1f} {xm:.1f},{cy + 6:.1f} {xm - 5:.1f},{cy:.1f}" fill="{col}"/>')
        elems.append(f'<text x="{xl - 6:.1f}" y="{cy + 3.5:.1f}" text-anchor="end" class="ct-mono" font-size="9.5" fill="{theme["ink_secondary"]}">{fmt_num(number(m["low"]), 1, unit)}</text>')
        elems.append(f'<text x="{xh + 6:.1f}" y="{cy + 3.5:.1f}" text-anchor="start" class="ct-mono" font-size="9.5" font-weight="600" fill="{theme["ink"]}">{fmt_num(number(m["high"]), 1, unit)}</text>')

    if ref_v is not None:
        rx = x_pos(number(ref_v))
        elems.append(f'<line x1="{rx:.1f}" y1="{pad_t - 8}" x2="{rx:.1f}" y2="{h - pad_b + 6}" stroke="{theme["primary"]}" stroke-width="1.6" stroke-dasharray="4 3"/>')
        elems.append(f'<text x="{rx:.1f}" y="15" text-anchor="middle" class="ct-mono" font-size="10" font-weight="700" fill="{theme["primary"]}">{esc(spec.get("reference_label", "锚点"))}: {fmt_num(number(ref_v), 1, unit)}</text>')

    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_quadrant_biplot(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    w, h = 720, 320
    pad_l, pad_r, pad_t, pad_b = 52, 28, 22, 36
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    pts = items(spec["points"], "points")
    xs = [number(p["x"]) for p in pts]
    ys = [number(p["y"]) for p in pts]
    span_x = max(max(abs(min(xs)), abs(max(xs))) * 1.25, 1.0)
    span_y = max(max(abs(min(ys)), abs(max(ys))) * 1.25, 1.0)
    x_min, x_max = (min(xs) - 0.15 * (max(xs) - min(xs) or 1), max(xs) + 0.18 * (max(xs) - min(xs) or 1)) if not spec.get("centered_origin", True) else (-span_x, span_x)
    y_min, y_max = (min(ys) - 0.15 * (max(ys) - min(ys) or 1), max(ys) + 0.18 * (max(ys) - min(ys) or 1)) if not spec.get("centered_origin", True) else (-span_y, span_y)
    mid_x_val = number(spec.get("split_x", (x_min + x_max) / 2 if not spec.get("centered_origin", True) else 0.0))
    mid_y_val = number(spec.get("split_y", (y_min + y_max) / 2 if not spec.get("centered_origin", True) else 0.0))

    def xp(v: float) -> float:
        return pad_l + ((v - x_min) / (x_max - x_min)) * pw

    def yp(v: float) -> float:
        return pad_t + ph - ((v - y_min) / (y_max - y_min)) * ph

    mx, my = xp(mid_x_val), yp(mid_y_val)
    quads = spec.get("quadrant_labels", ["左上象限", "右上战略攻坚区", "左下收缩区", "右下现金牛区"])
    elems = [
        f'<rect x="{mx:.1f}" y="{pad_t}" width="{pad_l + pw - mx:.1f}" height="{my - pad_t:.1f}" fill="{theme["primary_soft"]}" fill-opacity="0.45"/>',
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" fill="none" stroke="{theme["border"]}" stroke-width="1"/>',
        f'<line x1="{mx:.1f}" y1="{pad_t}" x2="{mx:.1f}" y2="{pad_t + ph}" stroke="{theme["ink_muted"]}" stroke-dasharray="4 3" stroke-width="1.1"/>',
        f'<line x1="{pad_l}" y1="{my:.1f}" x2="{pad_l + pw}" y2="{my:.1f}" stroke="{theme["ink_muted"]}" stroke-dasharray="4 3" stroke-width="1.1"/>',
        f'<text x="{pad_l + 10}" y="{pad_t + 16}" class="ct-font" font-size="10" font-weight="600" fill="{theme["ink_muted"]}">{esc(quads[0])}</text>',
        f'<text x="{pad_l + pw - 10}" y="{pad_t + 16}" text-anchor="end" class="ct-font" font-size="10" font-weight="700" fill="{theme["primary"]}">{esc(quads[1])}</text>',
        f'<text x="{pad_l + 10}" y="{pad_t + ph - 8}" class="ct-font" font-size="10" font-weight="600" fill="{theme["ink_muted"]}">{esc(quads[2])}</text>',
        f'<text x="{pad_l + pw - 10}" y="{pad_t + ph - 8}" text-anchor="end" class="ct-font" font-size="10" font-weight="600" fill="{theme["ink_muted"]}">{esc(quads[3])}</text>',
        f'<text x="{pad_l + pw / 2:.1f}" y="{h - 6}" text-anchor="middle" class="ct-font" font-size="10.5" font-weight="600" fill="{theme["ink_secondary"]}">{esc(spec.get("x_label", "维度 1 →"))}</text>',
        f'<text x="14" y="{pad_t + ph / 2:.1f}" text-anchor="middle" transform="rotate(-90 14 {pad_t + ph / 2:.1f})" class="ct-font" font-size="10.5" font-weight="600" fill="{theme["ink_secondary"]}">{esc(spec.get("y_label", "维度 2 →"))}</text>',
    ]

    placed_boxes: list[tuple[float, float, float, float]] = [
        # Protect quadrant corner labels from scatter point text
        (pad_l + 6, pad_t + 4, pad_l + 6 + text_units(quads[0]) * 10.5, pad_t + 20),
        (pad_l + pw - 6 - text_units(quads[1]) * 10.5, pad_t + 4, pad_l + pw - 6, pad_t + 20),
        (pad_l + 6, pad_t + ph - 20, pad_l + 6 + text_units(quads[2]) * 10.5, pad_t + ph - 4),
        (pad_l + pw - 6 - text_units(quads[3]) * 10.5, pad_t + ph - 20, pad_l + pw - 6, pad_t + ph - 4),
    ]
    for p in pts:
        px, py = xp(number(p["x"])), yp(number(p["y"]))
        kind = p.get("kind", "brand")
        r = number(p.get("size", 7.0 if kind != "attribute" else 6.0))
        pad_m = 4.5
        placed_boxes.append((px - r - pad_m, py - r - pad_m, px + r + pad_m, py + r + pad_m))

    for p in pts:
        px, py = xp(number(p["x"])), yp(number(p["y"]))
        kind = p.get("kind", "brand")
        r = number(p.get("size", 7.0 if kind != "attribute" else 5.0))
        highlight = bool(p.get("highlight", False))
        if kind == "attribute":
            elems.append(f'<polygon points="{px:.1f},{py - 5.0:.1f} {px + 5.0:.1f},{py + 4.0:.1f} {px - 5.0:.1f},{py + 4.0:.1f}" fill="{theme["tertiary"]}"/>')
            t_col, fw = theme["tertiary"], "500"
        else:
            col = theme["primary"] if highlight else theme["secondary"]
            elems.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r:.1f}" fill="{col}" fill-opacity="{0.88 if highlight else 0.68}" stroke="{theme["surface"]}" stroke-width="1.5"/>')
            t_col, fw = (theme["primary"] if highlight else theme["ink"]), ("700" if highlight else "600")

        lbl_w = text_units(p["label"]) * 10.4 + 6
        lbl_h = 13.5
        candidates = [
            (0.0, -r - 7.0, "middle"),
            (0.0, r + 14.5, "middle"),
            (r + 8.0, 3.5, "start"),
            (-r - 8.0, 3.5, "end"),
            (r + 7.0, -r - 5.0, "start"),
            (-r - 7.0, -r - 5.0, "end"),
            (r + 7.0, r + 13.0, "start"),
            (-r - 7.0, r + 13.0, "end"),
            # Outer repulsion ring for dense clusters
            (0.0, -r - 20.0, "middle"),
            (0.0, r + 27.0, "middle"),
            (r + 18.0, -4.0, "start"),
            (-r - 18.0, -4.0, "end"),
            (r + 18.0, 10.0, "start"),
            (-r - 18.0, 10.0, "end"),
        ]
        best_cand = candidates[0]
        best_penalty = math.inf
        for idx_c, (dx, dy, anc) in enumerate(candidates):
            tx = px + dx
            ty = py + dy
            bx0 = tx - lbl_w / 2 if anc == "middle" else (tx if anc == "start" else tx - lbl_w)
            bx1 = bx0 + lbl_w
            by0, by1 = ty - lbl_h + 2, ty + 2
            out_penalty = 0.0
            if bx0 < pad_l + 4:
                out_penalty += (pad_l + 4 - bx0) * 50.0
            if bx1 > pad_l + pw - 4:
                out_penalty += (bx1 - (pad_l + pw - 4)) * 50.0
            if by0 < pad_t + 4:
                out_penalty += (pad_t + 4 - by0) * 50.0
            if by1 > pad_t + ph - 4:
                out_penalty += (by1 - (pad_t + ph - 4)) * 50.0

            ov_area = 0.0
            for ox0, oy0, ox1, oy1 in placed_boxes:
                iw = min(bx1, ox1) - max(bx0, ox0)
                ih = min(by1, oy1) - max(by0, oy0)
                if iw > 0 and ih > 0:
                    ov_area += iw * ih
            penalty = out_penalty + ov_area * 10.0 + idx_c * 0.35
            if penalty < best_penalty:
                best_penalty = penalty
                best_cand = (dx, dy, anc)
            if out_penalty == 0.0 and ov_area == 0.0:
                break

        dx, dy, anchor = best_cand
        tx, ty = px + dx, py + dy
        if math.hypot(dx, dy) > r + 16.0:
            elems.append(f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{tx:.1f}" y2="{ty - 3.5:.1f}" stroke="{theme["border"]}" stroke-width="0.9"/>')
        bx0 = tx - lbl_w / 2 if anchor == "middle" else (tx if anchor == "start" else tx - lbl_w)
        placed_boxes.append((bx0 - 1.5, ty - lbl_h + 1, bx0 + lbl_w + 1.5, ty + 3))
        elems.append(f'<text x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}" class="ct-font" font-size="10" font-weight="{fw}" fill="{t_col}">{esc(p["label"])}</text>')

    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_sankey(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    w, h = 720, 290
    stages: list[list[dict[str, Any]]] = items(spec["stages"], "stages")
    links: list[dict[str, Any]] = items(spec["links"], "links")
    pad_l, pad_r, pad_t, pad_b = 16, 16, 20, 16
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    node_w = 16.0
    stage_x = [pad_l + i * (pw - node_w) / max(1, len(stages) - 1) for i in range(len(stages))]

    node_box: dict[str, dict[str, float]] = {}
    palette = theme["series"]
    for s_idx, col in enumerate(stages):
        tot = math.fsum(number(n["value"], "node", positive=True) for n in items(col, "stage"))
        gap = 14.0
        usable_h = ph - gap * max(0, len(col) - 1)
        cy = number(pad_t)
        for n_idx, n in enumerate(col):
            nh = max(12.0, (number(n["value"]) / tot) * usable_h)
            col_hex = n.get("color") or palette[(s_idx * 2 + n_idx) % len(palette)]
            node_box[n["id"]] = {"x": stage_x[s_idx], "y": cy, "h": nh, "val": number(n["value"]), "out_off": 0.0, "in_off": 0.0, "color": col_hex, "label": n["label"], "stage": s_idx}
            cy += nh + gap

    elems: list[str] = []
    for lk in links:
        src, dst = node_box[lk["source"]], node_box[lk["target"]]
        v = number(lk["value"], "link", minimum=0)
        sh = (v / src["val"]) * src["h"]
        dh = (v / dst["val"]) * dst["h"]
        y0 = src["y"] + src["out_off"]
        y1 = dst["y"] + dst["in_off"]
        src["out_off"] += sh
        dst["in_off"] += dh
        x0, x1 = src["x"] + node_w, dst["x"]
        mx = (x0 + x1) / 2
        ribbon_col = lk.get("color") or src["color"]
        path = (
            f"M {x0:.1f},{y0:.1f} C {mx:.1f},{y0:.1f} {mx:.1f},{y1:.1f} {x1:.1f},{y1:.1f} "
            f"L {x1:.1f},{y1 + dh:.1f} C {mx:.1f},{y1 + dh:.1f} {mx:.1f},{y0 + sh:.1f} {x0:.1f},{y0 + sh:.1f} Z"
        )
        elems.append(f'<path d="{path}" fill="{ribbon_col}" fill-opacity="0.24"/>')

    unit = spec.get("unit", "")
    for nb in node_box.values():
        elems.append(f'<rect x="{nb["x"]:.1f}" y="{nb["y"]:.1f}" width="{node_w}" height="{nb["h"]:.1f}" fill="{nb["color"]}" rx="2"/>')
        is_last = nb["stage"] == len(stages) - 1
        tx = nb["x"] - 6 if is_last else nb["x"] + node_w + 6
        anchor = "end" if is_last else "start"
        elems.append(f'<text x="{tx:.1f}" y="{nb["y"] + nb["h"] / 2 + 3.5:.1f}" text-anchor="{anchor}" class="ct-font" font-size="10" font-weight="600" fill="{theme["ink"]}">{esc(nb["label"])} ({fmt_num(nb["val"], 1, unit)})</text>')

    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_slopegraph(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    w, h = 720, 280
    x1, x2 = 190.0, 530.0
    pad_t, pad_b = 34.0, 20.0
    ph = h - pad_t - pad_b
    series = items(spec["series"], "series")
    unit = spec.get("unit", "%")
    all_v = [number(s["start"]) for s in series] + [number(s["end"]) for s in series]
    v_min, v_max = min(all_v) * 0.85, max(all_v) * 1.1

    def yp(v: float) -> float:
        return pad_t + ph - ((v - v_min) / (v_max - v_min or 1.0)) * ph

    elems = [
        f'<line x1="{x1}" y1="{pad_t - 6}" x2="{x1}" y2="{h - pad_b}" stroke="{theme["border"]}" stroke-width="1.2"/>',
        f'<line x1="{x2}" y1="{pad_t - 6}" x2="{x2}" y2="{h - pad_b}" stroke="{theme["border"]}" stroke-width="1.2"/>',
        f'<text x="{x1}" y="18" text-anchor="middle" class="ct-mono" font-size="11" font-weight="700" fill="{theme["ink"]}">{esc(spec["left_period"])}</text>',
        f'<text x="{x2}" y="18" text-anchor="middle" class="ct-mono" font-size="11" font-weight="700" fill="{theme["ink"]}">{esc(spec["right_period"])}</text>',
    ]
    for s in series:
        y1, y2 = yp(number(s["start"])), yp(number(s["end"]))
        hi = bool(s.get("highlight", False))
        col = theme["primary"] if hi else theme["ink_muted"]
        sw = "2.6" if hi else "1.4"
        elems.append(f'<line x1="{x1}" y1="{y1:.1f}" x2="{x2}" y2="{y2:.1f}" stroke="{col}" stroke-width="{sw}"/>')
        elems.append(f'<circle cx="{x1}" cy="{y1:.1f}" r="3.5" fill="{col}"/>')
        elems.append(f'<circle cx="{x2}" cy="{y2:.1f}" r="3.5" fill="{col}"/>')
        elems.append(f'<text x="{x1 - 10}" y="{y1 + 3.5:.1f}" text-anchor="end" class="ct-font" font-size="10.2" font-weight="{"700" if hi else "500"}" fill="{col if hi else theme["ink_secondary"]}">{esc(s["name"])} · {fmt_num(number(s["start"]), 1, unit)}</text>')
        elems.append(f'<text x="{x2 + 10}" y="{y2 + 3.5:.1f}" text-anchor="start" class="ct-font" font-size="10.2" font-weight="{"700" if hi else "500"}" fill="{col if hi else theme["ink_secondary"]}">{fmt_num(number(s["end"]), 1, unit)} · {esc(s["name"])}</text>')

    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_small_multiples(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    cats = items(spec["categories"], "categories")
    panels = items(spec["panels"], "panels")  # [{"name": "...", "values": [...]}]
    if any(len(p["values"]) != len(cats) for p in panels):
        raise ValueError("CHART_SHAPE: panel length mismatch")
    cols = min(3, len(panels))
    rows = math.ceil(len(panels) / cols)
    cell_w = 700 / cols
    cell_h = 128
    h = rows * cell_h + 10
    all_v = [number(v) for p in panels for v in p["values"]]
    v_min, v_max = min(0.0, min(all_v)), max(0.0, max(all_v)) * 1.15 or 1.0
    unit = spec.get("unit", "")

    elems: list[str] = []
    for idx, focal in enumerate(panels):
        r, c = divmod(idx, cols)
        ox = c * (cell_w + 10)
        oy = r * cell_h + 6
        pw, ph = cell_w - 28, cell_h - 46

        def pt(i: int, val: float) -> tuple[float, float]:
            px = ox + 10 + (i / max(1, len(cats) - 1)) * pw
            py = oy + 24 + ph - ((val - v_min) / (v_max - v_min)) * ph
            return px, py

        elems.append(f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{cell_w - 6:.1f}" height="{cell_h - 10:.1f}" fill="{theme["surface_alt"]}" fill-opacity="0.45" rx="4"/>')
        elems.append(f'<text x="{ox + 10:.1f}" y="{oy + 16:.1f}" class="ct-font" font-size="10.5" font-weight="700" fill="{theme["ink"]}">{esc(focal["name"])}</text>')
        for peer in panels:
            if peer["name"] == focal["name"]:
                continue
            pts_str = " ".join(f"{pt(i, number(v))[0]:.1f},{pt(i, number(v))[1]:.1f}" for i, v in enumerate(peer["values"]))
            elems.append(f'<polyline points="{pts_str}" fill="none" stroke="{theme["border"]}" stroke-width="1.2"/>')

        f_pts = [pt(i, number(v)) for i, v in enumerate(focal["values"])]
        f_str = " ".join(f"{px:.1f},{py:.1f}" for px, py in f_pts)
        elems.append(f'<polyline points="{f_str}" fill="none" stroke="{theme["primary"]}" stroke-width="2.3"/>')
        elems.append(f'<circle cx="{f_pts[-1][0]:.1f}" cy="{f_pts[-1][1]:.1f}" r="3.2" fill="{theme["primary"]}"/>')
        elems.append(f'<text x="{ox + cell_w - 14:.1f}" y="{oy + 16:.1f}" text-anchor="end" class="ct-mono" font-size="10.5" font-weight="700" fill="{theme["primary"]}">{fmt_num(number(focal["values"][-1]), 1, unit)}</text>')
        elems.append(f'<text x="{ox + 10:.1f}" y="{oy + cell_h - 15:.1f}" class="ct-mono" font-size="8.8" fill="{theme["ink_muted"]}">{esc(cats[0])}</text>')
        elems.append(f'<text x="{ox + 10 + pw:.1f}" y="{oy + cell_h - 15:.1f}" text-anchor="end" class="ct-mono" font-size="8.8" fill="{theme["ink_muted"]}">{esc(cats[-1])}</text>')

    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_heatmap_matrix(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    rows = items(spec["row_labels"], "row_labels")
    cols = items(spec["col_labels"], "col_labels")
    mat = items(spec["matrix"], "matrix")
    unit = spec.get("unit", "")
    decimals = int(spec.get("decimals", 1))
    highlight_rc = tuple(spec.get("highlight_cell", [-1, -1]))

    pad_l, pad_t = 150.0, 34.0
    w = 720
    cw = (w - pad_l - 12) / len(cols)
    rh = 32.0
    h = int(pad_t + len(rows) * rh + 16)

    quality_scores = spec.get("quality_scores", False)
    if quality_scores:
        if any(not valid_score(v) for row in mat for v in row):
            raise ValueError(SCORE_ERROR)
        display = mat
        mat = [[number(v.split()[0]) for v in row] for row in mat]
    flat = [number(v) for r in mat for v in r if v is not None]
    if not flat or len(mat) != len(rows) or any(len(r) != len(cols) for r in mat):
        raise ValueError("CHART_SHAPE: empty or misaligned heatmap")
    vmin, vmax = min(flat), max(flat)
    elems: list[str] = []

    if spec.get("axis_corner_label"):
        elems.append(f'<text x="{pad_l - 10}" y="22" text-anchor="end" class="ct-mono" font-size="9.8" font-weight="600" fill="{theme["ink_muted"]}">{esc(spec["axis_corner_label"])}</text>')
    for j, cl in enumerate(cols):
        cx = pad_l + j * cw + cw / 2
        elems.append(f'<text x="{cx:.1f}" y="22" text-anchor="middle" class="ct-mono" font-size="10" font-weight="700" fill="{theme["ink"]}">{esc(cl)}</text>')

    for i, rl in enumerate(rows):
        ry = pad_t + i * rh
        elems.append(f'<text x="{pad_l - 10}" y="{ry + rh / 2 + 4:.1f}" text-anchor="end" class="ct-mono" font-size="10" font-weight="600" fill="{theme["ink"]}">{esc(rl)}</text>')
        for j, val in enumerate(mat[i]):
            cx = pad_l + j * cw
            if val is None:
                elems.append(f'<rect x="{cx + 1.5:.1f}" y="{ry + 1.5:.1f}" width="{cw - 3:.1f}" height="{rh - 3:.1f}" fill="{theme["surface_alt"]}" rx="3"/>')
                elems.append(f'<text x="{cx + cw / 2:.1f}" y="{ry + rh / 2 + 4:.1f}" text-anchor="middle" class="ct-mono" font-size="10" fill="{theme["ink_muted"]}">N/A</text>')
                continue
            t = (number(val) - vmin) / (vmax - vmin) if vmax > vmin else 0.5
            bg = mix_hex(theme["surface_alt"], theme["secondary"], 0.12 + 0.80 * t)
            fg = "#FFFFFF" if rel_luminance(bg) < 0.48 else theme["ink"]
            is_hi = (i, j) == highlight_rc
            stroke = f'stroke="{theme["primary"]}" stroke-width="2.4"' if is_hi else ""
            elems.append(f'<rect x="{cx + 1.5:.1f}" y="{ry + 1.5:.1f}" width="{cw - 3:.1f}" height="{rh - 3:.1f}" fill="{bg}" {stroke} rx="3"/>')
            elems.append(f'<text x="{cx + cw / 2:.1f}" y="{ry + rh / 2 + 4:.1f}" text-anchor="middle" class="ct-mono" font-size="10.2" font-weight="{"700" if is_hi else "500"}" fill="{fg}">{display[i][j] if quality_scores else fmt_num(number(val), decimals, unit)}</text>')

    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_odi_opportunity(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    outcomes = items(spec["outcomes"], "outcomes")
    row_h = 34
    pad_l, pad_r, pad_t, pad_b = 225, 86, 28, 22
    w = 720
    h = pad_t + pad_b + len(outcomes) * row_h
    pw = w - pad_l - pad_r

    def xp(v: float) -> float:
        return pad_l + (v / 10.0) * pw

    elems = [
        f'<text x="{pad_l + pw + 44}" y="16" text-anchor="middle" class="ct-mono" font-size="9.8" font-weight="700" fill="{theme["ink_secondary"]}">ODI 机会分</text>'
    ]
    for tick in (0, 2, 4, 6, 8, 10):
        tx = xp(tick)
        elems.append(f'<line x1="{tx:.1f}" y1="{pad_t - 4}" x2="{tx:.1f}" y2="{h - pad_b}" stroke="{theme["grid_line"]}" stroke-width="1"/>')
        elems.append(f'<text x="{tx:.1f}" y="16" text-anchor="middle" class="ct-mono" font-size="9.5" fill="{theme["ink_muted"]}">{tick}</text>')

    for idx, item in enumerate(outcomes):
        cy = pad_t + idx * row_h + row_h / 2
        imp, sat = number(item["importance"]), number(item["satisfaction"])
        opp = number(item.get("opportunity_score", imp + max(imp - sat, 0.0)))
        x_sat, x_imp = xp(sat), xp(imp)
        hi = opp > 12.0
        col = theme["primary"] if hi else theme["ink_muted"]
        elems.append(f'<text x="{pad_l - 10}" y="{cy + 4:.1f}" text-anchor="end" class="ct-font" font-size="10.2" font-weight="{"600" if hi else "400"}" fill="{theme["ink"]}">{esc(item["outcome"])}</text>')
        elems.append(f'<line x1="{min(x_sat, x_imp):.1f}" y1="{cy:.1f}" x2="{max(x_sat, x_imp):.1f}" y2="{cy:.1f}" stroke="{col}" stroke-width="3" stroke-opacity="0.45"/>')
        elems.append(f'<circle cx="{x_sat:.1f}" cy="{cy:.1f}" r="5" fill="{theme["surface"]}" stroke="{theme["secondary"]}" stroke-width="2"/>')
        elems.append(f'<circle cx="{x_imp:.1f}" cy="{cy:.1f}" r="5.5" fill="{col}"/>')
        pill_bg = theme["primary_soft"] if hi else theme["surface_alt"]
        elems.append(f'<rect x="{pad_l + pw + 16}" y="{cy - 10:.1f}" width="56" height="20" rx="10" fill="{pill_bg}"/>')
        elems.append(f'<text x="{pad_l + pw + 44}" y="{cy + 3.8:.1f}" text-anchor="middle" class="ct-mono" font-size="10" font-weight="700" fill="{col}">{fmt_num(opp, 1)}</text>')

    elems.append(f'<circle cx="{pad_l + 8}" cy="{h - 6}" r="4.5" fill="{theme["surface"]}" stroke="{theme["secondary"]}" stroke-width="2"/>')
    elems.append(f'<text x="{pad_l + 18}" y="{h - 2.5}" class="ct-font" font-size="9.5" fill="{theme["ink_muted"]}">当前满意度 (Satisfaction)</text>')
    elems.append(f'<circle cx="{pad_l + 165}" cy="{h - 6}" r="5" fill="{theme["primary"]}"/>')
    elems.append(f'<text x="{pad_l + 175}" y="{h - 2.5}" class="ct-font" font-size="9.5" fill="{theme["ink_muted"]}">重要度 (Importance, ODI &gt;12 为黄金机会点)</text>')
    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


def render_kpi_strip(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    kpis = items(spec["kpis"], "kpis")
    w, h = 760, 128
    gap = 12
    cw = (w - gap * (len(kpis) - 1)) / len(kpis)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" role="img">']
    parts.append(f'<style>.ct-font {{ font-family: {theme["font_sans"]}; }} .ct-mono {{ font-family: {theme["font_mono"]}; }}</style>')
    for i, k in enumerate(kpis):
        ox = i * (cw + gap)
        parts.append(f'<rect x="{ox:.1f}" y="2" width="{cw:.1f}" height="{h - 4}" fill="{theme["surface"]}" stroke="{theme["border"]}" stroke-width="1" rx="4"/>')
        parts.append(f'<line x1="{ox:.1f}" y1="2" x2="{ox + cw:.1f}" y2="2" stroke="{theme["primary"] if i == 0 else theme["rule_heavy"]}" stroke-width="2.5"/>')
        parts.append(f'<text x="{ox + 14:.1f}" y="24" class="ct-font" font-size="10.5" font-weight="600" fill="{theme["ink_muted"]}">{esc(k["label"])}</text>')
        parts.append(f'<text x="{ox + 14:.1f}" y="56" class="ct-mono" font-size="23" font-weight="700" fill="{theme["ink"]}">{esc(k["value"])}</text>')
        delta = str(k.get("delta", ""))
        if delta:
            d_col = theme["negative"] if delta.startswith("-") else theme["positive"]
            parts.append(f'<text x="{ox + 14:.1f}" y="76" class="ct-mono" font-size="10" font-weight="600" fill="{d_col}">{esc(delta)}</text>')
        spark = [number(v) for v in k.get("sparkline", [])]
        if len(spark) >= 2:
            smin, smax = min(spark), max(spark)
            sx0, sy0, sw_s, sh_s = ox + 14, 88, cw - 28, 26
            pts = [
                (sx0 + idx / (len(spark) - 1) * sw_s, sy0 + sh_s - ((v - smin) / (smax - smin or 1.0)) * sh_s)
                for idx, v in enumerate(spark)
            ]
            poly = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
            area = f"{sx0:.1f},{sy0 + sh_s:.1f} {poly} {sx0 + sw_s:.1f},{sy0 + sh_s:.1f}"
            scol = theme["primary"] if i == 0 else theme["secondary"]
            parts.append(f'<polygon points="{area}" fill="{scol}" fill-opacity="0.10"/>')
            parts.append(f'<polyline points="{poly}" fill="none" stroke="{scol}" stroke-width="1.8"/>')
    parts.append("</svg>")
    return "".join(parts)


def render_stacked_100_bar(spec: dict[str, Any], theme: dict[str, Any]) -> str:
    """Horizontal stacked cost/UE breakdown bars (supports >100% loss bars with 100% breakeven line)."""
    bars = items(spec["bars"], "bars")  # [{"label": "...", "segments": [{"name": "...", "value": 45, "tone": "cost|fee|profit|loss"}], "end_note": "..."}]
    compact = bool(spec.get("compact", False))
    w = 728
    row_h = 32 if compact else 36
    pad_l = int(spec.get("label_width", 185))
    pad_r = int(spec.get("right_note_width", 135))
    pad_t = 30
    # Pre-scan unique legend items so bottom padding adapts to 1 or 2 rows without right-edge overflow
    tone_colors = {
        "cogs": theme["secondary"],
        "drain": theme["negative"],
        "fee": theme["warning"],
        "traffic": "#7C3AED",
        "profit": theme["positive"],
        "loss": theme["negative"],
        "neutral": "#64748B",
    }
    palette = theme["series"]
    legend_seen: list[tuple[str, str]] = []
    for b in bars:
        for s_i, seg in enumerate(b["segments"]):
            if abs(number(seg["value"])) <= 0.05:
                continue
            col = seg.get("color") or tone_colors.get(seg.get("tone", ""), palette[s_i % len(palette)])
            if (seg["name"], col) not in legend_seen and len(legend_seen) < 8:
                legend_seen.append((seg["name"], col))

    leg_positions: list[tuple[float, int, str, str]] = []
    cur_lx = 12.0
    leg_row = 0
    for name, col in legend_seen:
        item_w = text_units(name) * 9.0 + 22.0
        if cur_lx > 12.0 and cur_lx + item_w > w - 12.0:
            leg_row += 1
            cur_lx = 12.0
        leg_positions.append((cur_lx, leg_row, name, col))
        cur_lx += item_w

    pad_b = 26 + leg_row * 15
    h = pad_t + pad_b + len(bars) * row_h
    pw = w - pad_l - pad_r

    totals = [sum(abs(number(s["value"])) for s in b["segments"]) for b in bars]
    max_x = max(100.0, max(totals) * 1.04)

    def x_len(v: float) -> float:
        return (abs(v) / max_x) * pw

    elems: list[str] = []
    # 100% breakeven vertical reference line when any bar exceeds 100%
    if max_x > 101.0:
        bx100 = pad_l + x_len(100.0)
        elems.append(f'<line x1="{bx100:.1f}" y1="{pad_t - 8}" x2="{bx100:.1f}" y2="{h - pad_b + 4}" stroke="{theme["rule_heavy"]}" stroke-width="1.3" stroke-dasharray="3 2"/>')
        elems.append(f'<text x="{bx100:.1f}" y="14" text-anchor="middle" class="ct-mono" font-size="9.2" font-weight="700" fill="{theme["ink"]}">100% 实收盈亏线</text>')

    for idx, b in enumerate(bars):
        cy = pad_t + idx * row_h + row_h / 2
        elems.append(f'<text x="{pad_l - 8}" y="{cy + 3.8:.1f}" text-anchor="end" class="ct-font" font-size="9.8" font-weight="600" fill="{theme["ink"]}">{esc(b["label"])}</text>')
        cur_x = number(pad_l)
        for s_i, seg in enumerate(b["segments"]):
            sv = abs(number(seg["value"]))
            if sv <= 0.05:
                continue
            sw = max(2.0, x_len(sv))
            col = seg.get("color") or tone_colors.get(seg.get("tone", ""), palette[s_i % len(palette)])
            elems.append(f'<rect x="{cur_x:.1f}" y="{cy - 9.5:.1f}" width="{sw:.1f}" height="19" fill="{col}" stroke="{theme["surface"]}" stroke-width="1" rx="2"/>')
            if sw >= 34:
                fg = "#FFFFFF" if rel_luminance(col) < 0.50 else theme["ink"]
                elems.append(f'<text x="{cur_x + sw / 2:.1f}" y="{cy + 3.5:.1f}" text-anchor="middle" class="ct-mono" font-size="8.8" font-weight="600" fill="{fg}">{fmt_num(sv, 1, "%")}</text>')
            cur_x += sw

        note = str(b.get("end_note", ""))
        if note:
            n_col = theme["negative"] if ("亏" in note or note.startswith("-")) else (theme["positive"] if ("+" in note or "赚" in note) else theme["ink_secondary"])
            elems.append(f'<text x="{cur_x + 6:.1f}" y="{cy + 3.8:.1f}" class="ct-mono" font-size="9.4" font-weight="700" fill="{n_col}">{esc(note)}</text>')

    # Inline compact legend along bottom (auto-wrapped across rows when needed)
    base_leg_y = h - pad_b + 12
    for lx_pos, r_idx, name, col in leg_positions:
        ly_top = base_leg_y + r_idx * 15
        elems.append(f'<rect x="{lx_pos:.1f}" y="{ly_top:.1f}" width="8" height="8" rx="1.5" fill="{col}"/>')
        elems.append(f'<text x="{lx_pos + 11:.1f}" y="{ly_top + 7.5:.1f}" class="ct-font" font-size="8.8" fill="{theme["ink_muted"]}">{esc(name)}</text>')

    return chart_shell(spec, theme, "".join(elems), width=760, canvas_h=h)


RENDERERS = {
    "combo_bar_line": render_combo_bar_line,
    "waterfall": render_waterfall,
    "marimekko": render_marimekko,
    "tornado": render_tornado,
    "diverging_bar": render_tornado,
    "football_field": render_football_field,
    "quadrant_biplot": render_quadrant_biplot,
    "sankey": render_sankey,
    "slopegraph": render_slopegraph,
    "small_multiples": render_small_multiples,
    "heatmap_matrix": render_heatmap_matrix,
    "odi_opportunity": render_odi_opportunity,
    "kpi_strip": render_kpi_strip,
    "stacked_100_bar": render_stacked_100_bar,
}


def render_single(spec: dict[str, Any], theme_name: str = "economist") -> str:
    theme = THEMES.get(theme_name, THEMES["economist"])
    ctype = spec["chart_type"]
    if ctype not in RENDERERS:
        raise ValueError(f"Unsupported chart_type '{ctype}'. Choose from: {', '.join(RENDERERS)}")
    require_review_format(spec)
    check_finite(spec)
    try:
        svg = RENDERERS[ctype](spec, theme)
    except (ArithmeticError, TypeError, AttributeError, KeyError, IndexError):
        raise ValueError(f"CHART_DATA: invalid structure or numeric range for {ctype}") from None
    if re.search(r'(?i)(?:[=" ,>])-?(?:nan|inf(?:inity)?)(?=[" ,<])', svg):
        raise ValueError("NON_FINITE: chart result")
    return svg


def main() -> None:
    parser = argparse.ArgumentParser(description="Render publication-grade consulting SVG charts.")
    parser.add_argument("--spec", required=True, help="JSON file with {'charts': [...]}")
    parser.add_argument("--theme", default="economist", choices=list(THEMES.keys()))
    parser.add_argument("--out-dir", required=True, help="Output directory for .svg files")
    args = parser.parse_args()

    payload = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    charts = items(payload.get("charts"), "charts")
    labels([ch["id"] for ch in charts], "chart ids")
    for ch in charts:
        cid = ch["id"]
        svg = render_single(ch, args.theme)
        (out_dir / f"{cid}.svg").write_text(svg, encoding="utf-8")
    print(f"Rendered {len(charts)} SVG chart(s) with theme '{args.theme}' -> {out_dir}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        sys.exit(f"CHART_ERROR: {exc}")
