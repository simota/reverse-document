# Evidence

**Read when:** HARVEST, MAP and RESTORE: what counts as a source, where intent
is found, and how strong a claim may be.

## Where intent survives

Intent was written down at some point, usually next to a change, rarely in a
document. Read in this order; each step is weaker evidence of intent than the
one before, and stronger evidence of behaviour.

| Source | Kind | What it holds |
|---|---|---|
| Requester's words in this conversation | `requester` | Intent stated now, by someone who owns it |
| Issue body and thread | `issue` | The problem, who had it, the acceptance criteria, what was ruled out |
| Pull request description, review comments, review summaries | `pr` | What the change is for, alternatives rejected, constraints a reviewer named |
| Commit message body | `commit` | The reason for a change; a revert's reason is often the only record of why something is *not* done |
| Design docs, ADRs, README, docs folder, changelog | `doc` | Intent as of when they were written; check them against the code |
| Tests: names, fixtures, assertions | `test` | Behaviour someone chose to protect. A test name such as `rejects_orders_over_credit_limit` is the closest thing to a written requirement in many repositories |
| Schema constraints, migrations, validation, explicit error messages | `migration`, `code` | Rules someone enforced on purpose; a migration's comment or message often says why |
| User-visible text: labels, help, emails, error copy | `ui` | What the product promised its users |
| Configuration and defaults | `config` | Limits, switches, environments |
| Code | `code` | What happens. Not, on its own, what was meant |
| Anything else the requester provides (a ticket export, a wiki page) | `external` | Recorded with a note of where it came from |

## Grades

Decide the grade from the strongest source a claim has, then stop. The grade
says how strongly the record supports that the behaviour was intended; it says
nothing about whether the code is correct.

| Grade | When | Tag |
|---|---|---|
| `stated` | A person wrote the intent down: `requester`, `issue`, `pr`, `commit`, `doc` or `external` says it in substance | `[C-NNN]` |
| `pinned` | No written intent, but a test asserts the behaviour | `[C-NNN]` |
| `implemented` | Only the code, schema, configuration or user-visible text shows it | `[C-NNN?]` |
| `inferred` | Concluded from two or more sources that do not say it directly; the reasoning is recorded | `[C-NNN?]` |

Rules that keep the grades honest:

- A commit subject such as "fix order bug" states nothing about intent. A
  commit is a `stated` source only when its message says what should happen
- A comment that restates the next line of code is code, not intent
- A function or variable name suggests intent and proves none: a claim resting
  on names is `inferred`, and the reasoning says so
- A PR description that says "add X" states that X was wanted, not every detail
  of how the diff did it. Details only the diff shows are `implemented`
- An existing document is `stated` for what it says, as of when it was written.
  Check it against the code; where they differ, record a conflict
- Several weak sources do not add up to a strong one. Three call sites that
  enforce a limit are still `implemented`

## Quoting

Every source carries a verbatim `quote` that `scripts/ledger.py check` finds at
its location after collapsing whitespace. Choose the shortest quote that
carries the claim: the sentence in the PR, the assertion line in the test, the
constraint in the migration. Locations:

- `code`, `test`, `config`, `migration`, `doc`, `ui`: `path:line` or
  `path:start-end`. The quote must lie within those lines of the selected
  file. Omitting `side`, or specifying `"side": "target"`, reads
  `meta.revision`. In a change ledger with a pinned `meta.base_revision`,
  `"side": "base"` reads the file at that earlier commit. Use the old path
  and line numbers after a rename or deletion
- `commit`: the SHA (seven or more characters), reachable from the revision;
  the quote is from its message
- `pr`, `issue`: `#N`, harvested into `<out>/evidence/prs/N.json` or
  `issues/N.json` by `scripts/evidence.py`; the quote is from the title, the
  body, a comment, a review or an inline review reply (`reviewComments`)
- `requester`, `external`: the quote as given, and a `note` saying who and where

Only the six file-based kinds accept `side`. The gate checks the text of
each citation against the specified Git object. Reading the surrounding code
and tests establishes whether the quote supports the claimed behaviour. A
single matching line in a base file, for instance, does not prove that an
equivalent implementation disappeared from every path in the target.

A quote is evidence, so never shorten it into something the source does not
say, and never translate it.

## Harvesting

`scripts/evidence.py harvest` writes `evidence/commits.jsonl` (sha, date,
parents, subject, body, files, the `#N` references, the pull request number of
a merge or squash commit, whether it is a revert) and, through the GitHub CLI,
the referenced pull requests and issues with their threads. Useful readings of
the result:

- **First appearance**: `git log --diff-filter=A -- <path>` or `git log -S
  '<literal>'` finds the change that introduced a behaviour; its PR is where the
  intent was argued
- **Reverts and reversals**: a revert subject or a "remove", "stop", "no longer"
  in a message records a decision against something; it belongs in `decisions`
- **Clusters**: the commits of one pull request read together; a feature is
  usually a handful of pull requests plus follow-up fixes, and the follow-ups
  record the edge cases the first version missed
- **Blame**: `git blame -w -C <path>` on a rule's line leads to the commit, and
  from there to its PR

Changed paths retain their UTF-8 names, including whitespace, tabs and
newlines; the JSON escapes are decoded back to the original path. Control
characters in a commit message do not split its record or fields.

Without `gh`, or when the history was squashed or imported, harvest still
writes the commits. Say what was unavailable in `meta.limitations`.

Issue comments, review summaries and inline review comments are fetched across
all REST pages. Inline entries retain their ids, URLs, code locations and reply
ids. Each fetched conversation records `harvestedAt`; this is its collection
time, not a claim that its current text existed at the code revision. A failed
conversation section or diff appears in `evidence/meta.json` under `incomplete`
and prints a warning. Copy those limits into `meta.limitations` before writing.

`--range` accepts `A..B`, resolves both ends to commits and requires B to be
reachable from `--rev`. A ranged harvest records their full IDs as
`range_start` and `range_end` in `evidence/meta.json`. These identify the
history that was collected. Pin `meta.base_revision` and `meta.revision`
in the ledger to identify the two snapshots used for file quotations. When
documenting exactly the harvested change, use the same two commits and
verify that the start is a strict ancestor of the end.

## Mapping the surface

`scripts/inventory.py` scans the tracked files at the revision for routes
(Express-style, Flask/FastAPI decorators, Spring mappings, Go handlers, Rails
routes, Next.js route files), screens (Next.js pages, React and Vue router
entries, Rails views, rendered templates), CLI commands and options (argparse,
Click, Cobra, Commander), environment variables, scheduled jobs (node-cron,
`@Scheduled`, ActiveJob, Sidekiq, Celery tasks), published and consumed
messages (`publish`, `subscribe`, Kafka and Rabbit listeners) and persisted
entities (SQL tables, Prisma, Django and SQLAlchemy models, Rails migrations,
`@Entity` classes). It
skips vendored and test paths and lists the existing documents and the number
of test files.

These are regular expressions, so expect both misses and noise. Remove noise by
marking an item `out_of_scope` with the reason ("test helper", "internal debug
route"); add what the scan cannot see: webhooks, navigation between screens,
feature flags, outbound integrations, and jobs and messages in frameworks the
patterns do not know. The finished inventory is the list of things a reader of the
specification could ask about, and each one is answered by a claim or ruled out.
