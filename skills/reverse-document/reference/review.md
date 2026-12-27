# Reviewing the implementation against the restored specification

**Read when:** REVIEW: the documents are written and the gate leaves only the
two PDFs, and the code is read a second time to find what is wrong with the
design and the implementation.

RESTORE read the code to learn what it does. This pass starts from the finished
specification and asks where the code cannot keep it. The result is
`review.md` and `review.html`, generated from `reviews` and `findings` in the
ledger. The specification, its PDFs and the deck stay descriptive: a finding
never appears in them.

## Order of work

1. **Start from the documents, not from memory.** Take each rule, requirement,
   state machine, table, endpoint, event and job in turn and open the code that
   carries it at the revision again, following every caller and every write
   path. A subagent that did not write the documents may do this reading where
   the host has one; give it the output directory and this file
2. **Apply every lens below to the whole in-scope surface.** Record each pass
   in `reviews`, with the inventory items it read in `covers`. A lens with
   nothing to apply to (no concurrency, no stored data) is recorded with the
   evidence for that in `examined`
3. **Correct the specification first.** Where the second reading shows that a
   claim, model element or conflict is wrong, merge its correction and edit the
   document. An error of the restoration is not a finding
4. **Try to disprove each candidate.** Look for the guard elsewhere: the
   caller, middleware, a schema constraint, the framework's documented default,
   a test, a commit or PR that chose it. Drop what is disproved. Record in
   `refutation` what was read and why the defect stands
5. **Take up every conflict read as `bug`** in a finding, or change its
   `reading` when the second look shows otherwise
6. **Repeat for what the findings point to**: the sibling endpoint, the same
   pattern in another module, the other writers of the same table. Stop when a
   full pass over the lenses adds no finding
7. Merge, `render`, `check`, and read `review.html` as the team that must act
   on it

The checkout stays read-only: propose the direction of a fix, never apply it.
Run existing tests or a reproduction only in a copy outside the checkout.

## Lenses

| Lens | Look for |
|---|---|
| `correctness` | Conditions, boundaries, rounding, units, time zones, defaults, missing or zero values, order of evaluation: an input for which the rule in the document gives another result than the code |
| `consistency` | One rule enforced differently, or not at all, on another path: a second endpoint, a job, an import, an admin screen, the client against the server |
| `state` | Transitions the state machine does not allow but the code does, states nothing leaves, a status and its related fields that can disagree |
| `data` | Invariants kept only in application code, missing constraints, writes that need one transaction, orphans, money as float, migrations that lose or misread data |
| `concurrency` | Check-then-act, lost updates, duplicate delivery or submission, retries without idempotency, dependence on ordering |
| `failure` | Swallowed errors, partial completion, missing timeouts, retries that amplify, an external failure reported as success |
| `access` | Missing authentication or ownership checks, cross-tenant reach, trusted client input, data exposed in responses or logs |
| `interface` | Status codes and errors that mislead a caller, undocumented required fields, incompatible changes, unbounded or unstable lists |
| `structure` | A rule owned by several places, responsibilities in the wrong part, cycles, a model that cannot express a documented case, unreachable features |
| `operation` | Unvalidated configuration, unbounded work or growth, queries per row, jobs that overlap or cannot resume, failures nobody would notice |

## A finding

```json
{
  "reviews": [
    {"id": "L-001", "lens": "correctness", "covers": ["I-001", "I-002"],
     "examined": "Compared the credit rule with the order handler for missing, zero, equal and larger totals; a missing total passes."}
  ],
  "findings": [
    {"id": "R-001", "title": "An order without a total bypasses the credit limit",
     "kind": "implementation", "lens": "correctness", "severity": "high", "confidence": "confirmed",
     "problem": "The handler refuses an order only when its total is greater than the limit, and never checks that a total was sent.",
     "scenario": "POST /orders with an empty JSON object: the comparison with a missing value is false, so the answer is 201.",
     "impact": "Orders of unknown value are accepted although the rule requires refusal above the limit.",
     "refutation": "Read the handler, the middleware registered before it and the tests; none validates the body.",
     "proposal": "Refuse a request whose total is not a finite number before applying the limit.",
     "concerns": ["C-001"], "sources": ["S-003"]}
  ]
}
```

| Field | Rule |
|---|---|
| `kind` | `design`: the chosen structure, model or contract permits the defect, so correct code within it would not cure it. `implementation`: the design is sound and the code departs from it |
| `lens` | One of the ten lenses above |
| `severity` | `high`: wrong money or data, unauthorised access, loss, or a main flow that fails. `medium`: a wrong result or failure on a realistic but less common path, or a design that makes such defects likely. `low`: limited effect with a workaround |
| `confidence` | `confirmed`: the whole path from input to wrong outcome was read in the code, or reproduced. `suspected`: it depends on something the repository does not settle; `open` is then required and names what would settle it |
| `scenario` | A concrete input or state, the path taken and the wrong outcome. For a design defect, the ordinary change or event that breaks it. Without one it is a preference, not a finding |
| `refutation` | What was read to disprove it, and why it stands |
| `proposal` | The direction of the fix in a sentence or two, with the choice left open when the intent is unrecorded |
| `concerns` | Ids of the claims, conflicts, gaps or model elements it affects |
| `sources` | As for a claim, with at least one `code`, `config`, `migration` or `ui` source at the target revision. For something missing, quote the place that should hold it |

`reviews` ids are `L-NNN` and `findings` ids `R-NNN`. Write one finding per root
cause and list every place it shows in `sources`. Style, naming and taste are
not findings. Write the text in `meta.lang`; `[C-001]` tags in it link to the
report. In `change` mode, review the changed behaviour and every path that
relies on it, and say in `problem` whether the change introduced the defect.

## What check enforces

Every lens has a pass, every in-scope inventory item is in the `covers` of at
least one, each finding has its fields and implementation evidence, and each
conflict read as `bug` is in the `concerns` of a finding. It cannot judge whether the reading was
thorough or a severity fair. An empty `findings` list is valid only with the
passes that support it.

When the requester wants the specification alone, set `meta.review_skipped` to
that reason instead. Lack of time is not a reason: record the part that was
reviewed and mark nothing as covered that was not read.
