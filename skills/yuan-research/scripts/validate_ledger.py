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
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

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
    d_nums = set(BUILTIN_NUM_TOKEN_RE.findall(d_txt))
    p_nums = set(BUILTIN_NUM_TOKEN_RE.findall(p_txt))
    missing = sorted(d_nums - p_nums)
    added = sorted(p_nums - d_nums)
    d_cites = set(CITATION_NUM_RE.findall(d_txt))
    p_cites = set(CITATION_NUM_RE.findall(p_txt))
    errs: list[str] = []
    if missing or added:
        errs.append(f"Built-in strict numeric drift detected (missing={missing[:8]}, added={added[:8]})")
    if d_cites != p_cites:
        errs.append(f"Built-in strict citation drift detected (draft={sorted(d_cites)}, polished={sorted(p_cites)})")
    return errs
# Block colored supplementary emojis (U+1F300..1FAFF) and colored emoji dingbats, while permitting monochrome typographic glyphs (✓ ✗ ★)
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2705\u274C\u274E\u2728\u26A0\u26A1]|\uFE0F")
GENERIC_LABEL_RE = re.compile(
    r"^(?:[一二三四五六七八九十0-9]+[、.．\s]*)?(?:市场规模|行业现状|竞争格局|消费者画像|未来趋势|发展建议|风险提示|总结与展望|财务分析|品牌分析)(?:分析|概述|介绍|研究|情况)?$"
)
CITATION_NUM_RE = re.compile(r"\[(\d+)\]")
PROMPT_LEAK_RE = re.compile(
    r"(?i)\b(zero\s*text|no\s*text|no\s*letters|monocle\s*isometric|linocut|screenprint|prompt\s*:|1024x\d*|kodak\s*portra)\b"
)
HEURISTIC_DISCLOSURE_RE = re.compile(r"(编码|代理|公开口碑|非大样本|Heuristic)", re.IGNORECASE)
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("PEM_PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("API_SECRET_KEY", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("GITHUB_TOKEN", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
]


def scan_file_for_secrets(file_path: Path) -> None:
    """Fail-closed secret preflight: abort with exit code 2 without echoing secret values."""
    txt = file_path.read_text(encoding="utf-8")
    for idx, line in enumerate(txt.splitlines(), 1):
        for label, pat in SECRET_PATTERNS:
            if pat.search(line):
                print(
                    f"CRITICAL: Suspected {label} detected in {file_path.name}:{idx}. Aborting fail-closed without echoing value.",
                    file=sys.stderr,
                )
                sys.exit(2)


def is_public_http_url(url: str) -> tuple[bool, str]:
    """Block SSRF against loopback, RFC1918 private, link-local, or cloud metadata addresses."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False, "INVALID_SCHEME_OR_HOST"
    host = parsed.hostname.strip().lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local") or host.endswith(".internal"):
        return False, "BLOCKED_LOCAL_HOST"
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return False, "DNS_FAIL"
    for info in infos:
        ip_str = info[4][0]
        ip_obj = ipaddress.ip_address(ip_str)
        if ip_obj.is_loopback or ip_obj.is_private or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved:
            return False, "BLOCKED_PRIVATE_IP"
    return True, "OK"


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        full_url = urllib.parse.urljoin(req.full_url, newurl)
        ok, reason = is_public_http_url(full_url)
        if not ok:
            raise urllib.error.URLError(f"Blocked unsafe redirect ({reason})")
        return super().redirect_request(req, fp, code, msg, headers, full_url)


def check_single_url(sid: str, url: str, timeout: float = 7.0) -> tuple[str, str, int | str]:
    ok_host, host_reason = is_public_http_url(url)
    if not ok_host:
        return sid, url, host_reason
    ctx = ssl.create_default_context()
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), _SafeRedirectHandler())
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36",
        "Accept": "text/html,application/pdf,application/xhtml+xml,*/*;q=0.8",
        "Range": "bytes=0-2048",
    }
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with opener.open(req, timeout=timeout) as resp:
            return sid, url, resp.getcode()
    except urllib.error.HTTPError as e:
        return sid, url, e.code
    except urllib.error.URLError as e:
        reason = str(getattr(e, "reason", e))
        if "CERTIFICATE_VERIFY_FAILED" in reason or "SSL" in reason:
            return sid, url, f"NET_WARN:TLS_VERIFY({reason[:48]})"
        if "Blocked unsafe redirect" in reason:
            return sid, url, "BLOCKED_PRIVATE_IP"
        if "nodename nor servname" in reason or "Name or service not known" in reason:
            return sid, url, "DNS_FAIL"
        return sid, url, f"NET_WARN:{reason[:60]}"
    except Exception as e:
        return sid, url, f"NET_WARN:{str(e)[:60]}"


def verify_external_urls(urls_by_id: list[tuple[str, str]]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    dedup: dict[str, str] = {}
    for sid, u in urls_by_id:
        if u and u.startswith(("http://", "https://")) and u not in dedup:
            dedup[u] = sid
    if not dedup:
        return errors, warnings

    items = [(sid, u) for u, sid in dedup.items()]
    ok_count = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(items))) as pool:
        futs = [pool.submit(check_single_url, sid, u) for sid, u in items]
        for fut in concurrent.futures.as_completed(futs):
            sid, u, status = fut.result()
            if isinstance(status, int) and 200 <= status < 400:
                ok_count += 1
            elif status in (404, 410, "DNS_FAIL", "BLOCKED_LOCAL_HOST", "BLOCKED_PRIVATE_IP", "INVALID_SCHEME_OR_HOST"):
                errors.append(f"Dead, unsafe, or hallucinated source URL [{sid}] ({status}): {u}")
            elif status in (401, 403, 405, 429):
                ok_count += 1
                warnings.append(f"Source URL [{sid}] returned HTTP {status} (host live, bot/WAF gated): {u}")
            else:
                warnings.append(f"Source URL [{sid}] transient network check ({status}): {u}")
    print(f"PASS: Live URL reachability verified ({ok_count}/{len(items)} live hosts, {len(errors)} dead 404/DNS).")
    return errors, warnings


def validate_ledger_obj(ledger: dict) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    sources = {s["id"]: s for s in ledger.get("sources", [])}
    for sid, s in sources.items():
        if s.get("tier") not in ("A", "B", "C"):
            errors.append(f"Source '{sid}' missing valid tier A/B/C")
        if not str(s.get("url", "")).startswith(("http://", "https://")):
            errors.append(f"Source '{sid}' must carry a verifiable http(s) URL")

    for mid, m in ledger.get("metrics", {}).items():
        for req in ("label", "value", "unit", "period", "confidence", "sources"):
            if req not in m:
                errors.append(f"Metric '{mid}' missing required field '{req}'")
        sids = m.get("sources", [])
        if not sids:
            errors.append(f"Metric '{mid}' has empty sources list")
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

    raw_dump = json.dumps(doc, ensure_ascii=False)
    emoji_hits = EMOJI_RE.findall(raw_dump)
    if emoji_hits:
        errors.append(f"Report document contains banned emoji characters: {''.join(sorted(set(emoji_hits)))}")

    bib = doc.get("references", [])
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
    parser.add_argument("--ledger", required=True, help="Path to 02-ledger.json")
    parser.add_argument("--draft", help="Optional path to pre-polish draft.md")
    parser.add_argument("--polished", help="Optional path to yuan-writing polished.md")
    parser.add_argument("--report-spec", "--report-doc", dest="report_spec", help="Optional path to 06-report-doc.json")
    parser.add_argument("--quant-out", help="Optional path to 02-quant-outputs.json")
    parser.add_argument("--offline", action="store_true", help="Skip live HTTP reachability check on source URLs")
    args = parser.parse_args()

    errors: list[str] = []
    warnings: list[str] = []

    ledger_path = Path(args.ledger).resolve()
    for p_arg in (args.ledger, args.draft, args.polished, args.report_spec, args.quant_out):
        if p_arg and Path(p_arg).is_file():
            scan_file_for_secrets(Path(p_arg))
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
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

    quant_out = None
    q_cand = Path(args.quant_out) if args.quant_out else (ledger_path.parent / "02-quant-outputs.json")
    if q_cand.is_file():
        quant_out = json.loads(q_cand.read_text(encoding="utf-8"))

    if args.report_spec:
        doc = json.loads(Path(args.report_spec).read_text(encoding="utf-8"))
        for idx, ref in enumerate(doc.get("references", []), 1):
            url_pairs.append((f"REF-{idx}", ref.get("url", "")))
        d_err, d_warn = validate_report_doc(doc, len(ledger.get("sources", [])), quant_out=quant_out)
        errors.extend(d_err)
        warnings.extend(d_warn)

    if not args.offline:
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
    main()
