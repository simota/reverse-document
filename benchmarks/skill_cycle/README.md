# Reproducing this maintenance cycle

These are maintainer evaluation assets. They are not installed with the skill.
The committed findings distinguish deterministic helper behavior from an
agent's actual task completion. No model trial is represented by these scripts.

## Exact helper comparison

Check out the upstream baseline and the candidate into separate worktrees, then
run from the candidate checkout with a **new output directory outside both
checkouts**:

```sh
python3 benchmarks/skill_cycle/run_matrix.py \
  --baseline /absolute/baseline/skills/reverse-document \
  --candidate /absolute/candidate/skills/reverse-document \
  --out /absolute/new-evaluation-output
```

Python 3.10+ and Git are required; only the standard library is used. The
baseline upstream commit is `923fbb91a3e681fa3ae8c6cebea29c22ed63181d`.
Each of the seven public tasks runs three times per package, in the fixed
seeded order: 42 fresh processes and Git input trees. The plan records every
package hash before running. Source files and package files must stay unchanged.
The run saves all commands, exit codes, output, elapsed time, raw models,
per-case scores and task medians. Old run directories are never overwritten.

`run_case.py` receives only a task's natural request and source files. It runs
inventory, schema, ledger merge/render, the internal structural gate and the
final CLI. It adds neutral quoted source records, not corrected tables or
relations. `score.py` receives the resulting model separately and compares it
with the public task oracle; it never imports the skill. Its positive and
negative calibration runs before the matrix.

The exact helper score concerns table identities, column ownership/types/
nullability/keys, relation endpoints, successful extraction and source
preservation. The structural gate is reported separately. The inventory is a
candidate list that can still contain a table removed by later DDL; this
requires a documented disposition in a real restoration. These probes do not
silently mark missing tables out of scope. PDFs are deliberately not faked,
so the final CLI reports them missing. **A helper score of 100 is not a full
restoration or an agent success.**

The cases combine common SQL and a clearly identified PostgreSQL CASCADE
operation. The expected CASCADE behavior is defined in PostgreSQL's
[ALTER TABLE documentation](https://www.postgresql.org/docs/18/sql-altertable.html).
The independent holdout corpus and calibrated scorer are published after the
candidate is frozen and scoring is complete, under the evaluation evidence
directory. Their results are separate from development scores.

## Existing and new regression tests

```sh
make check
```

Where the system temporary directory is unavailable, configure Python's
temporary-directory location to a writable directory **outside the checkout**
for both baseline and candidate. This is an execution-environment requirement,
not a change to the target's output-safety policy. Real browser tests require
the existing `REVERSE_DOCUMENT_LIVE_CHROME=1` environment and Chrome/Chromium;
the offline PrintingBrowser fixture does not prove printable PDF content.

## Model study status and resumption

Generate the planned order (this makes no model calls):

```sh
python3 benchmarks/skill_cycle/agent_schedule.py > agent-schedule.json
```

The 72 selection, 36 execution and 18 text-ablation runs remain **not run**.
The independently prepared four execution fixtures are sealed under
`evaluations/2026-12-06/agent-fixtures/`; their README explains regeneration,
the executor-only archives, and evaluator-only materials. Run the commands
from that directory in your own checkout. The fixed machine checks (30 of
100 points) were calibrated, while the independent content/visual checks
(70 points) were subsequently checked by two independent graders on eight
anonymous example documents; see `evaluations/2026-12-06/content-calibration/`.
Their total scores differed by at most one point, but some item-level partial
credit differed. This limited calibration is not a task execution or a general
guarantee for arbitrary submissions. No total task score is claimed.
`selection-rubric.json` records target-selection requirements separately.

The three body variants are reproducibly prepared by
`prepare_text_variants.py --skill /absolute/frozen/skill --out /absolute/new-dir`.
Their actual prepared hashes and sizes are in
`evaluations/2026-12-06/text-variants.json`. Shared executable/reference assets
are identical across these three body variants. This does not measure the
value of the separately added SQL reference paragraph; that value also remains
unverified. Before resuming, an independent evaluator must bind the grader,
model and common runtime described in the protocol and verify scoring on any
additional output forms used by that runtime.

The isolated runner must give each executor only its own source fixture,
assigned skill package and common tools/other skills. Excluded packages,
repository histories, answers, prior outputs and manager instructions must be
unreadable, including through parent directories and caches. Verify this with
visibility probes before starting model calls. Do not equate an instruction
not to look elsewhere with enforced isolation. Do not disable sandboxing to
work around a failed runner.

Use the same public requirements for all packages. Do not require C to emit an
undisclosed ledger format that exists only in A/B; grade source-backed content
and the requested deliverables. Freeze all scores before mapping anonymous
artifacts to A/B/C. Record model/settings, times, input/output tokens, tool
counts, exposure categories and actual returned bytes. Missing measurements
stay missing. A candidate cannot be adopted while these preregistered gates
remain untested.

## Loading-path check

```sh
python3 benchmarks/skill_cycle/verify_loading.py \
  --repo /absolute/candidate-checkout --work /absolute/new-temporary-skills-dir
```

This uses the existing `make link/status/unlink` implementation, compares the
loaded bytes, runs entry-point help through the link, and checks cleanup.
It leaves user host settings alone. It does not establish natural-language
selection or prove which version a separate user's host currently loads.
