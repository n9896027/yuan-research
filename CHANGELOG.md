# Changelog

All notable changes to `yuan-research` are documented in this file.

## [1.2.0] - 2026-11-30

### Added
- **Empirical VoC Corpus Coding (`voc_corpus_coding`)**: Added deterministic JSON/CSV review corpus co-occurrence counting and Jacobi SVD Correspondence Analysis in `quant_engine.py`, plus explicit `data_provenance` (`empirical_voc_corpus` vs `heuristic_proxy`) tracking on CA and CEP jobs.
- **Live URL Reachability & SSRF Guard**: `validate_ledger.py` now concurrently checks cited `http(s)` URLs (`--offline` to skip in air-gapped CI), enforces standard TLS certificate verification, blocks loopback/private/link-local SSRF targets and redirects, and fails closed (`exit 2`) on suspected secret patterns without echoing values.
- **Prompt-Metadata Leak & Inline SVG XSS Guards**: `validate_ledger.py` and `assemble_html.py` block internal image-generation prompt tokens (`Zero Text`, `Monocle Isometric`, `No letters`) from reaching reader captions and reject `<script>` / `on*=` payloads inside embedded SVGs.
- **Native Top-Level PDF Bookmarks & Aspect-Adaptive Split Layout**: Promoted chapter titles to semantic `<h1>` across `a4-bento-dense`, `a4-editorial`, and `16x9-consulting` for flat top-level PDF outlines, and added automatic left-image/right-text pairing (`editorial-media-split`) so square/4:3/16:9 illustrations never leave empty sidebars.

### Fixed
- **Chart Engine Precision (`render_charts.py`)**: Added Heckbert Nice-Number Y-axis tick rounding (`nice_axis_ticks`), secondary line vs bar-top collision repulsion in `combo_bar_line`, zero-side label suppression in `tornado` / `diverging_bar`, 14-position minimum-overlap label repulsion in `quadrant_biplot`, and multi-row bottom legend wrapping in `stacked_100_bar`.
- **Table & Portable Verification Polish**: Prevented single-character CJK unit wraps in numeric cells and added portable `yuan-writing` discovery with a built-in strict numeric/citation zero-drift fallback.

## [1.1.0] - 2026-11-30

### Added
- `commercial-forensics-dd` playbook covering corporate registry piercing, PR narrative drift tables, BOM & regulatory reef audits, and 10-item kill-gate DD checklists.
- `multi_anchor_triangulation`, `channel_order_ue`, and `rolling_pnl_tranche` operators in `quant_engine.py`.
- `a4-bento-dense` 1-chapter-per-page A4 decision board template, `stacked_100_bar` chart renderer, and compact side-by-side chart mode.

## [1.0.0] - 2026-11-30

### Added
- Initial release of `yuan-research` with 5 domain playbooks, 7-job `quant_engine.py`, 12-type pure-vector `render_charts.py`, `validate_ledger.py`, `assemble_html.py`, and zero-npm Pipe-CDP Chromium + macOS PDFKit two-pass PDF compiler (`build_and_verify_pdf.mjs`).
