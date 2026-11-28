# Reconciling intent and implementation

**Read when:** RECONCILE, and whenever a source of intent and the code seem to
disagree, or a behaviour may be accidental.

The restored specification states what the system is supposed to do. The code
states what it does. Most of the time they agree; where they do not, the
disagreement is the most valuable thing the restoration finds, and it must
reach a human intact.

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

Never resolve a conflict by writing what the code does. The sentence in the
document states the intent and carries the `[D-NNN]`; the open questions show
both sides. When the reading is `spec-change`, the newer intent is itself a
`stated` claim with the later change as its source.

## Deliberate or accidental

Not every behaviour the code has belongs in a specification. Before recording
an `implemented` claim, ask whether anyone could depend on it:

| Behaviour | Treatment |
|---|---|
| Observable by a caller or user and plausibly relied on: response shape, ordering of a list, an error code, a default | `implemented` claim in `interfaces` or `requirements`; a reader must confirm it |
| Enforced on purpose but unrecorded: a constraint, a validation with its own message, a guard with a test elsewhere | `implemented` (or `pinned` if a test exists) in `rules` or `data-model` |
| An artefact of how it was built: iteration order of an internal map, a framework default nobody set, a timeout copied from an example | Leave it out. If it affects callers, record it as an `implemented` claim with "not recorded as intended" in its statement and raise a gap |
| Looks wrong: an off-by-one limit, a check on one path but not another | A gap or, if a source states the intent, a conflict. Never a requirement |

## Gaps

A gap is a question the specification must answer and no source does. Write
one when a document's section needs a fact that is not recorded: a retention
period, the owner of a rule, the reason for a limit, what happens on a failure
the code ignores, who the users are. Each gap has:

- `question`: the question as the reader would ask it
- `why`: what the reader cannot do without the answer
- `ask`: who can answer, by role ("the product owner of billing", "whoever
  merged #142"), never a guess at a name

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
