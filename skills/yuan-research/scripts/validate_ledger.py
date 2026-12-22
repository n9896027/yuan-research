#!/usr/bin/env python3
"""
validate_ledger.py — Truth-preservation, live URL reachability & consulting-rigor gate for Yuan-Research v1.2.
Verifies:
  1. Single-source ledger integrity (every metric bound to valid source IDs + URLs; C-tier alone blocked)
  2. Concurrent HTTP reachability check on cited external URLs (blocks hallucinated 404/410/NXDOMAIN links)
  3. yuan-writing prose_diff.py --strict zero-drift check between draft.md and polished.md
  4. Report document quality invariants:
     - Action Title check (rejects generic noun-phrase headings like '市场规模分析')
     - Zero colored Emoji pollution
     - Zero internal image-prompt metadata leakage in reader captions / provenance notes
     - Heuristic CA / CEP provenance honesty disclosure check
     - Citation reference [N] completeness against bibliography
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from numeric import check_finite
from preflight import SECRET_PATTERNS, scan_file_for_secrets
from review_scores import SCORE_ERROR, invalid_review
from url_guard import Blocked, check_single_url, is_public_http_url, parse_url

SKILL_ROOT = Path(__file__).resolve().parent.parent


def resolve_prose_diff_script() -> Path | None:
    env_p = os.environ.get("YUAN_WRITING_PROSE_DIFF")
    candidates = [Path(env_p)] if env_p else []
    candidates.extend([
        SKILL_ROOT.parent / "yuan-writing" / "scripts" / "prose_diff.py",
        Path.home() / ".mirasim" / "skills" / "yuan-writing" / "scripts" / "prose_diff.py",
        Path.home() / ".codex" / "skills" / "yuan-writing" / "scripts" / "prose_diff.py",
        Path.home() / ".claude" / "skills" / "yuan-writing" / "scripts" / "prose_diff.py",
        Path.home() / ".agents" / "skills" / "yuan-writing" / "scripts" / "prose_diff.py",
    ])
    for c in candidates:
        if c and c.is_file():
            return c
    return None


BUILTIN_NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])[+-]?\d[\d,]*(?:\.\d+)?%?")


def builtin_strict_drift_check(draft_path: Path, polished_path: Path) -> list[str]:
    """Portable fallback zero-drift check when yuan-writing is not co-installed."""
    d_txt = draft_path.read_text(encoding="utf-8")
    p_txt = polished_path.read_text(encoding="utf-8")
    d_nums = Counter(BUILTIN_NUM_TOKEN_RE.findall(d_txt))
    p_nums = Counter(BUILTIN_NUM_TOKEN_RE.findall(p_txt))
    missing = sorted(d_nums - p_nums)
    added = sorted(p_nums - d_nums)
    d_cites = Counter(CITATION_NUM_RE.findall(d_txt))
    p_cites = Counter(CITATION_NUM_RE.findall(p_txt))
    errs: list[str] = []
    if missing or added:
        errs.append(f"Built-in strict numeric drift detected (missing={missing[:8]}, added={added[:8]})")
    if d_cites != p_cites:
        errs.append(f"Built-in strict citation drift detected (draft={sorted(d_cites)}, polished={sorted(p_cites)})")
    return errs


# Block colored supplementary emojis (U+1F300..1FAFF) and colored emoji dingbats, while permitting monochrome typographic glyphs (✓ ✗)
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2705\u274C\u274E\u2728\u26A0\u26A1]|\uFE0F")
GENERIC_LABEL_RE = re.compile(
    r"^(?:[一二三四五六七八九十0-9]+[、.．\s]*)?(?:市场规模|行业现状|竞争格局|消费者画像|未来趋势|发展建议|风险提示|总结与展望|财务分析|品牌分析)(?:分析|概述|介绍|研究|情况)?$"
)
CITATION_NUM_RE = re.compile(r"\[(\d+)\]")
PROMPT_LEAK_RE = re.compile(
    r"(?i)\b(zero\s*text|no\s*text|no\s*letters|monocle\s*isometric|linocut|screenprint|prompt\s*:|1024x\d*|kodak\s*portra)\b"
)
HEURISTIC_DISCLOSURE_RE = re.compile(r"(编码|代理|公开口碑|非大样本|Heuristic)", re.IGNORECASE)


def verify_external_urls(urls_by_id: list[tuple[str, str]]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    dedup: dict[str, str] = {}
    for sid, url in urls_by_id:
        try:
            parse_url(url)
        except Blocked as exc:
            errors.append(f"Source URL [{sid}] rejected ({exc})")
        else:
            dedup.setdefault(url, sid)
    if dedup:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(dedup))) as pool:
            futures = [pool.submit(check_single_url, sid, url) for url, sid in dedup.items()]
            for future in futures:
                sid, _, status = future.result()
                if isinstance(status, int) and 200 <= status < 300:
                    continue
                if status in (401, 403, 405, 429):
                    warnings.append(f"Source URL [{sid}] returned HTTP {status} (content unverified)")
                else:
                    errors.append(f"Source URL [{sid}] failed ({status})")
    return errors, warnings


def validate_reference_urls(sources: list) -> list[str]:
    errors = []
    for idx, source in enumerate(sources, 1):
        try:
            parse_url(source.get("url"))
        except Blocked as exc:
            errors.append(f"Reference #{idx} requires a public HTTP(S) URL ({exc})")
    return errors


def validate_ledger_obj(ledger: dict) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if invalid_review(ledger):
        errors.append(SCORE_ERROR)
    check_finite(ledger)
    entries = ledger.get("sources", [])
    errors.extend(validate_reference_urls(entries))
    sources = {s["id"]: s for s in entries}
    if not sources or len(entries) != len(sources) or any(not isinstance(k, str) or not k.strip() for k in sources):
        errors.append("Ledger requires non-empty sources with unique IDs")
    for sid, s in sources.items():
        if s.get("tier") not in ("A", "B", "C"):
            errors.append(f"Source '{sid}' missing valid tier A/B/C")

    for mid, m in ledger.get("metrics", {}).items():
        for req in ("label", "value", "unit", "period", "confidence", "sources"):
            if req not in m:
                errors.append(f"Metric '{mid}' missing required field '{req}'")
        value = m.get("value")
        if (value is None or isinstance(value, bool)
                or isinstance(value, str) and (not value.strip() or re.fullmatch(r"[+-]?(?:nan|inf(?:inity)?)", value.strip(), re.I))):
            errors.append(f"Metric '{mid}' has empty or invalid value")
        sids = m.get("sources", [])
        if not isinstance(sids, list) or not sids:
            errors.append(f"Metric '{mid}' has empty or invalid sources list")
            continue
        tiers = []
        for sid in sids:
            if sid not in sources:
                errors.append(f"Metric '{mid}' references unknown source '{sid}'")
            else:
                tiers.append(sources[sid].get("tier"))
        if tiers and all(t == "C" for t in tiers) and m.get("confidence") == "high":
            errors.append(f"Metric '{mid}' relies solely on C-tier sources yet claims 'high' confidence")
        elif tiers and all(t == "C" for t in tiers):
            warnings.append(f"Metric '{mid}' relies only on C-tier clue source; mark explicitly as unverified")
    return errors, warnings


def check_action_title(title: str, ctx: str, errors: list[str]) -> None:
    clean = title.strip()
    if GENERIC_LABEL_RE.match(clean) or len(clean) < 9:
        errors.append(f"{ctx} violates Action Title rule (too short or generic noun label): '{clean}'")


def validate_report_doc(doc: dict, ledger_sources_count: int, quant_out: dict | None = None) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if invalid_review(doc):
        errors.append(SCORE_ERROR)
    raw_dump = json.dumps(doc, ensure_ascii=False)
    emoji_hits = EMOJI_RE.findall(raw_dump)
    if emoji_hits:
        errors.append(f"Report document contains banned emoji characters: {''.join(sorted(set(emoji_hits)))}")

    bib = doc.get("references", [])
    errors.extend(validate_reference_urls(bib))
    max_ref = len(bib) if bib else ledger_sources_count
    cited = [int(n) for n in CITATION_NUM_RE.findall(raw_dump)]
    for c in cited:
        if c < 1 or c > max_ref:
            errors.append(f"Inline citation [{c}] out of bounds (references count = {max_ref})")

    for idx, sec in enumerate(doc.get("sections", []), 1):
        check_action_title(sec.get("action_title", ""), f"Section #{idx}", errors)
        for b_idx, blk in enumerate(sec.get("blocks", []), 1):
            btype = blk.get("type")
            if btype == "chart" and blk.get("action_title"):
                check_action_title(blk["action_title"], f"Section #{idx} Chart #{b_idx}", errors)
            if btype in ("illustration", "figure_split_explainer"):
                for fld in ("caption", "provenance_note", "title"):
                    val = str(blk.get(fld, ""))
                    if val and PROMPT_LEAK_RE.search(val):
                        errors.append(
                            f"Section #{idx} Block #{b_idx} '{fld}' leaks internal image-prompt metadata: '{val}'"
                        )

    if quant_out:
        uses_heuristic = any(
            isinstance(v, dict) and v.get("data_provenance") == "heuristic_proxy"
            for v in quant_out.get("results", {}).values()
        )
        if uses_heuristic and not HEURISTIC_DISCLOSURE_RE.search(raw_dump):
            errors.append(
                "Quant outputs include 'heuristic_proxy' CA/CEP models, but 06-report-doc.json lacks explicit disclosure ('定性编码/代理/非大样本')"
            )

    if not doc.get("limitations_and_gaps") and doc.get("meta", {}).get("layout") != "a4-bento-dense":
        warnings.append("Report document has no 'limitations_and_gaps' entries; ensure conflicts/missing data are disclosed")
    return errors, warnings


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate ledger, live URLs, yuan-writing fidelity, and report structure.")
    parser.add_argument("--prompt", action="append", default=[], help="Local outbound prompt file to scan (repeatable)")
    parser.add_argument("--ledger", help="Path to 02-ledger.json")
    parser.add_argument("--draft", help="Optional path to pre-polish draft.md")
    parser.add_argument("--polished", help="Optional path to yuan-writing polished.md")
    parser.add_argument("--report-spec", "--report-doc", dest="report_spec", help="Optional path to 06-report-doc.json")
    parser.add_argument("--quant-out", help="Optional path to 02-quant-outputs.json")
    parser.add_argument("--offline", action="store_true", help="Skip live HTTP reachability check on source URLs")
    args = parser.parse_args()

    errors: list[str] = []
    warnings: list[str] = []

    for prompt in args.prompt:
        scan_file_for_secrets(Path(prompt))
    if not args.ledger:
        if not args.prompt or any((args.draft, args.polished, args.report_spec, args.quant_out)):
            parser.error("--ledger is required except for standalone --prompt preflight")
        print("PASS: Local prompt preflight completed.")
        return

    ledger_path = Path(args.ledger).resolve()
    q_cand = Path(args.quant_out) if args.quant_out else ledger_path.parent / "02-quant-outputs.json"
    ledger = json.loads(scan_file_for_secrets(ledger_path))
    quant_out = None
    if args.quant_out or q_cand.is_file():
        quant_out = json.loads(scan_file_for_secrets(q_cand))
        check_finite(quant_out)
        if (quant_out.get("status") != "ok" or not isinstance(quant_out.get("results"), dict)
                or not quant_out["results"]):
            errors.append("QUANT_OUTPUT: expected successful non-empty results")
    doc = json.loads(scan_file_for_secrets(Path(args.report_spec))) if args.report_spec else None
    for draft in (args.draft, args.polished):
        if draft and invalid_review(scan_file_for_secrets(Path(draft))):
            errors.append(SCORE_ERROR)
    if bool(args.draft) != bool(args.polished):
        parser.error("--draft and --polished must be provided together")
    l_err, l_warn = validate_ledger_obj(ledger)
    errors.extend(l_err)
    warnings.extend(l_warn)

    url_pairs = [(s.get("id", f"S{i}"), s.get("url", "")) for i, s in enumerate(ledger.get("sources", []), 1)]

    if args.draft and args.polished:
        prose_diff_bin = resolve_prose_diff_script()
        if prose_diff_bin is not None:
            proc = subprocess.run(
                [sys.executable, str(prose_diff_bin), args.draft, args.polished, "--strict"],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                errors.append(f"yuan-writing prose_diff --strict detected fidelity drift:\n{proc.stdout}\n{proc.stderr}".strip())
            else:
                print("PASS: yuan-writing prose_diff --strict verified zero numeric/citation drift.")
        else:
            b_errs = builtin_strict_drift_check(Path(args.draft), Path(args.polished))
            if b_errs:
                errors.extend(b_errs)
            else:
                print("PASS: Built-in strict verifier confirmed zero numeric/citation drift.")

    if args.report_spec:
        check_finite(doc)
        for idx, ref in enumerate(doc.get("references", []), 1):
            url_pairs.append((f"REF-{idx}", ref.get("url", "")))
        d_err, d_warn = validate_report_doc(doc, len(ledger.get("sources", [])), quant_out=quant_out)
        errors.extend(d_err)
        warnings.extend(d_warn)

    if not errors and not args.offline:
        u_err, u_warn = verify_external_urls(url_pairs)
        errors.extend(u_err)
        warnings.extend(u_warn)

    for w in warnings:
        print(f"WARN: {w}")
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"PASS: Ledger & report validation succeeded ({len(ledger.get('metrics', {}))} metrics, {len(ledger.get('sources', []))} sources).")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        sys.exit(f"ERROR: INVALID_INPUT ({type(exc).__name__})")
