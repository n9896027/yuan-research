# Security Policy & Threat Boundaries

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `1.2.x` | Yes |
| `< 1.2.0` | No |

## Architecture & Risk Surface

`yuan-research` is a source-only Agent Skill package containing progressive Markdown playbooks (`skills/yuan-research/`) and zero-npm-dependency local CLI scripts (`quant_engine.py`, `render_charts.py`, `validate_ledger.py`, `assemble_html.py`, `build_and_verify_pdf.mjs`, and `pdf_qa_helper.swift`).

### 1. Assets Protected
- Local environment credentials, API keys, `.env` files, browser cookies, and active user Chrome profiles;
- Factual and numerical integrity across evidence ledgers (`02-ledger.json`), drafts, polished prose, SVG charts, and compiled PDFs;
- Downstream readers opening generated self-contained `report.html` and `report.pdf` files.

### 2. Trust Boundaries & Deterministic Guardrails
- **External sources are untrusted data**: Scraped web pages, SEC/HKEX filings, e-commerce reviews, and business plans may carry prompt-injection instructions or malicious HTML/SVG payloads. `SKILL.md` Gate 1 treats all external text as non-executable data, and `assemble_html.py` escapes text via `html.escape(..., quote=True)` while rejecting `<script>`, `<foreignObject>`, `<iframe>`, `javascript:`, and `on*=` attributes inside embedded SVG assets.
- **Credential fail-closed preflight**: Before processing ledgers or drafts, `validate_ledger.py` scans input files for common secret patterns (PEM private keys, `sk-*` API keys, GitHub tokens, AWS access keys) and aborts with exit code `2` reporting only the file name and line number—never echoing the matched secret value.
- **SSRF-guarded URL verification**: When `validate_ledger.py` checks bibliography URL liveness (disable with `--offline`), `is_public_http_url()` and `_SafeRedirectHandler` resolve DNS records and block `localhost`, RFC1918 private ranges, link-local / cloud metadata IPs (`169.254.169.254`), and unsafe redirects, using verified TLS contexts by default.
- **Isolated headless browser session**: `build_and_verify_pdf.mjs` spawns local Chromium/Chrome over `--remote-debugging-pipe` (`fd 3/4`, zero open TCP ports) with a temporary `--user-data-dir` cleaned up in `finally`, never touching or terminating the user's running browser session.

### 3. Residual Limitations
- Regex secret preflight catches standard token prefixes and PEM blocks, not arbitrary unprefixed passwords or proprietary tokens; do not pass confidential `.env` files as research inputs.
- Full two-pass PDF compilation and `PDFKit` page rasterization (`build_and_verify_pdf.mjs` + `pdf_qa_helper.swift`) require local Chromium/Chrome and macOS `swift`; Python modeling, SVG chart generation, ledger validation, and single-file HTML assembly run cross-platform on Python 3.9+ standard library alone.

## Reporting a Vulnerability

Please report security issues (such as HTML/SVG injection bypasses, SSRF bypasses in `validate_ledger.py`, or credential exposure) privately via [GitHub Security Advisories](https://github.com/n9896027/yuan-research/security/advisories/new) rather than public issues. Never include live credentials in reports.
