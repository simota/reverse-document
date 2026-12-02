# Ledger schema

**Read when:** writing a fragment, or fixing a `MISS` line from
`scripts/ledger.py check`.

`<out>/ledger.json` holds the whole restoration. Fragments have the same shape
with any subset of the keys; `scripts/ledger.py merge` updates `meta` key by
key, adds or replaces entries by `id`, and removes the ids listed under
`remove`.

Keep generated output and merge destinations outside the documented checkout.
Before writing, the commands reject symbolic links, multiply linked files and
special files in output trees, and unsafe model-derived filenames. Use ordinary
files and directories; aliases above the output root are resolved. These
preflight checks protect existing layouts, not concurrent filesystem changes
by another process. The read-only `check` command can validate a completed
restoration copied into a repository; generation and PDF printing still require
an output directory outside it.

```json
{
  "meta": {
    "repo": "/abs/path/to/checkout",
    "revision": "<40-character commit SHA>",
    "lang": "ja",
    "mode": "system",
    "scope": "the invoicing service",
    "readers": "engineers taking over the service",
    "assessor": "Claude Code (<model>)",
    "documents": ["overview", "glossary", "requirements", "rules", "data-model", "interfaces", "decisions", "history"],
    "not_applicable": {"non-functional": "no source states one and the requester did not ask"},
    "limitations": ["pull requests before 2023 were imported without descriptions"]
  },
  "inventory": [
    {"id": "I-001", "kind": "route", "name": "POST /invoices", "where": "src/routes.ts:14", "out_of_scope": null}
  ],
  "sources": [
    {"id": "S-001", "kind": "pr", "ref": "#142", "quote": "Invoices must not be editable once sent"},
    {"id": "S-002", "kind": "test", "ref": "tests/invoice.test.ts:40-44", "quote": "rejects edits to a sent invoice"},
    {"id": "S-003", "kind": "code", "ref": "src/invoice.ts:88", "quote": "if (invoice.sentAt) throw new Locked()"}
  ],
  "claims": [
    {"id": "C-001", "doc": "rules", "statement": "A sent invoice cannot be edited.", "grade": "stated",
     "sources": ["S-001", "S-002", "S-003"], "covers": ["I-001"]}
  ],
  "conflicts": [
    {"id": "D-001", "summary": "#142 says sent invoices are locked; PATCH /invoices/:id/lines skips the check",
     "intent": ["S-001"], "actual": ["S-009"], "reading": "bug"}
  ],
  "gaps": [
    {"id": "G-001", "doc": "data-model", "question": "How long are voided invoices kept?",
     "statement": "The retention period for voided invoices is not recorded.",
     "why": "the available records do not establish when a voided invoice can be deleted"}
  ]
}
```

## Fields

| Entry | Field | Rule |
|---|---|---|
| `meta` | `repo`, `revision`, `lang`, `mode`, `scope`, `documents` | Required. `revision` is the full SHA the documents describe; `lang` is `ja` or `en`; `mode` is `system`, `feature` or `change` |
| `meta` | `base_revision` | Pin this full commit ID for a new `change` ledger. It must resolve in the checkout and be a strict ancestor of `revision`. Older change ledgers may omit it. |
| `meta` | `not_applicable` | Every document name in `reference/documents.md` is in exactly one of `documents` and `not_applicable`, and each one left out has a reason |
| `meta` | `readers`, `assessor`, `limitations` | Recorded for the handoff; `limitations` lists what was not read or not reachable |
| `meta` | `prepared_for`, `prepared_by`, `issued` | Optional cover metadata. Without an issue date the covers label the render date “Generated on”. |
| `meta` | `title` | Optional name the client uses for the subject. Both PDF covers and the context diagram use it, with `scope` as the fallback. The specification also records the full scope. |
| `meta` | `brand`, `brand_candidates` | Optional, written by `scripts/brand.py`: `primary`, `accent`, `font`, `name` (each `value`, `ref`, `quote`) and `logo` (`ref` in the repository, `path` of its copy under `brand/`) (`reference/brand.md`) |
| `meta` | `document` | Optional document control for the client edition: `version`, `classification` (printed on every page), `history` (`version`, `date`, `author`, `summary`), `approvals` (`role`, `name`; empty rows to sign) |
| `inventory` | `kind`, `name`, `where`, `out_of_scope` | From `scripts/inventory.py`, plus items added by hand. `out_of_scope` is `null` or the reason |
| `sources` | `kind`, `ref`, `quote`, `note`, `side` | `kind` and `ref` per `reference/evidence.md` §Quoting. `note` is required for `requester` and `external`. Only file-based sources accept `side`: `base` reads `base_revision`, `target` (the default) reads `revision`. |
| `claims` | `doc`, `statement`, `grade`, `sources`, `covers`, `reasoning`, `change`, `before` | `doc` is the declared document whose text tags it. `statement` is the claim in plain words, as `evidence.md` will show it. `reasoning` is required for `inferred`. In `change` mode, `change` is `added`, `changed` or `removed`, and `before` (required for the last two) is the behaviour as it was |
| `conflicts` | `summary`, `intent`, `actual`, `reading` | `intent` sources are of a written-intent kind or `test`; `actual` sources are `code`, `config`, `migration` or `ui`. `reading` is `bug`, `spec-change` or `unknown` |
| `gaps` | `doc`, `question`, `why`, `statement`, `ask` | `question` and `why` are required for the audit record. Use the optional `statement` for the declarative description shown to readers. Older ledgers can omit it. `ask` is an optional internal contact role |
| `conflicts`, `gaps` | `audience`, `plain` | Optional legacy metadata. `audience` accepts `client` or `team`. Old review wording in `plain` remains in the ledger; write new conflict summaries as observations about implementation and the recorded expectation |

IDs are `I-`, `S-`, `C-`, `D-` and `G-` followed by three or more digits,
unique per kind. Number in any order; merge sorts them.

## Citing a change

For a PR branch, resolve the target with `git rev-parse --verify 'feature^{commit}'`
and, when the change is measured from its branch point with `main`, resolve
the base with `git merge-base main feature`. Store the full IDs from the
checkout. An example fragment for a change from 30 to 60 days is shown below;
replace the placeholders and sample citations with the actual commits, paths
and quotes.

```json
{
  "meta": {
    "mode": "change",
    "base_revision": "<full SHA before the change>",
    "revision": "<full SHA after the change>"
  },
  "sources": [
    {"id": "S-014", "kind": "config", "side": "base", "ref": "config/returns.yml:7", "quote": "window_days: 30"},
    {"id": "S-015", "kind": "config", "side": "target", "ref": "config/returns.yml:7", "quote": "window_days: 60"}
  ],
  "claims": [
    {"id": "C-009", "doc": "rules", "grade": "implemented", "change": "changed",
     "before": "The configured return window was 30 days.",
     "statement": "The configured return window is 60 days.", "sources": ["S-014", "S-015"]}
  ]
}
```

With `base_revision` set, each marked claim needs citations in its own
`sources` list for the sides below. A file citation can be `code`, `test`,
`config`, `migration`, `doc` or `ui`.

| Change | Previous behaviour in `before` | Required file citations |
|---|---|---|
| `added` | Optional | Target |
| `changed` | Required | Base and target |
| `removed` | Required | Base |

For a removal, use the base to quote the earlier path even if it no longer
exists at the target. Inspect the target and the diff to substantiate what
disappeared. For claims about current behaviour, only sources other than
base-file citations count toward the evidence grade. For instance, the base
test alone cannot establish that the target behaviour is pinned by a test.
A conflict's `actual` citations must include target implementation evidence.
PRs, issues and commits can additionally explain intent. An
older ledger without a base continues to check its file quotes against the
target. When introducing a base to that ledger, verify the old snapshot and
update the citations of all marked claims before running `check`.

## What check enforces

`scripts/ledger.py check <out>` prints one `MISS` line per problem and exits 1
if there is any:

- The revision exists in the checkout (`--repo` overrides `meta.repo`)
- The document declarations are complete and each declared `spec/<name>.md` exists; no undeclared document is in `spec/`
- Every file citation resolves at its selected revision and its quote is found there (whitespace collapsed); a pull request or issue was harvested. With a pinned base, the change citations above are checked for each marked claim
- Every claim's grade is backed by a source of the right kind: `stated` by written intent, `pinned` by a test, `implemented` by code, configuration, migration or UI text, `inferred` by two distinct source ids and its reasoning
- Every source is cited; every inventory item is covered by a claim or marked out of scope
- Every claim is tagged in its own document, in the form its grade requires (`[C-NNN]` or `[C-NNN?]`); every conflict and gap is tagged in some document; every tag names an entry in the ledger
- Only tags rendered as evidence badges count. The replaced document title, code spans and fences, hidden comment lines, ordinary links and image labels or targets do not cite a claim; plain tags and tags inside bold text do
- No word in the prose of a hand-written document reads as code (a camelCase or snake_case word, `name()`, `a.b(`) outside backticks
- Every paragraph, list item and table body row of a hand-written document carries a tag, unless the line before it is `<!-- context -->` or it is only a link to a generated diagram (whose elements carry their own tags). Headings, fenced blocks and table header rows are exempt; a `mermaid`, `plantuml` or `dot` fence is refused, and a linked `diagrams/*.svg` must be one the model draws
- Every element of the model is tagged and its schema locations name what they define (`reference/model-schema.md`)
- All generated documents, diagrams and HTML match the content hashes in `generated-manifest.json`. The manifest also records the ledger, hand-written documents, nested screen/brand assets and generator digests; any edit or generator update requires a new render
- `meta.brand`, when present: every value's line names it, and the logo copy matches the repository's file
- `report.html` and `print.html` carry no local path: not the checkout, the output folder, the home directory or a `file://` link
- `specification.pdf` and `slides.pdf`, when present, were printed from their current HTML (their digests are in the corresponding `.pdf.json` file)
- Images and logos stay under `screens/` and `brand/`, including after resolving symlinks; path traversal is rejected before their bytes are embedded

The gate checks traceability at the paragraph, list-item and table-row level.
It cannot check that every sentence says what its source means, that a grade
is honest, or that the altitude is right; the cold read in CHECK does.
Requester and external evidence requires an attribution note; the gate does
not independently retrieve it. Content hashes detect accidental edits to
generated files, not a deliberate rewrite of the ledger and its manifest.

## Correcting

Fix a source, claim, conflict or gap by merging a fragment with the same `id`
(the entry is replaced whole). Drop one with `{"remove": ["C-014"]}`. After any
merge or generator update, run `scripts/ledger.py render <out>` again. Keep
`generated-manifest.json` with the output; a missing manifest, changed generated
content or stale inputs causes the gate to fail.
