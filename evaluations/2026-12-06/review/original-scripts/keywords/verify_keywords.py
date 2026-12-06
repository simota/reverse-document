#!/usr/bin/env python3
"""Narrow review of constraint keywords inside SQL quoted tokens/expressions."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
TARGET = HERE.parents[1] / "reverse-document"
SCRIPTS = TARGET / "skills/reverse-document/scripts"
sys.path.insert(0, str(TARGET / "tests"))
sys.path.insert(0, str(SCRIPTS))
import fixture
import schema
from gitio import Repo


CASES = {
    "reported-primary-key": 'CREATE TABLE parent ("PRIMARY KEY" INT PRIMARY KEY);\nCREATE TABLE child (ref INT REFERENCES parent("PRIMARY KEY"));\n',
    "table-and-inline-constraint": 'CREATE TABLE "NOT NULL REFERENCES ghost(id)" (id INTEGER PRIMARY KEY);\nCREATE TABLE child (ref INTEGER CONSTRAINT "PRIMARY KEY UNIQUE REFERENCES phantom(id)" REFERENCES "NOT NULL REFERENCES ghost(id)"(id));\n',
    "backtick-target-and-bracket-constraint": 'CREATE TABLE parent (`REFERENCES ghost(id) NOT NULL` INTEGER PRIMARY KEY);\nCREATE TABLE child (ref INTEGER, CONSTRAINT [PRIMARY KEY] FOREIGN KEY (ref) REFERENCES parent(`REFERENCES ghost(id) NOT NULL`));\n',
    "literal-and-check-expression": "CREATE TABLE child (value TEXT DEFAULT 'PRIMARY KEY UNIQUE NOT NULL REFERENCES ghost(id)', observed TEXT CHECK (observed IS NOT NULL));\n",
    "real-constraints-remain": 'CREATE TABLE parent ("NOT NULL UNIQUE" INTEGER PRIMARY KEY);\nCREATE TABLE child (ref INTEGER REFERENCES parent("NOT NULL UNIQUE") NOT NULL UNIQUE);\n',
    "quoted-local-name-with-escaped-quote": 'CREATE TABLE child ("REFERENCES ""ghost""(id) NOT NULL PRIMARY KEY" TEXT);\n',
}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def quote(value):
    return '"' + value.replace('"', '""') + '"'


def decoded(value):
    # Independent decoding of the extractor's single-component display strings;
    # neither the SQLite oracle nor this comparison calls sqlnames.key/display.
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


def candidate(repo):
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


def hashes():
    return {name: hashlib.sha256((SCRIPTS / name).read_bytes()).hexdigest()
            for name in ("schema.py", "sqlnames.py")}


def main():
    before = hashes()
    results = []
    for name, ddl in CASES.items():
        directory = HERE / "cases" / name
        root = directory / "source"
        root.mkdir(parents=True)
        fixture.git(root, "init", "-q", "-b", "main")
        save(root / "schema.sql", ddl)
        fixture.git(root, "add", ".")
        fixture.git(root, "commit", "-qm", "Keyword review fixture")
        sha = fixture.git(root, "rev-parse", "HEAD")
        actual = candidate(Repo(root, sha))
        expected = sqlite_truth(ddl)
        result = {"case": name, "ddl": ddl, "source_revision": sha, "candidate": actual, "sqlite": expected,
                  "columns_match": actual["columns"] == expected["columns"],
                  "links_match": actual["links"] == expected["links"]}
        save(directory / "result.json", result)
        results.append(result)
    after = hashes()
    save(HERE / "results.json", {"before": before, "after": after, "source_unchanged_during_run": before == after,
                                  "scope": "Constraint-keyword masking only; compare child table columns and relationships against SQLite",
                                  "results": results})
    print(json.dumps([{key: r[key] for key in ("case", "columns_match", "links_match")} for r in results], indent=2))


if __name__ == "__main__":
    main()
