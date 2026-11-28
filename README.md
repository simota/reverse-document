# reverse-document

An agent skill that restores the specification a system should have shipped
with: its purpose, requirements, business rules, data model, interfaces,
non-functional constraints, design decisions and the history of its intent.
It works from what survives: code, tests, schema, commit messages, pull
requests and their review threads, issues, diffs and whatever documents are
left.

It restores intent rather than transcribing code. "`OrderService.place` calls
`validate`" describes the implementation and can be regenerated at any time;
"an order is accepted only while the customer's credit is under the limit"
is the requirement, and the skill shows where someone wrote it down.

> It never invents intent. Every sentence of a restored document carries a tag
> that leads to a quoted source the gate has found at the documented revision,
> and to how strong that source is. What no source records becomes an open
> question, and where the code contradicts the record of intent, the conflict
> is reported, not smoothed over.

## What it does

`SCOPE → HARVEST → MAP → RESTORE → RECONCILE → WRITE → CHECK → HAND OVER`

- **Modes**: `system` (the whole application), `feature` (one capability), or
  `change` (the spec delta a pull request, branch or range should have come with)
- **Harvest** collects commits with their `#N` references and reverts, and,
  through the GitHub CLI, the pull requests and issues they mention with their
  comments and reviews (`scripts/evidence.py`)
- **Map** lists the surface a reader could ask about: routes, CLI commands and
  options, environment variables, tables and models, from the tracked files at
  the revision (`scripts/inventory.py`). Every item is covered by a claim or
  ruled out with a reason
- **Restore** writes claims into a ledger, each with its sources and a grade:
  `stated` (a person wrote the intent down), `pinned` (a test asserts it),
  `implemented` (only the code shows it) or `inferred` (concluded from several
  sources, with the reasoning)
- **Reconcile** compares each recorded intent with what the code does and
  records every disagreement as a conflict read as `bug`, `spec-change` or
  `unknown`; what a complete specification needs and nobody recorded becomes
  a gap with who can answer it
- **Model** records screens and their items, screen transitions, tables and
  columns (extracted from SQL DDL and Prisma by `scripts/schema.py`), relations,
  state machines and the people and systems around the application, each element
  tagged like a sentence
- **Write** produces up to sixteen documents in `spec/`: nine written by hand
  (`overview`, `glossary`, `requirements`, `rules`, `data-model`, `interfaces`,
  `non-functional`, `decisions`, `history`) and seven generated from the model:
  the feature list with its CRUD, permission and traceability matrices
  (`features`), the screen specification (`screens`), processing flows as
  sequence diagrams (`flows`), the database design document (`database`), the
  API specification (`api`), the event specification (`events`) and the batch
  and job design (`jobs`). The context diagram, ER diagram, screen transition diagram, state and sequence diagrams
  are drawn from the model as SVG, each box and arrow in the style of its
  evidence, and `report.html` puts every document, diagram, open question and
  source on one self-contained page. Each hand-written paragraph, list item and table row carries
  `[C-012]` (stated or pinned), `[C-012?]` (implemented or inferred: confirm
  before relying on it), `[D-003]` (conflict) or `[G-005]` (gap)
- **Check** is the gate (`scripts/ledger.py check`): every quote is found
  at its location at the revision, every grade is backed by a source of the
  right kind and tagged in the form it requires, no paragraph is untraced,
  every document is written or declared not applicable, every model element is
  tagged and every schema location names its table or column, no diagram is drawn
  by hand, and the generated files are current

## Output

```
<out>/
  report.html             start here: everything on one page, diagrams inline, every tag linked
  print.html              the A4 client edition: cover, contents, page numbers
  specification.pdf       print.html as a PDF to submit, with bookmarks (scripts/pdf.py)
  slides.html, slides.pdf the 16:9 summary deck for a client meeting: purpose, features, screens, points to confirm
  index.md                documents, counts per grade, tag legend
  spec/<document>.md      the restored documents
  spec/screens.md         screen specification (generated from the model)
  spec/database.md        database design document (generated from the model)
  spec/open-questions.md  every conflict and gap, with both sides quoted (generated)
  diagrams/*.svg          context, ER, screen transition and state diagrams (generated)
  evidence.md             every claim with its sources and quotes (generated)
  ledger.json             the record everything is checked against
  evidence/               harvested commits, pull requests and issues
```

Documents are written in Japanese or English, following the requester.

## Install

```sh
make link                          # every installed host: Claude Code, Codex, Antigravity
make link AGENT=claude             # one host
make link PROJECT=/path/to/repo    # that project's .claude/skills
make status
make unlink
```

Scripts are standard library only (Python 3.10+) and need `git`. Fetching pull
requests and issues needs the GitHub CLI (`gh`) signed in; without it the
skill works from commits, tests and code, and says so.

## Use

Ask the agent to "restore the spec for this service", "write the design doc
this PR should have had", or "このリポジトリの仕様書を復元して". The scripts
also run on their own:

```sh
S=skills/reverse-document/scripts
python3 $S/evidence.py harvest /tmp/rd --repo ~/src/shop --prs
python3 $S/inventory.py ~/src/shop --out /tmp/rd-inventory.json
python3 $S/schema.py ~/src/shop --out /tmp/rd-schema.json
python3 $S/apispec.py ~/src/shop --out /tmp/rd-api.json
python3 $S/ledger.py merge /tmp/rd/ledger.json /tmp/rd-inventory.json /tmp/rd-schema.json /tmp/rd-api.json
python3 $S/ledger.py render /tmp/rd
python3 $S/ledger.py check /tmp/rd
python3 $S/pdf.py /tmp/rd        # needs Chrome or Chromium; CHROME names the binary
python3 $S/pdf.py /tmp/rd --slides   # the summary deck
python3 $S/compare.py /tmp/rd-v1 /tmp/rd   # what changed since an earlier restoration
python3 $S/brand.py ~/src/shop --out /tmp/rd --fragment /tmp/rd-brand.json   # the product's colours, typeface, logo
```

## Layout

```
skills/reverse-document/
  SKILL.md                 phases, run contract, decisions
  reference/
    evidence.md            where intent survives, grades, quoting, harvesting, the surface
    documents.md           the eleven documents, diagrams, altitude, how to write a section
    model-schema.md        screens, tables, state machines and actors as data
    brand.md               wearing the product's brand without changing what the colours of evidence mean
    reconcile.md           intent against implementation, accidental behaviour, gaps
    ledger-schema.md       the ledger format and what the gate enforces
  scripts/
    evidence.py            harvest commits, pull requests and issues
    inventory.py           candidate surface at the revision
    schema.py              tables, columns and references from SQL, Prisma, Rails, Django, SQLAlchemy, TypeORM
    apispec.py             endpoints from OpenAPI (JSON, YAML), GraphQL and protobuf
    compare.py             the difference between two restorations
    brand.py               the product's name, colours, typeface and logo, and the colour arithmetic
    ledger.py              merge fragments, render generated files, check
    model.py               validation of the model
    generated.py           the screen specification, the DB design document, the diagram set
    diagrams.py            SVG layout of the context, ER, screen, state and sequence diagrams
    report.py              report.html, print.html and the Markdown converter
    slides.py              slides.html, the 16:9 summary deck
    pdf.py                 print.html or slides.html to PDF through headless Chrome
    labels.py              Japanese and English labels
    gitio.py               read-only git access at one revision
tests/                     offline regression tests
```

## Limits

- The gate proves that every sentence is traced to a real, quoted location. It
  cannot prove that the sentence means what the source means, that a grade is
  honest, or that a document is at the level of intent; that is the cold read
- Diagrams use a simple layered layout: readable for tens of boxes, crowded for
  hundreds. Split a large system into features (`feature` mode) to keep them legible
- The PDF needs Chrome or Chromium on a POSIX host. Page numbers, the running
  title and the classification use CSS page margin boxes (Chrome 131 or later).
  The contents get page numbers from a second print, read from the first
  print's bookmarks
- Screen images are not captured by the skill; they come from the running
  application when one can be started
- `schema.py` and `apispec.py` use regular expressions and a small YAML reader
  (no anchors or tags); ORMs and definitions they do not read are entered by hand
- `inventory.py` uses regular expressions for common frameworks. Message
  consumers, jobs, webhooks, screens and unfamiliar frameworks are added by hand
- Pull request and issue evidence comes from GitHub through `gh` only; other
  trackers are cited as `external` sources with a note
- Quotes are matched after collapsing whitespace, case-sensitively, within the
  cited lines; a quote spanning a reformatted region needs its line range widened

## Develop

```sh
make check    # tests plus skill consistency checks
```
