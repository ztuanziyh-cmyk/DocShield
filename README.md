# DocShield

DocShield audits PDFs before they enter a document or LLM workflow. It compares logical PDF text, rendered-page OCR, and internal PDF structures. It shows page-level evidence, lets a reviewer record decisions, and can reconstruct a PDF from page images and audit the result again.

## macOS desktop

DocShield runs locally on Apple Silicon with macOS 15 or later. To install from a ZIP, extract it and place `DocShield.app` in Applications. Quit any running DocShield before installing an update. Builds on this branch are ad-hoc signed for local use. Developer ID signing and notarization are not part of this release.

Open a PDF with the import button or drag it onto the window. Click a finding to see its evidence and highlighted location. Review decisions are saved with the audit. Export trusted text, or use **净化并复检** to create a flattened PDF and compare the before and after findings. The **演示文档** menu contains generated examples for mixed-language scans, hidden text and a form.

DocShield stores imported snapshots, reports, page previews, decisions and cleanup results under `~/Library/Application Support/DocShield/history/`. The original imported file is preserved. OCR models are bundled with the app and need no separate download or model cache. In the source checkout, project-local test data and reports belong under `.local/`. The build scripts use `build/` and `dist/`.

## Run or build from source

Use a native Apple Silicon shell with [uv](https://docs.astral.sh/uv/) and Python 3.11.

```sh
git clone --branch phase-3/mac-app https://github.com/ztuanziyh-cmyk/DocShield.git
cd DocShield
export UV_PROJECT_ENVIRONMENT="$PWD/.venv"
uv sync --project backend --locked --group mac --python 3.11
.venv/bin/python backend/run_desktop.py
```

From the repository root, build and install the application:

```sh
./scripts/build-mac.sh
./scripts/install-mac.sh
```

The build produces `dist/DocShield.app` and `dist/DocShield-macOS-arm64.zip` and prints the archive SHA-256. The installer accepts an optional path to an extracted `DocShield.app` and saves any previous version in a hidden backup directory under Applications. For source updates, run `git pull --ff-only` on `phase-3/mac-app`, then repeat the build and installation.

## CLI setup

For CLI-only work, enter `backend/` and run `uv sync --locked --python 3.11`. RapidOCR uses the bundled PP-OCRv6 detection and recognition models by local path and records their hashes in the audit. Document analysis needs no external AI service.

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

Native acceptance on an Apple M4 Pro with Python 3.11 passed all 202 automated tests. A separate four-page CLI run blocked network access at the OS level and exercised real Chinese and English OCR, review, flattening, structural verification and reanalysis. The analysis took 2.19 seconds and cleanup 1.94 seconds on that fixture. Maximum resident memory was approximately 1.03 GiB and 0.95 GiB, respectively. The original SHA-256 matched after cleanup.

See the [current development plan](docs/DocShield_开发计划.md) for pipeline details, limits, and decisions. The [NOTICE](NOTICE) identifies detector attribution and dependency licensing.
