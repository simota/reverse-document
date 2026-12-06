#!/usr/bin/env python3
"""Replay the recorded SQL review inputs using an explicit Git baseline."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import sys

sys.dont_write_bytecode = True
from runtime import DEFAULT_BASELINE, Run, read_inputs, save

INPUT = Path(__file__).resolve().parent / "inputs/review-cases.json"


def extract(module, repo):
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        entities, relations = module.extract(repo)
    by_id = {e["id"]: e["name"] for e in entities}
    return {"entities": entities, "relations": relations,
            "links": [{"from": by_id[r["from"]], "via": r["via"], "to": by_id[r["to"]], "kind": r["kind"]}
                      for r in relations], "stderr": stderr.getvalue()}


def sqlite_state(ddl):
    try:
        with sqlite3.connect(":memory:") as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(ddl)
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")]
            result = {}
            for table in tables:
                quoted = '"' + table.replace('"', '""') + '"'
                result[table] = {"columns": list(db.execute("PRAGMA table_info(" + quoted + ")")),
                                 "foreign_keys": list(db.execute("PRAGMA foreign_key_list(" + quoted + ")"))}
            return {"ok": True, "tables": result}
    except sqlite3.Error as exc:
        return {"ok": False, "error": str(exc), "note": "SQLite is not an oracle for PostgreSQL CASCADE syntax"}


def gate_case(ledger, directory, repo, sha, ddl, result, items):
    data = ledger.empty()
    data["meta"] = {"repo": str(repo.root), "revision": sha, "lang": "en", "mode": "system", "scope": "Storage",
                    "documents": ["database"], "not_applicable": {d: "Not requested" for d in ledger.DOCS if d != "database"}}
    data["inventory"] = items
    data["entities"] = result["entities"]
    data["relations"] = result["relations"]
    for index, entity in enumerate(data["entities"], 1):
        sid, cid = f"S-{index:03d}", f"C-{index:03d}"
        location = int(entity["ref"].rsplit(":", 1)[1])
        data["sources"].append({"id": sid, "kind": "migration", "ref": entity["ref"], "quote": ddl.splitlines()[location - 1]})
        data["claims"].append({"id": cid, "doc": "database", "grade": "implemented",
                               "statement": "The schema defines stored data.", "sources": [sid]})
        entity.update(label=entity["name"], description="Recorded table.", tags=[cid])
    fragment = directory / "fragment.json"
    save(fragment, data)
    out = directory / "out"
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        ledger.merge(out / "ledger.json", [fragment])
        ledger.render(out)
        problems, counts = ledger.check(out)
    return {"problems": problems, "counts": counts, "stdout": stdout.getvalue(), "stderr": stderr.getvalue(),
            "out": str(out), "note": "Pre-print semantic/evidence/coverage gate only; real PDFs are not part of this review"}


def worker(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--scripts", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--gate-out")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(Path(args.scripts).resolve()))
    import inventory
    import schema
    from gitio import Repo
    repo = Repo(args.source, args.revision)
    result = {"extraction": extract(schema, repo), "inventory": inventory.scan(repo)[0]}
    if args.gate_out is not None:
        import ledger
        ddl = repo.file("schema.sql")
        result["gate"] = gate_case(ledger, Path(args.gate_out), repo, args.revision, ddl,
                                    result["extraction"], result["inventory"])
    save(Path(args.result), result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="候補の作業ツリーがあるGit checkout")
    parser.add_argument("--baseline-ref", default=DEFAULT_BASELINE,
                        help="基準commit。既定はupstream 923fbb91a3e681fa3ae8c6cebea29c22ed63181d")
    parser.add_argument("--out", required=True, help="まだ存在しない出力ディレクトリ（checkout外）")
    parser.add_argument("--case-set", choices=("initial", "related", "all"), default="all")
    args = parser.parse_args(argv)
    cases = read_inputs(INPUT, args.case_set)
    run = Run(args.repo, args.out, __file__, INPUT, args.baseline_ref)
    run.metadata["case_set"] = args.case_set
    save(run.out / "run-metadata.json", run.metadata)
    results = []
    for case in cases:
        name, ddl = case["name"], case["ddl"]
        directory, source, revision = run.source(name, ddl)
        baseline = run.worker(__file__, run.baseline_scripts, source, revision, directory / "baseline-worker.json")
        candidate = run.worker(__file__, run.scripts, source, revision, directory / "candidate-worker.json",
                               gate_out=directory)
        result = {"name": name, "ddl": ddl, "source_revision": revision,
                  "baseline": baseline["extraction"], "candidate": candidate["extraction"],
                  "baseline_inventory": baseline["inventory"], "candidate_inventory": candidate["inventory"],
                  "sqlite": sqlite_state(ddl), "candidate_gate": candidate["gate"]}
        save(directory / "result.json", result)
        results.append(result)
    after = run.finish()
    save(run.out / "results.json", {"run_metadata": run.metadata, "fingerprint_before": run.before,
                                    "fingerprint_after": after, "candidate_unchanged_during_run": run.before == after,
                                    "results": results})
    summary = [{"case": r["name"], "baseline_links": r["baseline"]["links"],
                "candidate_links": r["candidate"]["links"], "candidate_warning": r["candidate"]["stderr"],
                "gate_problems": r["candidate_gate"]["problems"]} for r in results]
    save(run.out / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        worker(sys.argv[2:]) if len(sys.argv) > 1 and sys.argv[1] == "_worker" else main()
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
