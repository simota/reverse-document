# AGENTS.md

Agent skill `reverse-document` (`skills/reverse-document/SKILL.md`): restores
the specification a system should have had from its code, tests, history,
pull requests and issues. The point is intent, not a paraphrase of code:
every sentence is tagged to a quoted source with a grade (`stated`, `pinned`,
`implemented`, `inferred`), and missing or contradicted intent is reported as
a gap or a conflict, never filled in.

- `make check` before reporting done (it runs the tests).
- Scripts are standard library only and read the repository through `scripts/gitio.py` at one revision; nothing writes into the documented checkout.
- `scripts/ledger.py` owns the format. A change to a grade, a source kind, a tag form or a document name touches `ledger.py`, `reference/ledger-schema.md`, `reference/evidence.md` or `reference/documents.md`, and `tests/` together; `tests/test_docs.py` compares the document list in `reference/documents.md` with `ledger.DOCS`.
- Every `reference/*.md` is cited from SKILL.md and opens with a `**Read when:**` line; the tests enforce it. Paths in the skill's own docs are relative to the skill directory.
- Labels live in `scripts/labels.py` (`TEXT`, `TITLES`) and exist in both `ja` and `en`.
- The model (`scripts/model.py`, `reference/model-schema.md`) feeds `scripts/generated.py` (screens and database documents, diagram set), `scripts/diagrams.py` (SVG, no script, text escaped) and `scripts/report.py` (report.html, no script, nothing loaded from the network). Look at the rendered SVGs, `report.html` and the PDF's pages after changing layout or CSS; the tests check structure, not appearance. `scripts/pdf.py` needs Chrome; the tests use a fake browser, and the one test that prints with a real one runs only with `REVERSE_DOCUMENT_LIVE_CHROME=1` (run it after changing `pdf.py` or the print CSS).
- `tests/fixture.py` builds a throwaway repository and a valid restoration of it; the failing cases in `tests/test_ledger.py` each break one rule of it.
