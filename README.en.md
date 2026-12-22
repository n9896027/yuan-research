# Yuan-Research

[中文](README.md) · [Install](#install) · [Pipeline](#deterministic-cli-pipeline) · [Verify](#verification) · [Security](SECURITY.md) · [Skill Entry](skills/yuan-research/SKILL.md)

A forensics-grade deep research, deterministic business/financial modeling, and publication-grade PDF/HTML report compiler skill for Claude Code, Codex, Cursor, Antigravity, and compatible Agent Skills hosts.

General-purpose AI Deep Research tools excel at broad web summarization, yet frequently fall short on buy-side due diligence and commercial feasibility audits: accepting PR GMV claims at face value, relying on error-prone mental math, emitting prose walls instead of structured charts, and leaking AI template phrasing. `yuan-research` combines progressive domain playbooks with zero-dependency Python 3 standard-library engines to produce verifiable, hyperlinked, print-ready reports (`report.pdf` + self-contained `report.html`).

![Full-Cost Channel Unit Economics Vector Chart Sample](docs/assets/ue-showcase.svg)

## Capabilities and Non-Goals

### Implemented in v1.2.0

- **Seven Hard Gates**: fail-closed secret preflight + untrusted input isolation, 20-second silent scouting before high-leverage intake questions, multi-wave heterogeneous subagent investigation & red-team falsification, zero-mental-math evidence ledger (`02-ledger.json`) + SSRF-safe live URL verification, truth-preserving prose refinement with [`yuan-writing`](https://github.com/n9896027/yuan-writing), three-track visual isolation, and two-pass Pipe-CDP Chromium PDF compilation with page-level visual QA.
- **Six Domain Playbooks (loaded progressively on demand)**:
  - `commercial-forensics-dd`, `market-entry`, `brand-equity`, `financial-modeling`, `consulting-strategy`, and `tech-architecture`.
- **Zero-Dependency Deterministic Tooling (Python 3.9+ stdlib)**:
  - [`quant_engine.py`](skills/yuan-research/scripts/quant_engine.py): 11 deterministic operators (`multi_anchor_triangulation`, `channel_order_ue`, `rolling_pnl_tranche`, `market_sizing`, `unit_economics`, `dcf_sensitivity`, `odi_opportunity`, `brand_cep_metrics`, `correspondence_ca`, `voc_corpus_coding`, `cagr`);
  - [`render_charts.py`](skills/yuan-research/scripts/render_charts.py): 14 pure-vector SVG chart types with Heckbert Nice-Number ticks, bar/line collision repulsion, zero-side suppression, 14-candidate scatter label repulsion, and multi-row legend wrapping;
  - [`validate_ledger.py`](skills/yuan-research/scripts/validate_ledger.py): single-ledger schema & source-tier validation, concurrent live URL check (`--offline` supported), SSRF private-IP blocking, prompt-metadata leak blocking, heuristic CA/CEP disclosure checks, and strict numeric/citation zero-drift verification;
  - [`assemble_html.py`](skills/yuan-research/scripts/assemble_html.py) + [`build_and_verify_pdf.mjs`](skills/yuan-research/scripts/build_and_verify_pdf.mjs): 3 master layouts (`a4-bento-dense`, `a4-editorial`, `16x9-consulting`) and 6 publication color themes.

### Quality and blind review

Use a ten-point scale with exactly one decimal place, such as `8.5 / 10`. Optional ledger and report fields `quality_score`, `blind_review_score` and `review_score` accept strings from `0.0 / 10` through `10.0 / 10`. Omit unrated fields. Explain deductions with evidence. Source tiers, ODI opportunity values and financial ratios retain their own units.

Run `python3 skills/yuan-research/scripts/validate_ledger.py --prompt prompt.txt` before sharing a prompt. Use `--offline` for ledger checks without DNS or HTTP. See [security boundaries](SECURITY.md).

### Non-Goals

- **Not licensed audit, legal counsel, or investment advice**: physical-anchor revenue triangulations and simulated P&Ls do not replace statutory tax filings, registry extracts, or accredited lab testing.
- **Never disguises heuristic coding as random-sample surveys**: `correspondence_ca` and `brand_cep_metrics` explicitly track `data_provenance` (`empirical_voc_corpus` vs `heuristic_proxy`) and require transparent disclosure whenever qualitative coding is used.
- **Never bypasses paywalls, CAPTCHAs, or access controls**: unverified or proprietary metrics are explicitly isolated in the report's data-gap section and DD checklist.

## Install

### Skills CLI (Claude Code, Codex, Cursor, Antigravity, etc.)

```bash
npx skills add n9896027/yuan-research -g
```

### Claude Code Plugin

```text
/plugin marketplace add n9896027/yuan-research
/plugin install yuan-research@yuan-research
```

### Manual Copy

```bash
git clone https://github.com/n9896027/yuan-research.git
cp -R yuan-research/skills/yuan-research "${CODEX_HOME:-$HOME/.codex}/skills/"
```

## Deterministic CLI Pipeline

```bash
SKILL_DIR="skills/yuan-research"
python3 "$SKILL_DIR/scripts/init_workspace.py" --dir ./my-report --title "Target Due Diligence" --layout a4-bento-dense --theme botanical-emerald
python3 "$SKILL_DIR/scripts/quant_engine.py" --input ./my-report/01-quant-inputs.json --out ./my-report/02-quant-outputs.json
python3 "$SKILL_DIR/scripts/render_charts.py" --spec ./my-report/03-charts-spec.json --theme botanical-emerald --out-dir ./my-report/assets/charts
python3 "$SKILL_DIR/scripts/validate_ledger.py" --ledger ./my-report/02-ledger.json --draft ./my-report/04-draft.md --polished ./my-report/05-polished.md --report-spec ./my-report/06-report-doc.json
node "$SKILL_DIR/scripts/build_and_verify_pdf.mjs" --doc ./my-report/06-report-doc.json --out-dir ./my-report/dist
```

## Verification

Requires Python 3.9+ standard library only (runs offline):

```bash
python3 -W error -m unittest discover -s tests -v
python3 -W error scripts/check_repository.py
python3 -W error skills/yuan-research/evals/run_self_test.py
```

## Privacy and License

- Zero telemetry. Scripts operate strictly on explicit local files; live URL checks in `validate_ledger.py` are read-only, SSRF-guarded, and skipped with `--offline`.
- Released under the [MIT License](LICENSE). See [SECURITY.md](SECURITY.md) and [CHANGELOG.md](CHANGELOG.md).
