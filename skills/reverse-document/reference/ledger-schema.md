# Ledger schema

**Read when:** writing a fragment, or fixing a `MISS` line from
`scripts/ledger.py check`.

`<out>/ledger.json` holds the whole restoration. Fragments have the same shape
with any subset of the keys; `scripts/ledger.py merge` updates `meta` key by
key, adds or replaces entries by `id`, and removes the ids listed under
`remove`.

Keep output and merge destinations outside the documented checkout, as
ordinary files and directories; the commands refuse links and special files.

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
    "not_applicable": {"non-functional": "no source states one and the requester did not ask",
      "features": "not requested", "screens": "no screens", "flows": "not requested", "database": "not requested",
      "api": "not requested", "events": "no events", "jobs": "no jobs"},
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
  ],
  "reviews": [],
  "findings": []
}
```

## Fields

| Entry | Field | Rule |
|---|---|---|
| `meta` | `repo`, `revision`, `lang`, `mode`, `scope`, `documents` | Required. `revision` is the full SHA the documents describe; `lang` is `ja` or `en`; `mode` is `system`, `feature` or `change` |
| `meta` | `base_revision` | Pin this full commit ID for a new `change` ledger. It must resolve in the checkout and be a strict ancestor of `revision`. Older change ledgers may omit it. |
| `meta` | `not_applicable` | Every document name in `reference/documents.md` is in exactly one of `documents` and `not_applicable`, and each one left out has a reason |
| `meta` | `readers`, `assessor`, `limitations` | Recorded for the handoff; `limitations` lists what was not read or not reachable |
| `meta` | `inventory_paths` | Written by `scripts/inventory.py`: the `--path` prefixes it scanned, empty for the whole tree. `check` repeats the scan within them (`reference/evidence.md` §Mapping the surface) |
| `meta` | `prepared_for`, `prepared_by`, `issued` | Optional cover metadata. Without an issue date the covers label the render date “Generated on”. |
| `meta` | `title` | Optional name the client uses for the subject. Both PDF covers and the context diagram use it, with `scope` as the fallback. The specification also records the full scope. |
| `meta` | `brand`, `brand_candidates` | Optional, written by `scripts/brand.py`: `primary`, `accent`, `font`, `name` (each `value`, `ref`, `quote`) and `logo` (`ref` in the repository, `path` of its copy under `brand/`) (`reference/brand.md`) |
| `meta` | `document` | Optional document control for the client edition: `version`, `classification` (printed on every page), `history` (`version`, `date`, `author`, `summary`), `approvals` (`role`, `name`; empty rows to sign) |
| `meta` | `review_skipped` | The reason the implementation review was left out, only when the requester asked for the specification alone. Not allowed beside `reviews` or `findings` |
| `inventory` | `kind`, `name`, `where`, `out_of_scope` | From `scripts/inventory.py`, plus items added by hand. `out_of_scope` is `null` or the reason |
| `sources` | `kind`, `ref`, `quote`, `note`, `side` | `kind` and `ref` per `reference/evidence.md` §Quoting. `note` is required for `requester` and `external`. Only file-based sources accept `side`: `base` reads `base_revision`, `target` (the default) reads `revision`. |
| `claims` | `doc`, `statement`, `grade`, `sources`, `covers`, `reasoning`, `change`, `before` | `doc` is the declared document whose text tags it. `statement` is the claim in plain words, as `evidence.md` will show it. `reasoning` is required for `inferred`. In `change` mode, `change` is `added`, `changed` or `removed`, and `before` (required for the last two) is the behaviour as it was |
| `conflicts` | `summary`, `intent`, `actual`, `reading` | `intent` sources are of a written-intent kind or `test`; `actual` sources are `code`, `config`, `migration` or `ui`. `reading` is `bug`, `spec-change` or `unknown` |
| `gaps` | `doc`, `question`, `why`, `statement`, `ask` | `question` and `why` are required for the audit record. Use the optional `statement` for the declarative description shown to readers. Older ledgers can omit it. `ask` is an optional internal contact role |
| `conflicts`, `gaps` | `audience`, `plain` | Optional legacy metadata. `audience` accepts `client` or `team`. Old review wording in `plain` remains in the ledger; write new conflict summaries as observations about implementation and the recorded expectation |
| `reviews` | `lens`, `examined`, `covers` | One pass of the implementation review (`reference/review.md`) |
| `findings` | `title`, `kind`, `lens`, `severity`, `confidence`, `problem`, `scenario`, `impact`, `refutation`, `proposal`, `open`, `concerns`, `sources` | One defect of the design or implementation (`reference/review.md` §A finding) |

IDs are `I-`, `S-`, `C-`, `D-`, `G-`, `L-` (`reviews`) and `R-` (`findings`) followed by three or more digits,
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

## What check cannot see

`scripts/ledger.py check <out>` prints one `MISS` line per problem and exits 1
if there is any. It checks traceability at
the paragraph, list-item and table-row level. It cannot check that a sentence
says what its source means, that a grade is honest, or that the altitude is
right; the cold read in CHECK does. Requester and external evidence needs an
attribution note the gate cannot retrieve. Content hashes detect accidental
edits to generated files, not a deliberate rewrite of the ledger and manifest.

## Correcting

Fix a source, claim, conflict or gap by merging a fragment with the same `id`
(the entry is replaced whole). Drop one with `{"remove": ["C-014"]}`. After any
merge or generator update, run `scripts/ledger.py render <out>` again. Keep
`generated-manifest.json` with the output; a missing manifest, changed generated
content or stale inputs causes the gate to fail.
