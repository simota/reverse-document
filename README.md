# reverse-document

An agent skill that reconstructs a system's specification at a Git revision:
its purpose, requirements, business rules, data model, interfaces,
non-functional constraints, design decisions and the history of its intent.
It works from what survives: code, tests, schema, commit messages, pull
requests and their review threads, issues, diffs and whatever documents are
left.

It restores intent rather than transcribing code. "`OrderService.place` calls
`validate`" describes the implementation and can be regenerated at any time;
"an order is accepted only while the customer's credit is under the limit"
is the requirement, and the skill shows where someone wrote it down.

> It never invents intent. Every sentence of a restored document carries a tag
> that leads to a quote the gate has checked against its source,
> and to how strong that source is. Where code and recorded intent disagree,
> the specification identifies both. Where evidence runs out, it states the
> limit of what is known.

## What it does

`SCOPE → HARVEST → MAP → RESTORE → RECONCILE → WRITE → CHECK → REVIEW → PDF → HAND OVER`

- **Modes**: `system` (the whole application), `feature` (one capability), or
  `change` (the spec delta a pull request, branch or range should have come with)
- **Harvest** collects commits with their `#N` references and reverts, and,
  through the GitHub CLI, the pull requests and issues they mention with their
  comments, reviews and inline review replies, reading every conversation page
  and recording partial failures (`scripts/evidence.py`)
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
  a gap in the evidence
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
  evidence, and `report.html` puts every document, diagram, evidence limitation and
  source on one self-contained page. Each hand-written paragraph, list item and table row carries
  `[C-012]` (stated or pinned), `[C-012?]` (implemented or inferred),
  `[D-003]` (conflict) or `[G-005]` (gap)
- **Check** is the gate (`scripts/ledger.py check`): each file quote is found
  at its location in the designated revision, every grade is backed by a source of the
  right kind and tagged in the form it requires, no paragraph is untraced,
  every document is written or declared not applicable, every model element is
  tagged and every schema location names its table or column, the inventory is
  not missing what the scan finds, no diagram is drawn
  by hand, and the generated files match their recorded content hashes and the
  current inputs and generator
- **Review** reads the implementation a second time, now against the finished
  specification, through ten lenses (rules, consistency, states, data,
  concurrency, failures, access, interfaces, structure, operation). Each design
  or implementation defect is recorded with a severity, a scenario that shows
  it, its code, what was read to disprove it and the direction of a fix. The
  gate requires every lens and every in-scope surface item to be examined. The
  findings go to `review.html` and `review.md`, never into the specification

## Output

```
<out>/
  report.html             start here: everything on one page, diagrams inline, every tag linked
  print.html              the A4 client edition: cover, contents, page numbers
  specification.pdf       print.html as a PDF to submit, with bookmarks (scripts/pdf.py)
  slides.html, slides.pdf the 16:9 business summary of system behaviour and documented changes
  index.md                documents, counts per grade, tag legend
  spec/<document>.md      the restored documents
  spec/screens.md         screen specification (generated from the model)
  spec/database.md        database design document (generated from the model)
  spec/open-questions.md  discrepancies and limits of the evidence (generated)
  diagrams/*.svg          context, ER, screen transition and state diagrams (generated)
  evidence.md             every claim with its sources and quotes (generated)
  review.html, review.md  design and implementation findings, and what was examined (generated)
  ledger.json             the record everything is checked against
  generated-manifest.json content hashes, input digests and generator digest (generated)
  evidence/               harvested commits, pull requests and issues
```

Documents are written in Japanese or English, following the requester.

For a new change specification, record the full commit IDs of the version
before the change (`meta.base_revision`) and the version being described
(`meta.revision`). The base must be a strict ancestor of the target. A change
to an order limit, for example, can cite the old limit in the base file and
the new limit in the target file, even when their paths and line numbers are
identical. Older change ledgers without a base still use target-only file
citations. See the [change ledger example](skills/reverse-document/reference/ledger-schema.md#citing-a-change).

The specification gives the affected rules, inputs, outputs and
failure cases. Readers can follow their citations in `report.html` to the
underlying code, tests and recorded decisions. Share `specification.pdf` for
the printable edition or `slides.pdf` for the business summary.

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

Write restorations and fragments outside the documented checkout. Output
trees must use ordinary files and directories: existing symbolic links,
multiply linked files and special files are rejected before writing. An
ancestor alias such as macOS's `/tmp` is allowed when its resolved destination
stays outside the checkout. Use a separate output directory for generation;
the read-only gate can also check completed restorations copied into a repository.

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
```

`render` discovers the product's colours, typeface, name and logo from the
recorded Git revision. Inspect `detected_brand` in `generated-manifest.json`
to see which files supplied them. For a checkout containing several products,
select one with the [brand workflow](skills/reverse-document/reference/brand.md).

## Layout

```
skills/reverse-document/
  SKILL.md                 phases, run contract, decisions
  reference/
    evidence.md            where intent survives, grades, quoting, harvesting, the surface
    documents.md           the sixteen documents, diagrams, altitude, how to write a section
    model-schema.md        screens, tables, state machines and actors as data
    brand.md               wearing the product's brand without changing what the colours of evidence mean
    reconcile.md           intent against implementation, accidental behaviour, gaps
    review.md              the second reading: lenses, refutation, findings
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
    review.py              review.html and review.md, and the validation of the review
    slides.py              slides.html, the 16:9 summary deck
    pdf.py                 print.html or slides.html to PDF through headless Chrome
    labels.py              Japanese and English labels
    gitio.py               read-only git access to pinned revisions
    output.py              validate output paths before writing or removing files
tests/                     offline regression tests
```

## Limits

- The gate checks tags on paragraphs, list items and table rows, and resolves
  their quoted sources. Only tags that render as evidence badges count; tag
  examples in code, ordinary links or image labels do not establish a citation.
  It cannot prove that each sentence means what its
  source means, that a grade is honest, or that a document is at the level of
  intent; that is the cold read. Requester and external sources need an
  attribution note and are not independently fetched by the gate
- The gate checks that the review covered every lens and surface item and that each
  finding cites code; it cannot prove that the reading was thorough. No finding
  does not mean no defect. `compare.py` does not compare findings
- Diagrams use a simple layered layout: readable for tens of boxes, crowded for
  hundreds. Split a large system into features (`feature` mode) to keep them legible
- The PDF needs Chrome or Chromium on a POSIX host. Page numbers, the running
  title and the classification use CSS page margin boxes (Chrome 131 or later).
  The contents get page numbers from a second print, read from the first
  print's bookmarks
- Overview claims, features, screen items and changes are split across slides
  by their estimated height. If a slide still overflows, `pdf.py --slides`
  refuses to print and names the slides to split; it does not silently cut
  their content. It also warns about words on the slides, diagrams included, that read as code, a
  setting, a file name or a system part (backend, API, queue, response codes),
  and about a slide whose diagram would print its smallest text below 7pt
- Screen images are not captured by the skill; they come from the running
  application when one can be started
- `schema.py` and `apispec.py` use regular expressions and a small YAML reader
  (no anchors or tags); ORMs and definitions they do not read are entered by hand
- OpenAPI scalar and array request bodies retain an entire-body row and its
  required flag. Boolean schemas in parameters and request bodies retain their
  accept-all or reject-all meaning. Inspect request composition by hand.
  An unresolved request or operation reference can require manual entry for
  the file
- OpenAPI 3 and Swagger 2 response body schemas appear in the API chapter and
  in ledger comparisons, including definitions reached through relative
  response references within the selected Git commit.
  The [response body model](skills/reverse-document/reference/model-schema.md#response-bodies)
  explains how unresolved references are carried into the specification and
  where manual verification is needed
- A foreign key with a single-column unique or primary key is one-to-one.
  Composite uniqueness is kept as a combined constraint. SQL and Prisma
  composite foreign keys keep their column constraints but need their relations
  entered by hand; the extractor warns instead of drawing a partial relation
- `inventory.py` uses regular expressions for common frameworks. Add the routes,
  screens, consumers, jobs and integrations those patterns miss by hand
- Pull request and issue evidence comes from GitHub through `gh` only; other
  trackers are cited as `external` sources with a note. Conversations are snapshots
  at collection time, not historical reconstructions at the code revision;
  record unavailable conversation parts from `evidence/meta.json` in the limitations
- `compare.py` matches model elements by natural keys and reports their changed
  attributes. A renamed key is an addition and a removal; ambiguous duplicate
  keys are errors. Source line numbers and image filenames are not specification
  changes. A missing conflict or question is not assumed to be resolved
- Quotes are matched after collapsing whitespace, case-sensitively, within the
  cited lines; a quote spanning a reformatted region needs its line range widened
- Tracked filenames must be valid UTF-8. An unsupported name stops collection
  before the output is opened, so an existing fragment is preserved

## Develop

```sh
make check    # tests plus skill consistency checks
REVERSE_DOCUMENT_LIVE_CHROME=1 make check    # also print through a real Chrome/Chromium
python3 tests/run.py test_pdf                # one module, class or test while editing
python3 benchmarks/check_loop.py --base main # time make check against another revision
```

The tests run in one process per available CPU; `make check JOBS=1` uses one,
and `python3 -m unittest discover -s tests` runs the same tests without the
runner. The runner keeps bytecode in `__pycache__`, validated by source content.

After updating the generator, run `ledger.py render` again before checking old
outputs. Keep `generated-manifest.json` with the restoration; it detects edits
to generated Markdown, SVG and HTML as well as stale inputs.
