# Manuscript-verification ingestion architecture

_Created 2026-06-27. Owner: Vishal Bharti. Scope: how the verification module ingests
real editor/publisher submissions — Word, PDF, LaTeX, JATS-XML, CSV/Excel/SPSS/SAS/Stata,
and figure images (TIFF/PNG/JPEG) — uploaded **together as a bundle**, and how it routes,
parses, OCRs, and verifies the statistics in them._

This document is for developers. It has two parts: **what exists**, and **what is planned and is not
implemented**. A guide for researchers, with the rules of the match and with worked examples, is
[VERIFIER_GUIDE.md](VERIFIER_GUIDE.md).

---

## Part 1: What exists

### 1. The core mental model: an upload does one of two jobs

A submission file is never "just a file." It plays one of two roles, with very different
maturity and requirements:

| Job | Input formats | What we do | Tier |
|---|---|---|---|
| **A. Read the reported statistics** | manuscript: PDF, DOCX, LaTeX, **JATS-XML**, TXT; figure **images** | extract every reported stat (t/F/r/χ²/p…) and check internal consistency (statcheck-style) | **always available, no data needed** |
| **B. Re-run the analysis** | data: CSV, TSV, **XLSX/XLS**, **SPSS/SAS/Stata**, JSON | link each claim to the right columns and re-compute → `VERIFIED` (named "Statistic reproduced") / DISCREPANT / ASSUMPTION_VIOLATED | needs the authors' raw data |

CSV/Excel are **data** (Job B), not manuscript text. A figure image is a **picture of a
result** — its numbers feed Job A via OCR, but it is not raw data. The bundle endpoint
accepts everything at once and routes each file to the correct job automatically.

### 2. Two design principles

1. **Fidelity tiers — always prefer the most structured source.**
   `JATS-XML  >  DOCX (structured)  >  born-digital PDF  >  OCR (images / scanned PDF)`.
   The same statistic is more reliably read from XML than from a scanned figure; the
   pipeline records which tier each file used.

2. **Honesty gate — never a confident-but-wrong verdict.**
   Low extraction coverage or OCR-sourced text must *lower* confidence, never inflate it.
   Claims that cannot be reliably extracted resolve to `UNVERIFIABLE_EXTRACTION`; claims
   with no linkable data resolve to `INSUFFICIENT_DATA` (a first-class, honest outcome —
   most papers land here). No calibrated confidence number is given: `calibrated_confidence` in
   `verdicts.py` is empty.

### 3. Pipeline

```
            ┌─────────────── upload bundle (N files) ───────────────┐
            │   manuscript(s) + supplements + data + figure images   │
            └───────────────────────────┬───────────────────────────┘
                                         ▼
                         classify each file by extension
              (api/v1/_upload_utils.classify_upload → manuscript|data|image|unknown)
                                         ▼
        ┌────────────────────┬───────────────────────┬──────────────────────┐
        ▼ manuscript         ▼ image                  ▼ data                 ▼ unknown
   ManuscriptParser      image_ocr.ocr_image     data_loader.load_dataframe   skipped
   (text layer +         (TIFF/PNG/JPEG →         (CSV/TSV/XLSX via pandas;    (reported,
    DOCX/PDF tables;      tesseract OCR)           SPSS/SAS/Stata/JSON via      not fatal)
    JATS via lxml;                                 DataImportService;
    scanned-PDF → OCR)                             bounded; zip-bomb guard)
        │                    │                        │
        └──── combined manuscript_text ◄─────────────┘   list of DataFrames
                                         ▼
                       verify_manuscript(text, dataframe, linker)
            (extract claims → statcheck consistency + re-run via Guardian/cascade)
              multi-table linker tries the claim against EVERY uploaded table
                                         ▼
                  VerificationProfile (verdict distribution, coverage,
                   n_inconsistent, certify-note) + per-file ingestion report
```

Orchestration code: `core/manuscript/bundle_ingest.py` (Django-free) → `verification_service.run_verification`.
HTTP boundary: `api/v1/verify_views.py: VerifyBundleView` (`POST /api/v1/verify/bundle/`).

### 4. Format support matrix (since 27 June 2026)

| Upload | Role | Handler | Status |
|---|---|---|---|
| `.docx` | manuscript | python-docx — **paragraphs + table cells** | ✅ tables now read (were dropped) |
| `.pdf` (born-digital) | manuscript | pdfplumber→PyPDF2 — text + **reconstructed table cells** | ✅ table cells recovered |
| `.pdf` (scanned/image-only) | manuscript | **OCR fallback** (pdf2image+tesseract) | ✅ if poppler+tesseract present |
| `.tex` / `.latex` / `.txt` | manuscript | LaTeX stripper (math preserved) | ✅ unchanged |
| `.xml` / `.nxml` | manuscript | **JATS via lxml** (highest fidelity, refs excluded) | ✅ now accepted on upload |
| `.csv` `.tsv` `.tab` `.txt` `.dat` | data | pandas (delimiter sniffed) | ✅ |
| `.xlsx` / `.xls` | data | pandas + openpyxl (+ zip-bomb guard) | ✅ |
| `.sav` `.sas7bdat` `.dta` `.json` | data | DataImportService (pyreadstat) | ✅ now reachable from verify |
| `.png .jpg .jpeg .tif .tiff .bmp .gif .webp` | image | **tesseract OCR** | ✅ if tesseract present |
| other | unknown | reported + skipped (never fatal) | ✅ |

### 5. What was implemented on 27 June 2026

- **Parser table extraction** (`core/manuscript/parser.py`): DOCX `doc.tables` cells; PDF
  `page.extract_tables()` with a dedup guard so cleanly-extracted tables aren't double-counted;
  a shared `_tables_to_text` helper that keeps each row on one line so a stat split across
  columns re-forms for the extractor's scoped p-attachment.
- **JATS-on-upload** (`parser.py` + `_upload_utils.MANUSCRIPT_EXT`): `.xml`/`.nxml` route to
  `jats_parser.parse_jats`; magic-byte auto-detection for XML.
- **OCR module** (`core/manuscript/image_ocr.py`): gracefully-optional tesseract OCR for
  figure images and a scanned-PDF fallback; degrades to a warning (never raises) when the
  binaries are absent; `ocr_capabilities()` for health checks.
- **Shared data loader** (`core/manuscript/data_loader.py`): one bounded loader for all
  tabular formats incl. SPSS/SAS/Stata/JSON; reused by both the single-file and bundle
  endpoints (the old `verify_views._load_dataframe` now delegates to it).
- **Bundle ingestion** (`core/manuscript/bundle_ingest.py` + `VerifyBundleView`): the
  `POST /api/v1/verify/bundle/` endpoint accepts many files, classifies+parses+OCRs+loads
  them, builds a multi-table linker, verifies, and returns an `ingestion` report per file.
- **Pinned-requirements fix**: `pdfplumber`/`PyPDF2` were missing from
  `requirements-pinned.txt` (a pinned deploy silently lost ALL PDF support); added, plus the
  optional OCR libs.
- **Tests**: `core/tests/test_ingestion_bundle.py` (13 tests; DOCX/PDF tables, JATS,
  OCR graceful-degrade + recovery, bundle service, and the end-to-end bundle API). Full
  manuscript/verify suite (125 tests on that day) green; flake8 clean.

### 6. API: `POST /api/v1/verify/bundle/`

`multipart/form-data`:
- send every file under the repeated field name **`files`** (other file field names are
  also collected);
- optional `alpha` (default 0.05), `title`.

Response: the paper-level `VerificationProfile` (verdict distribution, verifiability rate,
coverage, `certify_note`) + per-claim verdicts + `run_id`/`report_token`, **plus** an
`ingestion` block:

```json
"ingestion": {
  "n_files": 3, "n_manuscript_files": 1, "n_data_files": 1, "n_image_files": 1,
  "n_unknown": 0, "manuscript_chars": 217, "ocr_used": true,
  "files": [ {"name": "...", "kind": "manuscript", "ok": true, "role": "manuscript_text", "chars": 184, "warnings": []}, ... ],
  "warnings": []
}
```

Each claim has `verdict`, a code, and `verdict_name`, the name that a reader sees. The code `VERIFIED` is
named "Statistic reproduced". The reported test statistic was computed again from the uploaded data and agrees with the report, within its rounding or 2%; this does not say that the analysis was the right one, and the p-value and the effect size are not compared.

What was not computed again is said in `not_computed`, a list: one entry for each case that occurred, with
`case`, `message`, `what_to_do` and the `claims` it holds for. A claim has the code of its case under the same
name. A request that could not be processed is answered with `error` and the last case.

| `case` | What happened | What the user can do |
|---|---|---|
| `no_claim_found` | No statistical claim was found in the text. | Check that the file holds the full text of the results, and that a result stands there with its test statistic, as in t(38) = 2.41, p = 0.021: a p-value without one is not read as a claim. |
| `no_data_matched` | A claim was found, and no uploaded data could be matched to it. | Upload the table that the result was computed from, with one row for each observation and with the columns named as they are in the sentence of the claim. Of a workbook only the first sheet is read. |
| `analysis_not_supported` | The claim is of a kind of analysis that the verifier does not support. | Compute this result again in the software that the authors used: the verifier computes t-tests of two groups, the paired t-test, the Mann-Whitney test, one-way ANOVA, the Kruskal-Wallis test, and Pearson's, Spearman's and Kendall's correlations. |
| `processing_failed` | The processing failed. | Correct what the reason names, and send the files again: a text is read most reliably as .docx or .txt, and a table as .csv. |

Bounds: ≤ 50 files/bundle; per-file ≤ 25 MB (`MAX_FILE_UPLOAD_MB`); tables bounded to
1,000,000 rows × 10,000 cols; `.xlsx` rejected if it decompresses past 200 MB.
Privacy: no external egress — only the uploaded files are read.

### 7. Figures: optical character recognition, and a vision tier that is off unless an operator turns it on

- `core/manuscript/figure_extractor.FigureStatExtractor`: **OCR baseline** (Tesseract, always,
  no egress) + an **opt-in vision tier** for stats OCR can't read. Claims from figures are tagged
  `extraction_method` = `ocr`|`vision` (vs `text`) and treated as lower-confidence.
- **Privacy invariant (enforced + tested):** the vision tier is **double-gated** (`enable_vision`
  AND an injected `vision_fn`) and **OFF by default** — the default ingestion (and the
  `/verify/bundle/` API) is OCR-only and makes **no external network call**. A confidential
  figure never leaves the machine unless an operator explicitly configures a (recommended
  **self-hosted**) provider. To enable: construct `FigureStatExtractor(vision_fn=<provider>,
  enable_vision=True)` and pass it to `ingest_bundle(items, figure_extractor=...)`.

### 8. The limits of what exists

- **The match of a claim to columns** (`claim_data_linker.py`) compares the names of the columns with the
  words of the claim's sentence, and with nothing else. The rules are written out for researchers in
  [VERIFIER_GUIDE.md](VERIFIER_GUIDE.md), section 4. A claim whose match is not certain stays without data
  (`INSUFFICIENT_DATA`, case `no_data_matched`). Among several tables each is tried, and a pointer in the
  sentence ("Supplementary Table S3") chooses the table where it can be resolved.
- **A match is not shown and cannot be corrected.** The answer names the table of a claim
  (`linked_dataset_id`) and not its columns, and the page has no control to confirm or to change a match.
- **PDF with two columns.** The cells of tables are recovered; the statistics of the running text of a
  born-digital two-column PDF can still be scrambled, because the reading order, the hyphenation at the
  ends of lines and the ligatures are not repaired.
- **Ingestion runs in the request.** A bundle is read, parsed and verified in the thread of the request,
  and no worker is used.
- **Routing is by the extension of a file.** The content type and the first bytes of a file are not
  checked, but for XML.
- **Of a workbook only the first sheet is read.**
- **The same statistic can be counted twice** when it stands in the prose and in a table.

### 9. Operations

System binaries for OCR (Python libs alone are insufficient):
- `tesseract` — Debian `apt install tesseract-ocr`; macOS `brew install tesseract`
- `poppler`  — Debian `apt install poppler-utils`; macOS `brew install poppler`
  (only needed for scanned-PDF rasterisation).

If absent, image/scanned-PDF OCR degrades gracefully (a warning in the ingestion report);
born-digital text extraction is unaffected. Check availability via
`core.manuscript.image_ocr.ocr_capabilities()`.

Python deps: `pdfplumber`, `PyPDF2`, `python-docx`, `openpyxl`, `xlrd`, `pandas`, `lxml`,
`pyreadstat`, `Pillow`, `pytesseract`, `pdf2image` (see `backend/requirements.in`;
`backend/requirements.txt` is the lock file compiled from it).

## Part 2: What is planned, and is not implemented

Nothing in this part exists. Each item names the limit of Part 1, section 8, that it would lift.

- **Cross-reference resolution**, beyond what Part 1 describes: mapping every pointer of the author
  ("Supplementary Table S3", "Fig 2", "Additional File 1") to the right artifact and data file across the
  bundle has its own design and work plan in `docs/manuscript_verifier/` (`XREF_RESOLUTION_DESIGN.md`,
  `XREF_RESOLUTION_WORKPLAN.md`, `DECISIONS.md`).
- **A wider match of claims to columns**: fuzzy/data-dictionary matching, units, and coded factors
  (`1=control`).
- **Ambiguous-link review** (plan A3): when a match is not certain, show the candidate columns for an
  editor to confirm, in the place of a claim without data.
- **PDF cleanup**: reading order of two columns, de-hyphenation, ligatures.
- **Async (Celery)**: dispatch large or batched submissions to a worker and return a job id and a webhook.
- **MIME validation**: validation by content type and by the first bytes of a file.
- **Multi-sheet Excel**: a choice of the sheet, and a mapping of the kind "which sheet holds Table 2".
- **Claim de-duplication** at the level of the claim.
- **A calibrated confidence number**, after a study in which humans code the claims twice (κ).
- **Figures**: cross-checking a figure-extracted stat against the text/tables (a figure value that
  contradicts the text is a finding); it needs same-result matching across claims.
