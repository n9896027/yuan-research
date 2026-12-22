#!/usr/bin/env python3
"""
assemble_html.py — Assemble a self-contained HTML5 report from `06-report-doc.json`.
Supports three master templates:
  1. `a4-bento-dense`  — Flagship 1-Chapter-Per-Page A4 Decision Board (Cockpit + Left-Image/Right-Steps + Layered Penetration + Red/Green Versus + Per-Page Source Footer)
  2. `a4-editorial`    — Multi-column flowing magazine deep-dive
  3. `16x9-consulting` — Widescreen McKinsey/BCG presentation deck
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import re
from pathlib import Path
from typing import Any

from preflight import scan_file_for_secrets
from review_scores import require_review_format
from url_guard import parse_url

SKILL_ROOT = Path(__file__).resolve().parent.parent
THEMES = json.loads((SKILL_ROOT / "assets" / "themes" / "themes.json").read_text(encoding="utf-8"))
ICONS = json.loads((SKILL_ROOT / "assets" / "icons" / "icons.json").read_text(encoding="utf-8"))

CITE_RE = re.compile(r"\[(\d+)\]")
BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
RED_RE = re.compile(r"!!([^!]+)!!")
GREEN_RE = re.compile(r"\+\+([^+]+)\+\+")
CODE_RE = re.compile(r"`([^`]+)`")
BADGE_BAD_RE = re.compile(r"^(一票否决[^\s]*|假设不成立|财务不可行|高危[^\s]*|极高[^\s]*)")
BADGE_WARN_RE = re.compile(r"^(严重错配|判断失真|名实错位|脱离价格锚|杠杆高估[^\s]*|中高|中)")
PROMPT_LEAK_RE = re.compile(
    r"(?i)\b(zero\s*text|no\s*text|no\s*letters|isometric|linocut|screenprint|prompt|1024x\d*|watercolor\s*wash|kodak\s*portra|imagegen|seedream)\b"
)
UNSAFE_SVG_RE = re.compile(r"(?is)<\s*(?:script|foreignObject|iframe)\b|\bon[a-z]+\s*=|javascript\s*:")
NUM_UNIT_GLUE_RE = re.compile(r"(\d)\s+(万|亿|元|单/月|人|倍|个|套|年)")


def read_safe_svg(svg_path: Path) -> str:
    raw = svg_path.read_text(encoding="utf-8")
    if UNSAFE_SVG_RE.search(raw):
        raise ValueError(f"Blocked unsafe script/event handler inside SVG asset: {svg_path.name}")
    return raw


def sanitize_provenance(note: str) -> str:
    clean = str(note or "").strip()
    if not clean or PROMPT_LEAK_RE.search(clean):
        return ""
    return clean


def esc(val: Any) -> str:
    return html.escape(str(val), quote=True)


def format_rich_text(text: str) -> str:
    s = esc(text)
    s = RED_RE.sub(r'<span class="hl-red">\1</span>', s)
    s = GREEN_RE.sub(r'<span class="hl-green">\1</span>', s)
    s = BOLD_RE.sub(r"<strong>\1</strong>", s)
    s = CODE_RE.sub(r"<code>\1</code>", s)
    s = CITE_RE.sub(r'<sup class="cite"><a href="#ref-\1">[\1]</a></sup>', s)
    return s


def format_table_cell(text: str, is_num: bool) -> str:
    raw = NUM_UNIT_GLUE_RE.sub("\\1\u00a0\\2", str(text).strip())
    is_compact_tag = len(raw) <= 10 and ("%" in raw or "·" in raw)
    is_short_num = is_num and len(raw) <= 13 and "/" not in raw
    wrap_cls = " nowrap-cell" if (is_compact_tag or is_short_num) else ""
    if is_num or is_compact_tag:
        if raw.startswith("-¥") or raw.startswith("-$") or ("(-" in raw and not raw.startswith("+")) or "净亏" in raw or "亏损" in raw:
            return f'<span class="cell-neg{wrap_cls}">{format_rich_text(raw)}</span>'
        if raw.startswith("+¥") or raw.startswith("+$") or "(+" in raw:
            return f'<span class="cell-pos{wrap_cls}">{format_rich_text(raw)}</span>'
        if wrap_cls:
            return f'<span class="nowrap-cell">{format_rich_text(raw)}</span>'
    if BADGE_BAD_RE.match(raw) and len(raw) <= 10:
        return f'<span class="pill-verdict bad">{esc(raw)}</span>'
    if BADGE_WARN_RE.match(raw) and len(raw) <= 10:
        return f'<span class="pill-verdict warn">{esc(raw)}</span>'
    return format_rich_text(raw)


def icon_svg(name: str) -> str:
    inner = ICONS.get(name, ICONS["layers"])
    return f'<svg class="icon-inline" viewBox="0 0 24 24" aria-hidden="true">{inner}</svg>'


def png_or_jpeg_dims(data: bytes) -> tuple[int, int] | None:
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w = int.from_bytes(data[16:20], "big")
        h = int.from_bytes(data[20:24], "big")
        return (w, h) if w > 0 and h > 0 else None
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        idx = 2
        while idx + 9 < len(data):
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                h = int.from_bytes(data[idx + 5 : idx + 7], "big")
                w = int.from_bytes(data[idx + 7 : idx + 9], "big")
                return (w, h) if w > 0 and h > 0 else None
            seg_len = int.from_bytes(data[idx + 2 : idx + 4], "big")
            if seg_len < 2:
                break
            idx += 2 + seg_len
    return None


def resolve_image_attrs(img_path: Path, comp: dict[str, Any] | None, target_ratio: float) -> tuple[str, str]:
    raw = img_path.read_bytes()
    ext = img_path.suffix.lower()
    if ext == ".svg":
        b64 = base64.b64encode(raw).decode("ascii")
        return f"data:image/svg+xml;base64,{b64}", "--image-fit:contain;--image-position:50% 50%"

    mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
    data_uri = f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")
    if not comp:
        return data_uri, "--image-fit:cover;--image-position:50% 50%"

    fit = comp.get("fit", "cover")
    reg = comp.get("protectedRegion", {"x": 0.05, "y": 0.05, "width": 0.9, "height": 0.9})
    dims = png_or_jpeg_dims(raw)
    if fit != "cover" or not dims:
        return data_uri, "--image-fit:contain;--image-position:50% 50%"

    src_ratio = dims[0] / dims[1]
    cx = float(reg["x"]) + float(reg["width"]) / 2.0
    cy = float(reg["y"]) + float(reg["height"]) / 2.0
    if src_ratio > target_ratio:
        vis = target_ratio / src_ratio
        start = min(max(cx - vis / 2.0, 0.0), 1.0 - vis)
        safe = float(reg["width"]) <= vis and float(reg["x"]) >= start - 1e-3 and float(reg["x"]) + float(reg["width"]) <= start + vis + 1e-3
        pos = f"{(start / (1.0 - vis) * 100.0 if vis < 1 else 50.0):.2f}% 50%"
    else:
        vis = src_ratio / target_ratio
        start = min(max(cy - vis / 2.0, 0.0), 1.0 - vis)
        safe = float(reg["height"]) <= vis and float(reg["y"]) >= start - 1e-3 and float(reg["y"]) + float(reg["height"]) <= start + vis + 1e-3
        pos = f"50% {(start / (1.0 - vis) * 100.0 if vis < 1 else 50.0):.2f}%"
    if safe:
        return data_uri, f"--image-fit:cover;--image-position:{pos}"
    return data_uri, "--image-fit:contain;--image-position:50% 50%"


def default_geometric_cover_svg(theme: dict[str, Any], title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 460" width="100%" height="100%">'
        f'<rect width="900" height="460" fill="{theme["surface_alt"]}"/>'
        f'<g stroke="{theme["border"]}" stroke-width="1">'
        + "".join(f'<line x1="{x}" y1="0" x2="{x}" y2="460"/>' for x in range(0, 901, 75))
        + "".join(f'<line x1="0" y1="{y}" x2="900" y2="{y}"/>' for y in range(0, 461, 65))
        + f"</g>"
        f'<rect x="75" y="65" width="300" height="260" fill="{theme["primary"]}" fill-opacity="0.90"/>'
        f'<rect x="375" y="130" width="225" height="195" fill="{theme["secondary"]}" fill-opacity="0.88"/>'
        f'<circle cx="710" cy="195" r="115" fill="none" stroke="{theme["rule_heavy"]}" stroke-width="3"/>'
        f'<circle cx="710" cy="195" r="58" fill="{theme["tertiary"]}" fill-opacity="0.85"/>'
        f'<line x1="75" y1="390" x2="825" y2="390" stroke="{theme["rule_heavy"]}" stroke-width="2.5"/>'
        f"</svg>"
    )


def build_css_vars(theme: dict[str, Any]) -> str:
    return (
        ":root {"
        f"--hero-bg:{theme.get('hero_bg', theme['ink'])};"
        f"--paper:{theme['paper']};"
        f"--surface:{theme['surface']};"
        f"--surface-alt:{theme['surface_alt']};"
        f"--ink:{theme['ink']};"
        f"--ink-secondary:{theme['ink_secondary']};"
        f"--ink-muted:{theme['ink_muted']};"
        f"--primary:{theme['primary']};"
        f"--primary-soft:{theme['primary_soft']};"
        f"--secondary:{theme['secondary']};"
        f"--tertiary:{theme['tertiary']};"
        f"--positive:{theme['positive']};"
        f"--negative:{theme['negative']};"
        f"--negative-soft:{theme.get('negative_soft', '#FFF0F0')};"
        f"--warning:{theme['warning']};"
        f"--border:{theme['border']};"
        f"--rule-heavy:{theme['rule_heavy']};"
        f"--grid-line:{theme['grid_line']};"
        f"--font-display:{theme['font_display']};"
        f"--font-sans:{theme['font_sans']};"
        f"--font-mono:{theme['font_mono']};"
        "}"
    )


def render_block(blk: dict[str, Any], base_dir: Path, theme: dict[str, Any]) -> str:
    btype = blk["type"]

    if btype == "prose":
        cls = "prose-block two-col" if blk.get("columns") == 2 else "prose-block"
        paras = []
        if blk.get("subheading"):
            paras.append(f'<h3>{format_rich_text(blk["subheading"])}</h3>')
        for p in blk.get("paragraphs", []):
            paras.append(f"<p>{format_rich_text(p)}</p>")
        return f'<div class="{cls}">{"".join(paras)}</div>'

    if btype == "chart":
        svg_path = (base_dir / blk["svg_path"]).resolve()
        svg_raw = read_safe_svg(svg_path)
        return f'<figure class="chart-block">{svg_raw}</figure>'

    if btype == "illustration":
        img_path = (base_dir / blk["image_path"]).resolve()
        dims = png_or_jpeg_dims(img_path.read_bytes()) if img_path.suffix.lower() != ".svg" else None
        src_ratio = (dims[0] / dims[1]) if dims else (180.0 / 68.0)
        use_native_aspect = dims is not None and src_ratio < 2.25 and not blk.get("full_width", False)
        target_r = src_ratio if use_native_aspect else (180.0 / 68.0)
        comp_eff = dict(blk.get("composition") or {}, fit="cover") if use_native_aspect else blk.get("composition")
        uri, style_vars = resolve_image_attrs(img_path, comp_eff, target_ratio=target_r)
        cap = esc(blk.get("caption", ""))
        prov = esc(sanitize_provenance(blk.get("provenance_note", "")))
        prov_span = f"<span>{prov}</span>" if prov else ""
        frame_cls = "illustration-frame compact-aspect" if use_native_aspect else "illustration-frame"
        aspect_var = f";--img-aspect:{dims[0]}/{dims[1]}" if (use_native_aspect and dims) else ""
        return (
            f'<figure class="illustration-block{" compact-illustration" if use_native_aspect else ""}">'
            f'<div class="{frame_cls}" style="{style_vars}{aspect_var}"><img src="{uri}" alt="{cap}"></div>'
            f'<figcaption class="illustration-caption"><span>{cap}</span>{prov_span}</figcaption>'
            f"</figure>"
        )

    if btype == "figure_split_explainer":
        img_path = (base_dir / blk["image_path"]).resolve()
        uri, style_vars = resolve_image_attrs(img_path, blk.get("composition"), target_ratio=82.0 / 50.0)
        steps_html = []
        for st in blk.get("steps", []):
            tone = st.get("tone", "")
            cls = f"fig-step-item {tone}" if tone in ("bad", "good") else "fig-step-item"
            steps_html.append(f'<div class="{cls}">{format_rich_text(st["text"])}</div>')
        return (
            f'<div class="fig-split-box">'
            f'<div class="fig-split-media" style="{style_vars}"><img src="{uri}" alt="{esc(blk.get("title", ""))}"></div>'
            f'<div class="fig-split-steps">'
            f'<div class="fig-split-caption">{esc(blk.get("title", ""))}</div>'
            f'{"".join(steps_html)}'
            f"</div></div>"
        )

    if btype == "layered_penetration":
        layers_html = []
        for lyr in blk["layers"]:
            nodes = lyr["nodes"]
            nodes_html = []
            for nd in nodes:
                role_cls = f"pen-node {nd['role']}" if nd.get("role") in ("controller", "core-entity") else "pen-node"
                nodes_html.append(f'<div class="{role_cls}"><b>{esc(nd["name"])}</b><span>{format_rich_text(nd["detail"])}</span></div>')
            layers_html.append(
                f'<div class="pen-layer">'
                f'<div class="pen-layer-label">{esc(lyr["label"])}</div>'
                f'<div class="pen-nodes" style="--node-cols:{len(nodes)}">{"".join(nodes_html)}</div>'
                f"</div>"
            )
        return f'<div class="penetration-box">{"".join(layers_html)}</div>'

    if btype == "bento_split":
        l_fr = blk.get("left_fr", "1fr")
        r_fr = blk.get("right_fr", "1fr")
        left_html = render_block(blk["left"], base_dir, theme)
        right_html = render_block(blk["right"], base_dir, theme)
        return f'<div class="bento-two-col" style="--left-fr:{l_fr};--right-fr:{r_fr}">{left_html}{right_html}</div>'

    if btype == "bento_card":
        tone = blk.get("tone", "")
        cls_map = {"risk": "bento-card risk-card", "turnaround": "bento-card turnaround", "amber": "bento-card amber-card"}
        cls = cls_map.get(tone, "bento-card")
        ic = icon_svg(blk["icon"]) if blk.get("icon") else ""
        lis = "".join(f"<li>{format_rich_text(item)}</li>" for item in blk.get("bullets", []))
        return (
            f'<div class="{cls}">'
            f'<div class="bento-card-title">{ic}<span>{esc(blk["title"])}</span></div>'
            f'<ul class="bento-list">{lis}</ul>'
            f"</div>"
        )

    if btype == "versus_cards":
        left_lis = "".join(f"<li>{format_rich_text(x)}</li>" for x in blk["bad"]["bullets"])
        right_lis = "".join(f"<li>{format_rich_text(x)}</li>" for x in blk["good"]["bullets"])
        return (
            f'<div class="bento-two-col">'
            f'<div class="bento-card risk-card"><div class="bento-card-title">{icon_svg("alert-triangle")}<span>✗ {esc(blk["bad"]["title"])}</span></div><ul class="bento-list">{left_lis}</ul></div>'
            f'<div class="bento-card turnaround"><div class="bento-card-title">{icon_svg("check-circle")}<span>✓ {esc(blk["good"]["title"])}</span></div><ul class="bento-list">{right_lis}</ul></div>'
            f"</div>"
        )

    if btype == "price_band":
        cards = []
        for tier in blk["tiers"]:
            t_cls = f"price-card {tier.get('tone', '')}".strip()
            cards.append(
                f'<div class="{t_cls}">'
                f'<div class="price-card-kicker">{esc(tier["kicker"])}</div>'
                f'<div class="price-card-val">{esc(tier["price"])}</div>'
                f'<div>{format_rich_text(tier["detail"])}</div>'
                f"</div>"
            )
        return f'<div class="price-band-grid">{"".join(cards)}</div>'

    if btype == "table":
        cols = blk["columns"]
        num_cols = set(blk.get("numeric_column_indices", []))
        hi_rows = set(blk.get("highlight_row_indices", []))
        ths = "".join(f'<th class="{"num" if idx in num_cols else ""}">{esc(c)}</th>' for idx, c in enumerate(cols))
        trs = []
        for r_idx, row in enumerate(blk["rows"]):
            tds = "".join(
                f'<td class="{"num" if c_idx in num_cols else ""}">{format_table_cell(str(cell), c_idx in num_cols)}</td>'
                for c_idx, cell in enumerate(row)
            )
            r_cls = ' class="highlight-row"' if r_idx in hi_rows else ""
            trs.append(f"<tr{r_cls}>{tds}</tr>")
        foot = f'<div class="table-foot">{format_rich_text(blk["footnote"])}</div>' if blk.get("footnote") else ""
        head = f'<div class="sub-heading-bar">{esc(blk["title"])}</div>' if blk.get("title") else ""
        return (
            f'<div class="table-block">{head}'
            f'<table class="consulting-table"><thead><tr>{ths}</tr></thead><tbody>{"".join(trs)}</tbody></table>'
            f"{foot}</div>"
        )

    if btype == "architecture_flow":
        stages = blk["stages"]
        cards = []
        for st in stages:
            f_cls = "flow-stage focal" if st.get("focal") else "flow-stage"
            ic = icon_svg(st.get("icon", "layers"))
            metric = f'<div class="flow-stage-metric">{esc(st["metric"])}</div>' if st.get("metric") else ""
            cards.append(
                f'<div class="{f_cls}">'
                f'<div class="flow-stage-head">{ic}<span>{esc(st["title"])}</span></div>'
                f"{metric}"
                f'<div class="flow-stage-body">{format_rich_text(st["detail"])}</div>'
                f"</div>"
            )
        head = f'<div class="sub-heading-bar">{esc(blk["title"])}</div>' if blk.get("title") else ""
        return f'<div class="diagram-block">{head}<div class="flow-stages" style="--stage-count:{len(stages)}">{"".join(cards)}</div></div>'

    if btype == "callout_grid":
        items = blk["items"]
        cols = int(blk.get("columns", 2))
        cards = []
        for it in items:
            tone = it.get("tone", "neutral")
            cls = f"callout-item {tone}" if tone in ("risk", "opportunity") else "callout-item"
            ic = icon_svg(it.get("icon", "target"))
            cards.append(
                f'<div class="{cls}">'
                f'<div class="callout-head">{ic}<span>{esc(it["title"])}</span></div>'
                f'<div class="callout-body">{format_rich_text(it["body"])}</div>'
                f"</div>"
            )
        return f'<div class="callout-grid" style="--cols:{cols}">{"".join(cards)}</div>'

    raise ValueError(f"Unsupported block type: {btype}")


def render_section_blocks(blocks: list[dict[str, Any]], base_dir: Path, theme: dict[str, Any]) -> str:
    """Render section blocks, auto-pairing square/4:3 illustrations with adjacent prose/callout blocks into a left-image/right-text split."""
    out: list[str] = []
    i = 0
    while i < len(blocks):
        blk = blocks[i]
        if blk.get("type") == "illustration" and not blk.get("full_width", False) and i + 1 < len(blocks):
            img_path = (base_dir / blk["image_path"]).resolve()
            dims = png_or_jpeg_dims(img_path.read_bytes()) if img_path.is_file() and img_path.suffix.lower() != ".svg" else None
            src_ratio = (dims[0] / dims[1]) if dims else 2.65
            nxt = blocks[i + 1]
            can_pair = (
                (src_ratio <= 1.45 and nxt.get("type") in ("prose", "callout_grid", "bento_card"))
                or (src_ratio <= 1.85 and nxt.get("type") in ("callout_grid", "bento_card"))
            )
            if can_pair:
                comp_eff = dict(blk.get("composition") or {}, fit="cover")
                uri, style_vars = resolve_image_attrs(img_path, comp_eff, target_ratio=src_ratio)
                cap = esc(blk.get("caption", ""))
                prov = esc(sanitize_provenance(blk.get("provenance_note", "")))
                prov_html = f'<span class="media-prov">{prov}</span>' if prov else ""
                aspect_css = f"--img-aspect:{dims[0]}/{dims[1]}" if dims else "--img-aspect:1/1"
                left_media = (
                    f'<figure class="editorial-media-col">'
                    f'<div class="editorial-media-card" style="{style_vars};{aspect_css}"><img src="{uri}" alt="{cap}"></div>'
                    f'<figcaption class="editorial-media-cap">{cap}{prov_html}</figcaption>'
                    f"</figure>"
                )
                if nxt["type"] == "prose":
                    nxt_adj = dict(nxt, columns=1)
                elif nxt["type"] == "callout_grid":
                    nxt_adj = dict(nxt, columns=1)
                else:
                    nxt_adj = nxt
                right_content = render_block(nxt_adj, base_dir, theme)
                out.append(f'<div class="editorial-media-split">{left_media}<div class="editorial-split-body">{right_content}</div></div>')
                i += 2
                continue
        out.append(render_block(blk, base_dir, theme))
        i += 1
    return "".join(out)


def assemble_bento_dense(doc: dict[str, Any], base_dir: Path, theme: dict[str, Any]) -> str:
    css = (SKILL_ROOT / "assets" / "templates" / "report-a4-bento-dense.css").read_text(encoding="utf-8")
    meta = doc["meta"]
    sections = doc.get("sections", [])
    total_pages = 1 + len(sections)

    # 1. Executive Cockpit Cover Page (Page 1)
    kpis_html = []
    for k in doc.get("cockpit_kpis", []):
        tone = k.get("tone", "")
        cls = f"cockpit-card {tone}".strip()
        ic = icon_svg(k["icon"]) if k.get("icon") else ""
        kpis_html.append(
            f'<div class="{cls}">'
            f'<div class="cockpit-card-top"><span>{esc(k["label"])}</span>{ic}</div>'
            f'<div class="cockpit-val">{esc(k["value"])}</div>'
            f'<div class="cockpit-note">{format_rich_text(k["note"])}</div>'
            f"</div>"
        )
    cockpit_section = f'<div class="cockpit-grid">{"".join(kpis_html)}</div>' if kpis_html else ""

    paradox = doc.get("paradox_alerts")
    paradox_html = ""
    if paradox:
        p_items = "".join(
            f'<div><span class="paradox-tag">{esc(it["tag"])}</span>{format_rich_text(it["text"])}</div>'
            for it in paradox.get("items", [])
        )
        paradox_html = (
            f'<div class="paradox-box">'
            f'<div class="paradox-head">{icon_svg("alert-triangle")}<span>{esc(paradox.get("title", "核心假设红牌警示"))}</span></div>'
            f'<div class="paradox-grid">{p_items}</div>'
            f"</div>"
        )

    cover_blocks_html = "".join(render_block(b, base_dir, theme) for b in doc.get("cover_blocks", []))

    toc_links = "".join(
        f'<a href="#{sec.get("id", f"sec-{idx:02d}")}"><b>P{idx + 1:02d}</b>{esc(sec.get("nav_short", sec["action_title"][:16]))}</a>'
        for idx, sec in enumerate(sections, 1)
    )
    toc_strip = f'<nav class="toc-strip" aria-label="章节速览">{toc_links}</nav>' if toc_links else ""

    p1_html = f"""
    <section class="bento-page" id="page-cover">
      <header class="hero-banner">
        <div class="hero-pill">{esc(meta.get("report_type", "COMMERCIAL DUE DILIGENCE & RESTRUCTURING REPORT"))}</div>
        <h1 class="hero-title">{esc(meta["title"])}</h1>
        <p class="hero-subtitle">{esc(meta.get("subtitle", ""))}</p>
        <div class="hero-meta-bar">
          <span>调研基准日：{esc(meta.get("date", ""))}</span>
          <span>研究视角：{esc(meta.get("methodology", ""))}</span>
          <span>边界范围：{esc(meta.get("geography", ""))} · {esc(meta.get("time_horizon", ""))}</span>
        </div>
      </header>
      {cockpit_section}
      {paradox_html}
      {cover_blocks_html}
      {toc_strip}
      <footer class="bento-footer">
        <span>{esc(meta.get("cover_footer_note", meta["title"]))}</span>
        <span class="bento-footer-page">基准日：{esc(meta.get("date", ""))} ｜ Page 01 / {total_pages:02d}</span>
      </footer>
    </section>
    """

    # 2. Interior 1-Chapter-Per-Page Bento Pages
    sec_pages = []
    for idx, sec in enumerate(sections, 1):
        sid = sec.get("id", f"sec-{idx:02d}")
        pg_num = idx + 1
        blks_html = render_section_blocks(sec.get("blocks", []), base_dir, theme)

        refs_html = ""
        if idx == len(sections) and doc.get("references"):
            r_items = "".join(
                f'<li id="ref-{r_i}"><strong>[{r_i}] ({esc(r.get("tier", "A"))}级)</strong> {esc(r["title"])} · <a href="{esc(r["url"])}">{esc(r["url"])}</a></li>'
                for r_i, r in enumerate(doc["references"], 1)
            )
            refs_html = f'<div><div class="sub-heading-bar">全报告核心一手参考信源核验索引（A/B级可点击溯源）</div><ol class="ref-compact-grid">{r_items}</ol></div>'

        lead_p = f'<p class="bento-sec-lead">{format_rich_text(sec["lead_summary"])}</p>' if sec.get("lead_summary") else ""
        page_src = sec.get("page_sources", "一手核验证据总账 (02-ledger.json)")
        sec_pages.append(
            f'<section class="bento-page" id="{sid}" data-chapter="{idx:02d}">'
            f'<div class="bento-eyebrow">'
            f'<strong>CHAPTER {idx:02d} · {esc(sec.get("kicker", ""))}</strong>'
            f'<span>{esc(sec.get("eyebrow_right", ""))}</span>'
            f"</div>"
            f'<header class="bento-sec-head">'
            f'<div class="bento-sec-title-row"><span class="bento-sec-badge">{idx:02d}</span><h1 class="bento-sec-title">{esc(sec["action_title"])}</h1></div>'
            f"{lead_p}"
            f"</header>"
            f"{blks_html}"
            f"{refs_html}"
            f'<footer class="bento-footer">'
            f"<span>核心信源：{format_rich_text(page_src)}</span>"
            f'<span class="bento-footer-page">Page {pg_num:02d} / {total_pages:02d}</span>'
            f"</footer>"
            f"</section>"
        )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{esc(meta["title"])}</title>
<style>{build_css_vars(theme)}\n{css}</style>
</head>
<body>
{p1_html}
{"".join(sec_pages)}
</body>
</html>
"""


def assemble_a4_editorial(doc: dict[str, Any], base_dir: Path, theme: dict[str, Any], probe_mode: bool = False) -> str:
    css = (SKILL_ROOT / "assets" / "templates" / "report-a4-editorial.css").read_text(encoding="utf-8")
    meta = doc["meta"]

    cover_img_spec = doc.get("cover_illustration")
    if cover_img_spec and cover_img_spec.get("image_path"):
        img_p = (base_dir / cover_img_spec["image_path"]).resolve()
        uri, st_vars = resolve_image_attrs(img_p, cover_img_spec.get("composition"), target_ratio=178.0 / 108.0)
        cover_vis = f'<div class="cover-visual-frame" style="{st_vars}"><img src="{uri}" alt="{esc(cover_img_spec.get("caption", ""))}"></div>'
        cover_cap = f'<div class="cover-visual-caption">{esc(cover_img_spec.get("caption", ""))}</div>'
    else:
        cover_vis = f'<div class="cover-visual-frame">{default_geometric_cover_svg(theme, meta["title"])}</div>'
        cover_cap = '<div class="cover-visual-caption">Swiss Geometric Cover Edition · Vector Native</div>'

    scqa = doc.get("scqa", {})
    scqa_rows = "".join(
        f'<div class="scqa-tag">{lbl}</div><div>{format_rich_text(scqa[k])}</div>'
        for k, lbl in (("situation", "背景基线 S"), ("complication", "核心冲突 C"), ("question", "决策之问 Q"), ("answer", "顶层判断 A"))
        if scqa.get(k)
    )
    scqa_html = f'<div class="scqa-card"><div class="scqa-grid">{scqa_rows}</div></div>' if scqa_rows else ""

    kpi_svg_html = ""
    if doc.get("kpi_strip_svg"):
        kpi_raw = read_safe_svg((base_dir / doc["kpi_strip_svg"]).resolve())
        kpi_svg_html = f'<div class="kpi-strip-wrap">{kpi_raw}</div>'

    toc_items = []
    sections_html = []
    toc_pages: dict[str, int] = doc.get("_resolved_toc_pages", {})

    for idx, sec in enumerate(doc["sections"], 1):
        sid = sec.get("id", f"sec-{idx:02d}")
        pg_txt = f"{toc_pages[sid]:02d}" if sid in toc_pages else "--"
        toc_items.append(
            f'<li class="toc-item">'
            f'<span class="toc-num">{idx:02d}</span>'
            f'<a href="#{sid}">{esc(sec["action_title"])}</a>'
            f'<span class="toc-page" data-toc-for="{sid}">{pg_txt}</span>'
            f"</li>"
        )
        probe_link = (
            f'<a href="https://yuan-toc-probe.invalid/{sid}" style="color:inherit;text-decoration:none">{esc(sec["action_title"])}</a>'
            if probe_mode
            else esc(sec["action_title"])
        )
        p_cls = "report-section page-start" if sec.get("page_break_before", False) else "report-section"
        ic = icon_svg(sec.get("icon", "compass"))
        lead = f'<div class="section-lead">{format_rich_text(sec["lead_summary"])}</div>' if sec.get("lead_summary") else ""
        blks = render_section_blocks(sec.get("blocks", []), base_dir, theme)
        sections_html.append(
            f'<section id="{sid}" class="{p_cls}" data-sec-idx="{idx}">'
            f'<header class="section-header">'
            f'<div class="section-kicker">{ic}<span>SECTION {idx:02d} · {esc(sec.get("kicker", "DEEP ANALYSIS"))}</span></div>'
            f'<h1 class="section-title">{probe_link}</h1>'
            f"{lead}</header>"
            f"{blks}</section>"
        )

    back_id = "sec-backmatter"
    back_pg_txt = f"{toc_pages[back_id]:02d}" if back_id in toc_pages else "--"
    toc_items.append(
        f'<li class="toc-item"><span class="toc-num">REF</span>'
        f'<a href="#{back_id}">口径边界、证伪红线与一手参考文献索引</a>'
        f'<span class="toc-page" data-toc-for="{back_id}">{back_pg_txt}</span></li>'
    )

    gaps_li = "".join(f"<li>{format_rich_text(g)}</li>" for g in doc.get("limitations_and_gaps", []))
    gaps_html = (
        f'<div class="limitations-box"><h3>口径差异、公开数据缺口与证伪边界（Falsification &amp; Boundaries）</h3>'
        f"<ul>{gaps_li}</ul></div>"
        if gaps_li
        else ""
    )

    refs_li = []
    for r_idx, ref in enumerate(doc.get("references", []), 1):
        refs_li.append(
            f'<li id="ref-{r_idx}" class="ref-item">'
            f'<span class="ref-num">[{r_idx}]</span>'
            f'<span class="tier-badge">{esc(ref.get("tier", "A"))}级</span>'
            f'<span><strong>{esc(ref["title"])}</strong> · {esc(ref.get("publisher", ""))} ({esc(ref.get("date", ""))}) · '
            f'<a href="{esc(ref["url"])}">{esc(ref["url"])}</a></span>'
            f"</li>"
        )
    back_probe = (
        f'<a href="https://yuan-toc-probe.invalid/{back_id}" style="color:inherit;text-decoration:none">一手信源与分级参考文献索引</a>'
        if probe_mode
        else "一手信源与分级参考文献索引"
    )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(meta["title"])}</title>
<style>{build_css_vars(theme)}\n{css}</style>
</head>
<body>
<main class="report-container">
  <section class="cover-page">
    <div>
      <div class="cover-masthead">
        <span class="cover-kicker">{esc(meta.get("report_type", "DEEP RESEARCH REPORT"))}</span>
        <span>{esc(meta.get("serial", "YUAN-RESEARCH · EDITION 01"))} · {esc(meta.get("date", ""))}</span>
      </div>
      <div class="cover-hero-copy">
        <div class="cover-domain-label">{esc(meta.get("domain_tag", "STRATEGIC & QUANTITATIVE INTELLIGENCE"))}</div>
        <h1 class="cover-title">{esc(meta["title"])}</h1>
        <p class="cover-subtitle">{esc(meta.get("subtitle", ""))}</p>
      </div>
      {cover_vis}
      {cover_cap}
    </div>
    <div>
      <div class="cover-thesis-box">
        <div class="cover-thesis-label">CORE GOVERNING THESIS · 核心顶层判断</div>
        <div class="cover-thesis-text">{format_rich_text(meta.get("governing_thesis", ""))}</div>
      </div>
      <div class="cover-meta-grid">
        <div class="cover-meta-item"><strong>地理与市场边界</strong>{esc(meta.get("geography", "全球核心市场"))}</div>
        <div class="cover-meta-item"><strong>统计与预测周期</strong>{esc(meta.get("time_horizon", "2023–2029E"))}</div>
        <div class="cover-meta-item"><strong>方法论透镜</strong>{esc(meta.get("methodology", "多波次取证 + Python三角配平"))}</div>
        <div class="cover-meta-item"><strong>证据基线</strong>{len(doc.get("references", []))} 项分级信源核验</div>
      </div>
    </div>
  </section>

  <section class="front-matter">
    <div class="eyebrow-rule"><h1 class="eyebrow-h1">EXECUTIVE BRIEFING · 高管立项导读</h1><span>{esc(meta.get("serial", "EXECUTIVE SUMMARY & NAVIGATION"))}</span></div>
    {scqa_html}
    {kpi_svg_html}
    <nav class="toc-box" aria-label="目录">
      <div class="toc-heading">CONTENTS · 核心章节结论导航（Action Titles）</div>
      <ol class="toc-list">{"".join(toc_items)}</ol>
    </nav>
  </section>

  {"".join(sections_html)}

  <section id="{back_id}" class="back-matter">
    {gaps_html}
    <div class="eyebrow-rule"><h1 class="eyebrow-h1">PRIMARY BIBLIOGRAPHY · {back_probe}</h1><span>SOURCE TIER A / B VERIFIED</span></div>
    <ol class="ref-list">{"".join(refs_li)}</ol>
  </section>
</main>
</body>
</html>
"""


def assemble_16x9(doc: dict[str, Any], base_dir: Path, theme: dict[str, Any]) -> str:
    css = (SKILL_ROOT / "assets" / "templates" / "report-16x9-consulting.css").read_text(encoding="utf-8")
    meta = doc["meta"]
    slides = [
        f"""<section class="deck-slide cover-slide">
          <div class="slide-topbar" style="border-color:#334155;color:#94A3B8"><b>{esc(meta.get("report_type", "EXECUTIVE DECK"))}</b><span>{esc(meta.get("date", ""))}</span></div>
          <div>
            <h1 class="cover-title">{esc(meta["title"])}</h1>
            <p class="cover-subtitle">{esc(meta.get("subtitle", ""))}</p>
          </div>
          <div class="slide-takeaway" style="background:#1E293B;color:#F8FAFC">
            <span>{format_rich_text(meta.get("governing_thesis", ""))}</span>
            <span class="slide-foot" style="color:#94A3B8">{esc(meta.get("geography", ""))} · {esc(meta.get("time_horizon", ""))}</span>
          </div>
        </section>"""
    ]
    total_slides = len(doc["sections"]) + 2
    for idx, sec in enumerate(doc["sections"], 2):
        blks = sec.get("blocks", [])
        left_html = render_block(blks[0], base_dir, theme) if blks else ""
        right_html = "".join(render_block(b, base_dir, theme) for b in blks[1:]) if len(blks) > 1 else ""
        body_cls = "slide-body" if right_html else "slide-body single-col"
        slides.append(
            f'<section id="{sec.get("id", f"sec-{idx}")}" class="deck-slide">'
            f'<div class="slide-topbar"><b>SECTION {idx - 1:02d} · {esc(sec.get("kicker", "INSIGHT"))}</b><span>SLIDE {idx:02d} / {total_slides:02d}</span></div>'
            f'<h1 class="slide-action-title">{esc(sec["action_title"])}</h1>'
            f'<div class="{body_cls}"><div>{left_html}</div>{f"<div>{right_html}</div>" if right_html else ""}</div>'
            f'<div class="slide-takeaway"><span>{format_rich_text(sec.get("lead_summary", ""))}</span><span class="slide-foot">{esc(meta["title"])}</span></div>'
            f"</section>"
        )
    refs_li = "".join(
        f'<div style="font-size:7.6pt;margin-bottom:3px"><strong>[{i}] ({esc(r.get("tier","A"))}级)</strong> {esc(r["title"])} · <a href="{esc(r["url"])}">{esc(r["url"])}</a></div>'
        for i, r in enumerate(doc.get("references", []), 1)
    )
    slides.append(
        f'<section class="deck-slide">'
        f'<div class="slide-topbar"><b>FALSIFICATION &amp; SOURCES</b><span>SLIDE {total_slides:02d} / {total_slides:02d}</span></div>'
        f'<h1 class="slide-action-title">口径边界、证伪红线与一手核验信源清单</h1>'
        f'<div class="slide-body single-col"><div>{refs_li}</div></div>'
        f'<div class="slide-takeaway"><span>测算口径与证据边界详见正文及参考文献</span><span class="slide-foot">YUAN-RESEARCH</span></div>'
        f"</section>"
    )
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>{esc(meta["title"])}</title><style>{build_css_vars(theme)}\n{css}</style></head><body>{"".join(slides)}</body></html>"""


def render_doc(doc_path: Path, out_html: Path, probe_mode: bool = False) -> None:
    doc = json.loads(scan_file_for_secrets(doc_path))
    require_review_format(doc)
    for ref in doc.get("references", []):
        parse_url(ref.get("url"))
    layout = doc.get("meta", {}).get("layout", "a4-bento-dense")
    theme_name = doc.get("meta", {}).get("theme", "botanical-emerald")
    theme = THEMES.get(theme_name, THEMES["botanical-emerald"])
    base_dir = doc_path.parent

    if layout == "a4-bento-dense":
        html_str = assemble_bento_dense(doc, base_dir, theme)
    elif layout == "16x9-consulting":
        html_str = assemble_16x9(doc, base_dir, theme)
    else:
        html_str = assemble_a4_editorial(doc, base_dir, theme, probe_mode=probe_mode)

    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html_str, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Assemble self-contained HTML report from 06-report-doc.json.")
    parser.add_argument("--doc", required=True, help="Path to 06-report-doc.json")
    parser.add_argument("--out", required=True, help="Output HTML path")
    parser.add_argument("--probe-toc", action="store_true", help="Emit probe anchor URIs for Pass-1 PDF page mapping")
    args = parser.parse_args()
    render_doc(Path(args.doc).resolve(), Path(args.out).resolve(), probe_mode=args.probe_toc)


if __name__ == "__main__":
    main()
