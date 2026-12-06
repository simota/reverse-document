#!/usr/bin/env python3
"""Replay the recorded six keyword-masking cases against an explicit checkout."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import sys

sys.dont_write_bytecode = True
from runtime import Run, read_inputs, save

INPUT = Path(__file__).resolve().parent / "inputs/keyword-cases.json"


def quote(value):
    return '"' + value.replace('"', '""') + '"'


def decoded(value):
    return value[1:-1].replace('""', '"') if value.startswith('"') and value.endswith('"') else value


def sqlite_truth(ddl):
    with sqlite3.connect(":memory:") as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(ddl)
        table = "child"
        column_rows = list(db.execute("PRAGMA table_info(" + quote(table) + ")"))
        foreign_rows = list(db.execute("PRAGMA foreign_key_list(" + quote(table) + ")"))
        unique_columns = set()
        for row in db.execute("PRAGMA index_list(" + quote(table) + ")"):
            if row[2] and row[3] == "u":
                entries = list(db.execute("PRAGMA index_info(" + quote(row[1]) + ")"))
                if len(entries) == 1:
                    unique_columns.add(entries[0][2])
        columns = {}
        for _, name, ctype, not_null, default, primary in column_rows:
            keys = set()
            if primary:
                keys.add("PK")
            if name in unique_columns:
                keys.add("UK")
            if any(row[3] == name for row in foreign_rows):
                keys.add("FK")
            columns[name] = {"type": ctype, "nullable": not bool(not_null), "keys": sorted(keys), "default": default}
        links = sorted((table, row[3], row[2], "one-to-one" if row[3] in unique_columns else "many-to-one")
                       for row in foreign_rows)
        return {"columns": columns, "links": links, "raw_table_info": column_rows,
                "raw_foreign_key_list": foreign_rows}


def candidate(schema, repo):
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        entities, relations = schema.extract(repo)
    names = {entry["id"]: decoded(entry["name"]) for entry in entities}
    child = next(e for e in entities if decoded(e["name"]) == "child")
    columns = {decoded(c["name"]): {"type": c["type"], "nullable": c["nullable"],
                                    "keys": sorted(filter(None, c["key"].split(","))), "default": c["default"]}
               for c in child["columns"]}
    links = sorted((names[r["from"]], decoded(r["via"]), names[r["to"]], r["kind"])
                   for r in relations if names[r["from"]] == "child")
    return {"columns": columns, "links": links, "entities": entities, "relations": relations,
            "stderr": stderr.getvalue()}


def worker(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--scripts", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--result", required=True)
    args = parser.parse_args(argv)
    sys.path.insert(0, str(Path(args.scripts).resolve()))
    import schema
    from gitio import Repo
    save(Path(args.result), candidate(schema, Repo(args.source, args.revision)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="候補の作業ツリーがあるGit checkout")
    parser.add_argument("--out", required=True, help="まだ存在しない出力ディレクトリ（checkout外）")
    args = parser.parse_args(argv)
    cases = read_inputs(INPUT)
    run = Run(args.repo, args.out, __file__, INPUT)
    results = []
    for case in cases:
        name, ddl = case["name"], case["ddl"]
        directory, source, revision = run.source(name, ddl)
        actual = run.worker(__file__, run.scripts, source, revision, directory / "candidate-worker.json")
        expected = sqlite_truth(ddl)
        # JSON workers turn tuples into lists; normalize only that transport representation.
        actual_links = [tuple(row) for row in actual["links"]]
        result = {"case": name, "ddl": ddl, "source_revision": revision, "candidate": actual, "sqlite": expected,
                  "columns_match": actual["columns"] == expected["columns"],
                  "links_match": actual_links == expected["links"]}
        save(directory / "result.json", result)
        results.append(result)
    after = run.finish()
    save(run.out / "results.json", {"run_metadata": run.metadata, "before": run.before, "after": after,
                                    "source_unchanged_during_run": run.before == after,
                                    "scope": "Constraint-keyword masking only; compare child table columns and relationships against SQLite",
                                    "results": results})
    summary = [{key: r[key] for key in ("case", "columns_match", "links_match")} for r in results]
    save(run.out / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        worker(sys.argv[2:]) if len(sys.argv) > 1 and sys.argv[1] == "_worker" else main()
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
