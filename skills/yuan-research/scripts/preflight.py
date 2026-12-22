"""Local-only DLP preflight for research inputs and outbound prompt text."""
from __future__ import annotations

import json
import re
import sys
import unicodedata
import urllib.parse
from pathlib import Path

PRIVATE_PATH_RE = re.compile(
    r"(?i)(?:(?<![a-z0-9.])/(?:users|home)/[^/\s\"'<>]+|/root[/]|[a-z]:[/\\]+users[/\\]+[^/\\\s\"'<>]+)"
)
SECRET_PATTERNS = [
    ("PEM_PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----", re.I)),
    ("API_SECRET_KEY", re.compile(r"(?<![a-zA-Z0-9])sk[-_](?:(?:live|test)_)?[A-Za-z0-9_-]{16,}|AIza[\w-]{30,}")),
    ("GITHUB_TOKEN", re.compile(r"(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{16,}")),
    ("SERVICE_TOKEN", re.compile(r"(?:glpat-|xox[baprs]-|hf_|npm_|ya29\.)[A-Za-z0-9._-]{12,}")),
    ("AWS_ACCESS_KEY", re.compile(r"(?:AKIA|ASIA)[0-9A-Z]{16}")),
    ("AUTH_TOKEN", re.compile(r"(?i)(?:bearer|authorization:\s*basic)\s+[a-z0-9+/._=-]{8,}|eyJ[\w-]{6,}\.[\w-]{6,}\.[\w-]+")),
    ("SECRET_ASSIGNMENT", re.compile(
        r"""(?i)(?<![a-z0-9])(?:[a-z0-9_-]*[_-])?(?:api[_-]?key|token|secret|password|passwd|authorization|cookie|private[_-]?key)["']?\s*[:=]\s*\S"""
    )),
    ("ENV_ASSIGNMENT", re.compile(
        r"(?<![a-zA-Z0-9_])(?:export\s+[a-zA-Z_]\w*|"
        r"(?!(?:N|WACC|CAGR|EBIT|EBITDA|FCFF|ROI|ROE|LTV|CAC|TAM|SAM|SOM)\s*=\s*[-+]?\d+(?:\.\d+)?%?(?![a-zA-Z0-9_]))"
        r"[A-Z_][A-Z0-9_]*)\s*=(?!=)\s*\S"
    )),
    ("PRIVATE_PATH", PRIVATE_PATH_RE),
]


def finding(text: str) -> tuple[str, int] | None:
    for idx, line in enumerate(text.splitlines(), 1):
        normalized = unicodedata.normalize("NFKC", urllib.parse.unquote(line))
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(line) or pattern.search(normalized):
                return label, idx
    return None


def _require_clean(text: str) -> None:
    hit = finding(text)
    if hit:
        label, line = hit
        print(f"CRITICAL: {label} at input line {line}", file=sys.stderr)
        sys.exit(2)


def _scan_json(value) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            _require_clean(key + ": " + ("value" if child else ""))
            _scan_json(child)
    elif isinstance(value, list):
        for child in value:
            _scan_json(child)
    elif isinstance(value, str):
        _require_clean(value)


def scan_file_for_secrets(file_path: Path) -> str:
    """Return the exact inspected text. Never print a path or a matched value."""
    if file_path.resolve().name.lower().startswith(".env"):
        print("CRITICAL: ENV_FILE is not a research input", file=sys.stderr)
        sys.exit(2)
    txt = file_path.read_text(encoding="utf-8-sig")
    _require_clean(txt)
    try:
        data = json.loads(txt)
    except json.JSONDecodeError:
        return txt  # plain text, draft or prompt
    _scan_json(data)
    return txt
