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
- **Local DLP preflight** checks ledger inputs, drafts, report JSON and explicit or adjacent quant outputs before URL checks. It scans raw and decoded text for common service keys, authentication headers, private keys, environment assignments and private home paths. A match stops the CLI with exit code `2` and a category and line within the inspected text. To inspect an outbound prompt without sending it, run `python3 skills/yuan-research/scripts/validate_ledger.py --prompt prompt.txt`. Repeat `--prompt` for additional files.
- **Citation verification** accepts only HTTP(S) with a valid host and port, without user information. Static checks apply in offline mode and during HTML assembly. Live checks resolve every hop, reject mixed or non-public addresses, connect directly to one validated address and verify TLS against the original hostname. Each chain permits four redirects and seven seconds. Each hop reads at most 64 KiB including headers and buffered data. No body is needed for a status check. Only 2xx verifies reachability. HTTP 401/403/405/429 produce an explicit unverified warning. Other failures block validation.
- **Isolated headless browser session**: `build_and_verify_pdf.mjs` spawns local Chromium/Chrome over `--remote-debugging-pipe` (`fd 3/4`, zero open TCP ports) with a temporary `--user-data-dir` cleaned up in `finally`, never touching or terminating the user's running browser session.

### 3. Residual Limitations
- Offline validation skips DNS and HTTP. A successful status check does not establish the accuracy of a citation. A slow OS resolver may finish in a bounded background thread after a probe timeout.
- Pattern matching may flag benign assignments and miss proprietary or obfuscated secrets. Never provide confidential files. Only supplied prompt files are checked, and this tool does not intercept external clients.
- Full two-pass PDF compilation and `PDFKit` page rasterization (`build_and_verify_pdf.mjs` + `pdf_qa_helper.swift`) require local Chromium/Chrome and macOS `swift`; Python modeling, SVG chart generation, ledger validation, and single-file HTML assembly run cross-platform on Python 3.9+ standard library alone.

## Reporting a Vulnerability

Please report security issues (such as HTML/SVG injection bypasses, SSRF bypasses in `validate_ledger.py`, or credential exposure) privately via [GitHub Security Advisories](https://github.com/n9896027/yuan-research/security/advisories/new) rather than public issues. Never include live credentials in reports.
