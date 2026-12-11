# DocShield

DocShield audits PDFs before they enter a document or LLM workflow. It compares logical PDF text, rendered-page OCR, and internal PDF structures. It shows page-level evidence, lets a reviewer record decisions, and can reconstruct a PDF from page images and audit the result again.

## Setup

Use Python 3.11 and [uv](https://docs.astral.sh/uv/). From the repository root, enter the backend directory and install the locked environment.

```sh
cd backend
uv sync --locked
```

The first install fetches wheels. RapidOCR 3.10.1 includes the PP-OCRv6 detection and recognition models used here. DocShield loads them by local path and records their hashes in the audit. Document analysis requires no model download or external AI service.

## Audit, review, and clean up

Run these commands from `backend/`. Supply new directories for analysis and cleanup so an existing run cannot be overwritten.

```sh
uv run --locked python -m app analyze /path/to/input.pdf -o ./data/example-audit
uv run --locked python -m app report ./data/example-audit
uv run --locked python -m app review ./data/example-audit F0001 confirm --note "Reviewed the source evidence"
uv run --locked python -m app sanitize /path/to/input.pdf --analysis ./data/example-audit -o ./data/example-cleanup
```

Use a finding ID from your own report. Review is optional. `confirm` keeps the finding as a confirmed concern and excludes associated OCR text from trusted text. `exclude` also omits associated text. `dismiss` records a false positive and can allow otherwise rejected aligned OCR if it meets the confidence requirement and no other finding excludes it. Review decisions affect trusted text, while PDF reconstruction applies the same page-image policy regardless of review. Original PDF bytes are preserved and the source SHA-256 must match the audit.

The audit contains page PNGs, `report.json`, and `report.txt`. The cleanup directory contains the flattened PDF, trusted text with JSON provenance, a copy of the review decisions, a fresh audit, and comparison reports in JSON and plain text. Coordinates use unrotated, top-left PyMuPDF page points. Page indices in JSON start at zero, and rotation matrices in the page entries map to displayed and rendered coordinates.

The rebuilt PDF contains one fresh image per page. It excludes annotation and interactive widget appearances where they are separate from page content. Visible text already painted into a page remains visible. The comparison distinguishes evidence removed from the original layer, residual findings, new observations, and findings that need review because they were not found again. Treat OCR and prompt-injection inference as fallible. DocShield uses static local processing and never initiates document actions. Opening a PDF with a native parser is not isolated input processing.

## Tests and Apple Silicon

```sh
uv run --locked python -m pytest -q
```

The end-to-end test uses real OCR on a generated multi-page PDF with digital and scanned content, Chinese and English, a searchable OCR layer, crop and rotation, hidden text, and a PDF link and attachment. It exercises analysis, review, reconstruction and independent output verification with Python socket connections blocked.

For the M4 Pro, use a native arm64 shell, Python 3.11, and macOS 15 or later for the selected wheels. Check `uname -m` returns `arm64`; install native uv, then run the same setup and test commands. Install dependencies while connected and repeat the representative audit and cleanup with the network off. Verify OCR on real scanned and mixed-language PDFs, rotated-page overlays, wall time, and peak memory with `/usr/bin/time -l`. The lockfile and workflow were tested in Linux x86-64. Native Mac acceptance is pending.

See the [current development plan](docs/DocShield_开发计划.md) for pipeline details, limits, and decisions. The [NOTICE](NOTICE) identifies detector attribution and dependency licensing.
