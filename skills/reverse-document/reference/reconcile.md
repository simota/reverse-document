# Reconciling intent and implementation

**Read when:** RECONCILE, and whenever a source of intent and the code seem to
disagree, or a behaviour may be accidental.

The specification describes observable behaviour at the documented revision.
Tests and recorded decisions establish which expectations were asserted or
stated. Retain the sources for both sides wherever they disagree.

## Comparing

For every `stated` and `pinned` claim, find the code that carries it at the
revision and read it: does it do what the claim says, on every path the claim
covers? Check at least:

- The boundaries the claim names: limits, inclusive or exclusive, rounding, time zone
- Every entry point that reaches the behaviour (two endpoints, a job and an
  import may each enforce the rule differently, or one may skip it)
- The failure path: what happens when the rule is broken, and whether the
  error the intent describes is the one returned
- Later commits: a follow-up may have changed the behaviour without updating
  the PR or the document that stated it

Record each disagreement as a conflict: the `intent` sources (what was meant)
and the `actual` sources (what the code does), a one-line `summary` naming
both sides, and a `reading`:

| Reading | When |
|---|---|
| `bug` | The code departs from intent with no record that anyone chose to: no later PR, issue or commit explains it, and a test (if any) asserts the intent |
| `spec-change` | A later change altered the behaviour on purpose (its PR or commit says so) but the earlier record was never updated. The document states the newer intent, cites the later change, and keeps the conflict so the stale record gets fixed |
| `unknown` | The record does not settle it |

State what happens and then the recorded expectation, with the `[D-NNN]`
tag. For example, “Line edits to sent invoices are accepted at this revision.
The original decision specifies a lock on all edits [D-001].” Describe an
inferred cause as a reading. When the reading is `spec-change`, the newer intent is itself a
`stated` claim with the later change as its source.

## Deliberate or accidental

Not every behaviour the code has belongs in a specification. Before recording
an `implemented` claim, ask whether anyone could depend on it:

| Behaviour | Treatment |
|---|---|
| Observable by a caller or user and plausibly relied on: response shape, ordering of a list, an error code, a default | `implemented` claim in `interfaces` or `requirements`, with the code location supporting that behaviour |
| Enforced on purpose but unrecorded: a constraint, a validation with its own message, a guard with a test elsewhere | `implemented` (or `pinned` if a test exists) in `rules` or `data-model` |
| An artefact of how it was built: iteration order of an internal map, a framework default nobody set, a timeout copied from an example | Leave it out. If it affects callers, record it as an `implemented` claim with "not recorded as intended" in its statement and raise a gap |
| Looks wrong: an off-by-one limit, a check on one path but not another | A gap or, if a source states the intent, a conflict. Never a requirement. REVIEW examines it as a possible defect (`reference/review.md`) |

## Gaps

A gap records a limit of the available evidence. Write one when a document's
section needs a fact that is not recorded: a retention
period, the owner of a rule, the reason for a limit, what happens on a failure
the code ignores, who the users are. Record:

- `question`: the internal audit question required by the ledger
- `why`: the consequence of the missing information
- `statement`: the limit as it should appear in the specification, such as
  “The retention period for voided invoices is not recorded.”
- `ask`: optional internal provenance of a known contact role

Prefer a gap to an inference when the answer matters and the evidence is thin.
An `inferred` claim is for conclusions the sources support together; a gap is
for answers they do not hold.

## Existing documents

An existing document is a source, not a draft. For each statement in it:

- The code agrees: cite the document as `doc` (`stated`) and the code or test as
  further sources
- The code disagrees: a conflict, with the document's history (`git log` on the
  file) to decide `bug` or `spec-change`
- The code no longer has the feature at all: a `history` entry for its removal
  when the removal is recorded, otherwise a conflict
- It says something nothing can confirm (a promise about uptime, a business
  reason): keep it as `stated` with the document as source; the reader sees
  where it came from
