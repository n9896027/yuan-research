#!/usr/bin/env python3
"""
check_repository.py — Repository-wide integrity, version sync, CI hardening, XSS/SSRF guard,
and local-path privacy verifier for yuan-research.
Zero external dependencies (Python 3 standard library only).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_ROOT = ROOT / "skills" / "yuan-research"

EXPECTED_TOP_FILES = [
    "README.md",
    "README.en.md",
    "LICENSE",
    "SECURITY.md",
    "CHANGELOG.md",
    ".gitignore",
    ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
    ".codex-plugin/plugin.json",
    ".github/dependabot.yml",
    ".github/workflows/verify.yml",
    "skills/yuan-research/SKILL.md",
    "skills/yuan-research/LICENSE",
    "skills/yuan-research/evals/run_self_test.py",
]

MD_LINK_RE = re.compile(r"\]\((?!https?://|mailto:|#)([^)#\s]+)(?:#[^)\s]*)?\)")
USES_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)", re.MULTILINE)
PINNED_SHA_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}$")
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
from preflight import PRIVATE_PATH_RE
from review_scores import invalid_review


def source_files():
    """Inspect tracked package files, never ignored workspace inputs or symlink targets."""
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8")
    for rel in paths.split("\0"):
        path = ROOT / rel
        if rel and not path.name.startswith(".env") and not path.is_symlink() and path.is_file():
            yield path


def check_files_and_links() -> list[str]:
    errs: list[str] = []
    for rel in EXPECTED_TOP_FILES:
        if not (ROOT / rel).exists():
            errs.append(f"Missing required file: {rel}")

    for md in source_files():
        if md.suffix != ".md":
            continue
        txt = md.read_text(encoding="utf-8")
        txt_no_code = re.sub(r"(?ms)^[ \t]*`{3,}.*?^[ \t]*`{3,}", "", txt)
        for m in MD_LINK_RE.finditer(txt_no_code):
            target = (md.parent / m.group(1)).resolve()
            if not target.exists():
                errs.append(f"Broken relative link in {md.relative_to(ROOT)}: {m.group(1)}")
    return errs


def check_version_consistency() -> list[str]:
    errs: list[str] = []
    skill_txt = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(r'^\s*version:\s*"([^"]+)"', skill_txt, re.MULTILINE)
    if not m:
        return ["Cannot parse version from skills/yuan-research/SKILL.md"]
    ver = m.group(1)

    c_plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    c_market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    x_plugin = json.loads((ROOT / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")

    if c_plugin.get("version") != ver:
        errs.append(f".claude-plugin/plugin.json version {c_plugin.get('version')} != {ver}")
    if c_market.get("plugins", [{}])[0].get("version") != ver:
        errs.append(f".claude-plugin/marketplace.json plugin version != {ver}")
    if x_plugin.get("version") != ver:
        errs.append(f".codex-plugin/plugin.json version {x_plugin.get('version')} != {ver}")
    if f"## [{ver}]" not in changelog:
        errs.append(f"CHANGELOG.md missing section for [{ver}]")
    return errs


def check_workflow_hardening_and_privacy() -> list[str]:
    errs: list[str] = []
    wf = (ROOT / ".github/workflows/verify.yml").read_text(encoding="utf-8")
    if "permissions:\n  contents: read" not in wf:
        errs.append("verify.yml must declare minimal top-level 'permissions: contents: read'")
    if "persist-credentials: false" not in wf:
        errs.append("verify.yml checkout must set 'persist-credentials: false'")
    for m in USES_RE.finditer(wf):
        ref = m.group(1)
        if not PINNED_SHA_RE.match(ref):
            errs.append(f"Unpinned GitHub Action reference in verify.yml: {ref}")

    for path in source_files():
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if "tests" not in path.parts and path.suffix in {".md", ".css", ".yaml", ".json", ".svg", ".py", ".mjs"} and invalid_review(content):
            errs.append(f"Nonstandard review score in {path.relative_to(ROOT)}")
        pm = PRIVATE_PATH_RE.search(content)
        if pm:
            errs.append(f"Private machine path leaked in {path.relative_to(ROOT)}")
    return errs


def check_xss_and_svg_sanitization() -> list[str]:
    assemble_py = SKILL_ROOT / "scripts" / "assemble_html.py"
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        doc_p = tmp / "06-report-doc.json"
        out_p = tmp / "out.html"
        xss = "<script>alert('xss')</script>"
        doc = {
            "meta": {
                "title": f"测试标题 {xss}",
                "layout": "a4-bento-dense",
                "theme": "botanical-emerald",
                "date": "2026-11-30",
            },
            "sections": [
                {
                    "id": "sec-01",
                    "kicker": "XSS CHECK",
                    "action_title": f"结论标题测试 {xss} 零注入验证",
                    "blocks": [{"type": "prose", "paragraphs": [f"正文段落 {xss}"]}],
                }
            ],
        }
        doc_p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(assemble_py), "--doc", str(doc_p), "--out", str(out_p)], capture_output=True, text=True)
        if proc.returncode != 0:
            return [f"assemble_html.py failed during XSS check: {proc.stderr}"]
        if xss in out_p.read_text(encoding="utf-8"):
            return ["CRITICAL: Unescaped <script> tag in assembled HTML output!"]

        # Verify malicious SVG is blocked
        bad_svg = tmp / "evil.svg"
        bad_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', encoding="utf-8")
        doc["sections"][0]["blocks"].append({"type": "chart", "svg_path": "evil.svg"})
        doc_p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        proc2 = subprocess.run([sys.executable, str(assemble_py), "--doc", str(doc_p), "--out", str(out_p)], capture_output=True, text=True)
        if proc2.returncode == 0:
            return ["CRITICAL: assemble_html.py failed to block inline <script> inside SVG asset!"]
    return []


def main() -> int:
    loader = unittest.TestLoader()
    discovered = loader.discover(str(ROOT / "tests")).countTestCases()
    if not discovered or loader.errors:
        print("Repository check failed: empty or broken unittest discovery", file=sys.stderr)
        return 1
    print(f"  [OK] Discovered {discovered} unittest cases (execution reported separately)")
    errors = (
        check_files_and_links()
        + check_version_consistency()
        + check_workflow_hardening_and_privacy()
        + check_xss_and_svg_sanitization()
    )
    if errors:
        print("=== Repository Check FAILED ===")
        for e in errors:
            print(f"  [FAIL] {e}")
        return 1
    print("=== Repository Check PASSED ===")
    print("  [OK] Top-level structure, relative Markdown links, and plugin manifests verified")
    print("  [OK] GitHub Actions least-privilege & 40-char SHA pinning verified")
    print("  [OK] Tracked paths, review formats and HTML/SVG guards verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
