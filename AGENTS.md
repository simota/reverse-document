# AGENTS.md

Agent skill `reverse-document`: `skills/reverse-document/SKILL.md` (what it does), `scripts/` (the tools), `reference/` (read by section).

- `make check` before reporting done (it runs the tests).
- Change ledgers with a pinned base read historical citations through a separate base tree. Keep the documented checkout read-only. `tests/test_constraints.py` holds the script import rules (standard library only; only `gitio`, `output`, `evidence` and `pdf` start processes).
- `scripts/ledger.py` owns the format. A change to a grade, a source kind, a tag form or a document name touches `ledger.py`, `reference/ledger-schema.md`, `reference/evidence.md` or `reference/documents.md`, and `tests/` together; `tests/test_docs.py` compares the document list in `reference/documents.md` with `ledger.DOCS`.
- Paths in the skill's own docs are relative to the skill directory.
- Labels: `scripts/labels.py` (`TEXT`, `TITLES`).
- The model (`scripts/model.py`, `reference/model-schema.md`) feeds `scripts/generated.py` (screens and database documents, diagram set), `scripts/diagrams.py` (SVG, no script, text escaped) and `scripts/report.py` (report.html, no script, nothing loaded from the network). Look at the rendered SVGs, `report.html` and the PDF's pages after changing layout or CSS; the tests check structure, not appearance. `scripts/pdf.py` needs Chrome; most tests use a fake browser, and the tests that print with a real one run only with `REVERSE_DOCUMENT_LIVE_CHROME=1` (run them after changing `pdf.py` or the print CSS).
- `tests/fixture.py` builds a throwaway repository and a valid restoration of it; the failing cases in `tests/test_ledger.py` each break one rule of it.
