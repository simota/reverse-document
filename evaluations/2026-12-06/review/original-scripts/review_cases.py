#!/usr/bin/env python3
"""Independent SQL review probes; no holdout inputs or candidate mutations."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
TARGET = HERE.parent / "reverse-document"
SCRIPTS = TARGET / "skills/reverse-document/scripts"
sys.path.insert(0, str(TARGET / "tests"))
sys.path.insert(0, str(SCRIPTS))
import fixture
import inventory
import ledger
import schema
from gitio import Repo


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def original_module(name):
    content = subprocess.check_output(["git", "-C", str(TARGET), "show", "HEAD:skills/reverse-document/scripts/" + name + ".py"])
    path = HERE / "baseline" / (name + ".py")
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(content)
    spec = importlib.util.spec_from_file_location("baseline_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BASE_SCHEMA = original_module("schema")
BASE_INVENTORY = original_module("inventory")


def fingerprint():
    names = ["schema.py", "inventory.py", "model.py", "sqlnames.py", "ledger.py"]
    return {name: hashlib.sha256((SCRIPTS / name).read_bytes()).hexdigest() for name in names}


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


def gate_case(directory, repo, sha, ddl, result, items):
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


CASES = {
    "create-as-select-control": "CREATE TABLE source (id INTEGER PRIMARY KEY, label TEXT);\nCREATE TABLE archive AS SELECT * FROM source;\n",
    "quoted-closing-parenthesis": 'CREATE TABLE parent ("item)id" INTEGER PRIMARY KEY);\nCREATE TABLE child (ref INTEGER REFERENCES parent("item)id"));\n',
    "quoted-closing-parenthesis-cascade": 'CREATE TABLE parent ("item)id" INTEGER PRIMARY KEY, kept TEXT);\nCREATE TABLE child (ref INTEGER REFERENCES parent("item)id"));\nALTER TABLE parent DROP COLUMN "item)id" CASCADE;\n',
    "quoted-opening-parenthesis-control": 'CREATE TABLE parent ("item(id" INTEGER PRIMARY KEY);\nCREATE TABLE child (ref INTEGER REFERENCES parent("item(id"));\n',
    "quoted-comma-control": 'CREATE TABLE parent ("item,id" INTEGER PRIMARY KEY);\nCREATE TABLE child (ref INTEGER REFERENCES parent("item,id"));\n',
    "quoted-table-parenthesis-control": 'CREATE TABLE "parent)name" (id INTEGER PRIMARY KEY);\nCREATE TABLE child (ref INTEGER REFERENCES "parent)name"(id));\n',
    "unquoted-column-case": 'CREATE TABLE parent (ID INTEGER PRIMARY KEY);\nCREATE TABLE child (ID INTEGER PRIMARY KEY, PARENT_ID INTEGER, FOREIGN KEY (parent_id) REFERENCES parent(id));\n',
}


def main():
    before = fingerprint()
    results = []
    for name, ddl in CASES.items():
        directory = HERE / "cases" / name
        root = directory / "source"
        root.mkdir(parents=True)
        fixture.git(root, "init", "-q", "-b", "main")
        save(root / "schema.sql", ddl)
        fixture.git(root, "add", ".")
        fixture.git(root, "commit", "-qm", "Review fixture")
        sha = fixture.git(root, "rev-parse", "HEAD")
        repo = Repo(root, sha)
        old = extract(BASE_SCHEMA, repo)
        new = extract(schema, repo)
        old_inventory = BASE_INVENTORY.scan(repo)[0]
        new_inventory = inventory.scan(repo)[0]
        result = {"name": name, "ddl": ddl, "baseline": old, "candidate": new,
                  "baseline_inventory": old_inventory, "candidate_inventory": new_inventory,
                  "sqlite": sqlite_state(ddl), "candidate_gate": gate_case(directory, repo, sha, ddl, new, new_inventory)}
        save(directory / "result.json", result)
        results.append(result)
    after = fingerprint()
    save(HERE / "results.json", {"fingerprint_before": before, "fingerprint_after": after,
                                 "candidate_unchanged_during_run": before == after, "results": results})
    print(json.dumps([{ "case": r["name"], "baseline_links": r["baseline"]["links"],
                       "candidate_links": r["candidate"]["links"], "candidate_warning": r["candidate"]["stderr"],
                       "gate_problems": r["candidate_gate"]["problems"]} for r in results], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
