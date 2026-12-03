# Reader fixture using the product's own sources

This is a limited, read-only self-specification of reverse-document's generation,
reading, evidence tracing and export flow. It is not synthetic customer data.
The documents contain no invented historical decision, measurement or usage data.

`core.json` and `viewing.json` contain 15 claims and 23 quotes, initially checked
against upstream commit `967e10c979f645260c586c2633e6faf394b5004a`.
`reader_actual.make_actual(out, repo, revision)` supplies the caller's repository
and pinned revision, verifies every quote in that Git tree, then uses the normal
ledger merge operation to write inputs outside the documented checkout.
An exact quote may be relocated only if it occurs uniquely in the same file.
Changed or ambiguous evidence is an error, not an invitation to invent a match.

The caller renders and checks the inputs using the desired generator. In a
before/after comparison, use the same documented revision for both outputs.
All text and source references stay the same; only the generator changes.
Use a checkout containing the pinned commit, including in shallow CI checkouts.

The supplied Markdown exercises long chapters, tables, repeated citations and
a story deck. The model adds the actual report, print edition and summary deck,
with the deck's final link to the report evidence section. A passing ledger gate
does not by itself establish browser, PDF or accessibility correctness.
