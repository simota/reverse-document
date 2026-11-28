#!/usr/bin/env python3
"""Extract tables, columns and references from schema files at one revision.

    schema.py <checkout> [--rev REV] [--path PREFIX]... [--out FRAGMENT.json]

Reads SQL DDL (CREATE TABLE, ALTER TABLE ADD/DROP COLUMN, DROP TABLE, applied in
path order, which is how migration directories are named), Prisma schemas, Rails
schema.rb and migrations (create_table, references, add_foreign_key), Django
models, SQLAlchemy models (Column, mapped_column) and TypeORM entities.
Columns an ORM adds without naming them (an id, timestamps) are marked implicit
and point at the table's definition; a foreign key whose column differs from the
attribute (customer -> customer_id) carries the attribute as `field`.
Writes a ledger fragment of `entities` (with every column's type, nullability,
key, default, constraint and the path:line that defines it) and `relations`
(from REFERENCES, FOREIGN KEY and Prisma @relation). The agent then adds each
entity's label, description and tags, and each column's meaning where a source
records one (reference/model-schema.md). Other ORMs are entered by hand.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gitio import GitError, Repo  # noqa: E402
from inventory import SKIP_DIR, TEST_PATH  # noqa: E402

IDENT = r'[`"\[]?(\w+(?:\.\w+)?)[`"\]]?'
CREATE = re.compile(r"CREATE\s+(?:TEMP(?:ORARY)?\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?" + IDENT + r"\s*\(", re.I)
ALTER_ADD = re.compile(r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?" + IDENT + r"\s+ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?([^;]+);", re.I)
ALTER_DROP = re.compile(r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?" + IDENT + r"\s+DROP\s+(?:COLUMN\s+)?(?:IF\s+EXISTS\s+)?" + IDENT, re.I)
DROP = re.compile(r"DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?" + IDENT, re.I)
TABLE_CONSTRAINT = re.compile(r"^(CONSTRAINT\s+\w+\s+)?(PRIMARY\s+KEY|FOREIGN\s+KEY|UNIQUE|CHECK|INDEX|KEY|EXCLUDE)\b", re.I)
REFERENCES = re.compile(r"REFERENCES\s+" + IDENT + r"\s*(?:\(\s*[`\"]?(\w+)[`\"]?\s*\))?", re.I)
DEFAULT = re.compile(r"\bDEFAULT\s+('(?:[^']|'')*'|\([^)]*\)|[^\s,]+)", re.I)
CHECK = re.compile(r"\bCHECK\s*(\((?:[^()]|\([^()]*\))*\))", re.I)
COLUMN_STOP = re.compile(r"\s(NOT\s+NULL|NULL|PRIMARY|UNIQUE|DEFAULT|REFERENCES|CHECK|CONSTRAINT|GENERATED|COLLATE|AUTO_INCREMENT|AUTOINCREMENT)\b", re.I)
PRISMA_MODEL = re.compile(r"^model\s+(\w+)\s*\{(.*?)^\}", re.M | re.S)
PRISMA_FIELD = re.compile(r"^[ \t]*(\w+)[ \t]+(\w+)(\[\])?(\?)?([^\n]*)$", re.M)


def line_of(text, offset):
    return text.count("\n", 0, offset) + 1


def split_top(body):
    """Split on commas outside parentheses and quotes, keeping each part's offset."""
    parts, depth, start, quote = [], 0, 0, None
    for i, ch in enumerate(body):
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append((start, body[start:i]))
            start = i + 1
    parts.append((start, body[start:]))
    return parts


def closing(text, open_at):
    depth = 0
    for i in range(open_at, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return i
    return len(text)


def column(definition, path, line):
    m = re.match(r'\s*[`"\[]?(\w+)[`"\]]?\s+(.*)', definition, re.S)
    if not m:
        return None, None
    name, rest = m.group(1), " " + " ".join(m.group(2).split())
    stop = COLUMN_STOP.search(rest)
    ctype = (rest[:stop.start()] if stop else rest).strip()
    upper = rest.upper()
    keys = [k for k, hit in (("PK", "PRIMARY KEY" in upper), ("UK", re.search(r"\bUNIQUE\b", upper)),
                             ("FK", "REFERENCES" in upper)) if hit]
    default = DEFAULT.search(rest)
    check = CHECK.search(rest)
    ref = REFERENCES.search(rest)
    col = {"name": name, "type": ctype or "?", "nullable": "NOT NULL" not in upper and "PRIMARY KEY" not in upper,
           "key": ",".join(keys), "default": default.group(1) if default else None,
           "constraint": f"CHECK {check.group(1)}" if check else None,
           "ref": f"{path}:{line}", "meaning": None, "tags": []}
    return col, (ref.group(1), ref.group(2)) if ref else None


def sql(path, text, tables, refs):
    events = [(m.start(), "create", m) for m in CREATE.finditer(text)]
    events += [(m.start(), "add", m) for m in ALTER_ADD.finditer(text)]
    events += [(m.start(), "dropcol", m) for m in ALTER_DROP.finditer(text)]
    events += [(m.start(), "drop", m) for m in DROP.finditer(text)]
    for _, kind, m in sorted(events, key=lambda e: e[0]):
        name = m.group(1).split(".")[-1]
        if kind == "create":
            open_at = m.end() - 1
            body = text[open_at + 1:closing(text, open_at)]
            table = {"name": name, "ref": f"{path}:{line_of(text, m.start())}", "columns": []}
            tables[name.lower()] = table
            refs[:] = [r for r in refs if r["from"] != name.lower()]
            for offset, part in split_top(body):
                stripped = part.strip()
                if not stripped:
                    continue
                at = open_at + 1 + offset + (len(part) - len(part.lstrip()))
                line = line_of(text, at)
                if TABLE_CONSTRAINT.match(stripped):
                    table_constraint(stripped, table, refs, name, f"{path}:{line}")
                    continue
                col, ref = column(stripped, path, line)
                if col:
                    table["columns"].append(col)
                    if ref:
                        refs.append({"from": name.lower(), "via": col["name"], "to": ref[0].split(".")[-1].lower(),
                                     "ref": col["ref"]})
        elif kind == "add" and name.lower() in tables:
            col, ref = column(m.group(2), path, line_of(text, m.start(2)))
            if col:
                table = tables[name.lower()]
                table["columns"] = [c for c in table["columns"] if c["name"] != col["name"]] + [col]
                if ref:
                    refs.append({"from": name.lower(), "via": col["name"], "to": ref[0].split(".")[-1].lower(),
                                 "ref": col["ref"]})
        elif kind == "dropcol" and name.lower() in tables:
            gone = m.group(2)
            table = tables[name.lower()]
            table["columns"] = [c for c in table["columns"] if c["name"] != gone]
            refs[:] = [r for r in refs if not (r["from"] == name.lower() and r["via"] == gone)]
        elif kind == "drop":
            tables.pop(name.lower(), None)
            refs[:] = [r for r in refs if name.lower() not in (r["from"], r["to"])]


def table_constraint(text, table, refs, name, ref):
    upper = text.upper()
    cols = re.search(r"\(([^)]*)\)", text)
    names = [c.strip(' `"[]') for c in cols.group(1).split(",")] if cols else []
    key = "PK" if "PRIMARY KEY" in upper else "FK" if "FOREIGN KEY" in upper else "UK" if "UNIQUE" in upper else None
    for c in table["columns"]:
        if c["name"] in names and key:
            c["key"] = ",".join(sorted(set(filter(None, c["key"].split(","))) | {key}))
            if key == "PK":
                c["nullable"] = False
    if key == "FK" and names:
        target = REFERENCES.search(text)
        if target:
            refs.append({"from": name.lower(), "via": names[0], "to": target.group(1).split(".")[-1].lower(), "ref": ref})


def prisma(path, text, tables, refs):
    models = {m.group(1) for m in PRISMA_MODEL.finditer(text)}
    for m in PRISMA_MODEL.finditer(text):
        model, body, base = m.group(1), m.group(2), m.start(2)
        mapped = re.search(r'@@map\(\s*"(\w+)"', body)
        table = {"name": model, "ref": f"{path}:{line_of(text, m.start())}", "columns": [],
                 "table": mapped.group(1) if mapped else None}
        for f in PRISMA_FIELD.finditer(body):
            fname, ftype, many, optional, attrs = f.groups()
            line = line_of(text, base + f.start(1))
            if ftype in models:
                rel = re.search(r"fields:\s*\[\s*(\w+)", attrs)
                if rel and not many:
                    refs.append({"from": model.lower(), "via": rel.group(1), "to": ftype.lower(), "ref": f"{path}:{line}"})
                continue
            keys = [k for k, hit in (("PK", "@id" in attrs), ("UK", "@unique" in attrs)) if hit]
            default = re.search(r"@default\(((?:[^()]|\([^()]*\))*)\)", attrs)
            table["columns"].append({"name": fname, "type": ftype + ("[]" if many else ""), "nullable": bool(optional),
                                     "key": ",".join(keys), "default": default.group(1) if default else None,
                                     "constraint": None, "ref": f"{path}:{line}", "meaning": None, "tags": []})
        tables[model.lower()] = table
    for r in refs:
        if r["from"] in tables:
            for c in tables[r["from"]]["columns"]:
                if c["name"] == r["via"] and "FK" not in c["key"]:
                    c["key"] = ",".join(filter(None, [c["key"], "FK"]))


def col(name, ctype, path, line, nullable=True, key="", default=None, field=None, implicit=False):
    c = {"name": name, "type": ctype or "?", "nullable": nullable, "key": key, "default": default,
         "constraint": None, "ref": f"{path}:{line}", "meaning": None, "tags": []}
    if field and field != name:
        c["field"] = field
    if implicit:
        c["implicit"] = True
    return c


def kwarg(args, name):
    m = re.search(rf"\b{name}\s*[:=]\s*('[^']*'|\"[^\"]*\"|[\w.:-]+)", args)
    return m.group(1) if m else None


def singular(name):
    return name[:-3] + "y" if name.endswith("ies") else name[:-1] if name.endswith("s") else name


RAILS_TABLE = re.compile(r"^(\s*)create_table\s+[:\"'](\w+)[\"']?([^\n]*?)do\s*\|(\w+)\|", re.M)
RAILS_FK = re.compile(r"add_foreign_key\s+[:\"'](\w+)[\"']?\s*,\s*[:\"'](\w+)[\"']?([^\n]*)")


def rails(path, text, tables, refs):
    for m in RAILS_TABLE.finditer(text):
        name, var, head_line = m.group(2), m.group(4), line_of(text, m.start(2))
        end = re.compile(rf"^{m.group(1)}end\b", re.M).search(text, m.end())
        body_start = m.end()
        body = text[body_start:end.start() if end else len(text)]
        columns = []
        if "id: false" not in m.group(3):
            columns.append(col("id", "bigint", path, head_line, nullable=False, key="PK", implicit=True))
        for c in re.finditer(rf"^\s*{var}\.(\w+)\s+[:\"'](\w+)[\"']?([^\n]*)", body, re.M):
            kind, cname, args = c.groups()
            line = line_of(text, body_start + c.start(2))
            nullable = "null: false" not in args
            if kind in ("references", "belongs_to"):
                columns.append(col(f"{cname}_id", "bigint", path, line, nullable, "FK", field=cname))
                target = re.search(r"to_table:\s*[:\"'](\w+)", args)
                refs.append({"from": name.lower(), "via": f"{cname}_id",
                             "to": (target.group(1) if target else cname + "s").lower(), "ref": f"{path}:{line}"})
                continue
            key = "UK" if "unique: true" in args else ""
            columns.append(col(cname, kind, path, line, nullable, key, kwarg(args, "default")))
        for c in re.finditer(rf"^\s*{var}\.timestamps\b", body, re.M):
            for cname in ("created_at", "updated_at"):
                columns.append(col(cname, "datetime", path, line_of(text, body_start + c.start()), False,
                                   implicit=True))
            columns[-1]["ref"] = columns[-2]["ref"] = f"{path}:{head_line}"
        tables[name.lower()] = {"name": name, "ref": f"{path}:{head_line}", "columns": columns}
    for m in RAILS_FK.finditer(text):
        column = re.search(r"column:\s*[:\"'](\w+)", m.group(3))
        refs.append({"from": m.group(1).lower(), "via": column.group(1) if column else singular(m.group(2)) + "_id",
                     "to": m.group(2).lower(), "ref": f"{path}:{line_of(text, m.start())}"})


PY_CLASS = re.compile(r"^class\s+(\w+)\(([^)]*)\):", re.M)
DJANGO_FIELD = re.compile(r"^\s{4}(\w+)\s*=\s*models\.(\w+)\(([^\n]*)\)", re.M)
SQLA_FIELD = re.compile(r"^\s{4}(\w+)\s*(?::\s*([^=\n]+))?=\s*(Column|mapped_column)\(([^\n]*)\)", re.M)


def python_models(path, text, tables, refs):
    classes = list(PY_CLASS.finditer(text))
    for i, m in enumerate(classes):
        body_start = m.end()
        body = text[body_start:classes[i + 1].start() if i + 1 < len(classes) else len(text)]
        head_line = line_of(text, m.start(1))
        tablename = re.search(r"__tablename__\s*=\s*['\"](\w+)['\"]", body)
        if "Model" in m.group(2) and "models." in m.group(2):
            columns, explicit_pk = [], False
            for f in DJANGO_FIELD.finditer(body):
                fname, kind, args = f.groups()
                line = line_of(text, body_start + f.start(1))
                if kind in ("ManyToManyField",):
                    continue
                nullable = "null=True" in args
                if kind in ("ForeignKey", "OneToOneField"):
                    target = re.match(r"\s*['\"]?(?:\w+\.)?(\w+)", args)
                    columns.append(col(f"{fname}_id", "integer", path, line, nullable,
                                       "FK,UK" if kind == "OneToOneField" else "FK", field=fname))
                    if target:
                        refs.append({"from": m.group(1).lower(), "via": f"{fname}_id", "to": target.group(1).lower(),
                                     "ref": f"{path}:{line}"})
                    continue
                key = "PK" if "primary_key=True" in args else "UK" if "unique=True" in args else ""
                explicit_pk |= key == "PK"
                columns.append(col(fname, kind, path, line, nullable, key, kwarg(args, "default")))
            if not explicit_pk:
                columns.insert(0, col("id", "AutoField", path, head_line, False, "PK", implicit=True))
            tables[m.group(1).lower()] = {"name": m.group(1), "ref": f"{path}:{head_line}", "columns": columns}
        elif tablename:
            name = tablename.group(1)
            columns = []
            for f in SQLA_FIELD.finditer(body):
                fname, annotation, kind, args = f.groups()
                line = line_of(text, body_start + f.start(1))
                ctype = re.match(r"\s*(\w+)", args)
                ctype = ctype.group(1) if ctype and ctype.group(1) != "ForeignKey" else (annotation or "").strip()
                fk = re.search(r"ForeignKey\(\s*['\"](\w+)\.", args)
                if kind == "mapped_column" and annotation:
                    nullable = "Optional" in annotation or "None" in annotation
                else:
                    nullable = "nullable=False" not in args and "primary_key=True" not in args
                key = ",".join(k for k, hit in (("PK", "primary_key=True" in args), ("FK", fk),
                                                ("UK", "unique=True" in args)) if hit)
                columns.append(col(fname, ctype, path, line, nullable, key, kwarg(args, "default")))
                if fk:
                    refs.append({"from": name.lower(), "via": fname, "to": fk.group(1).lower(), "ref": f"{path}:{line}"})
            tables[name.lower()] = {"name": name, "ref": f"{path}:{line_of(text, body_start + tablename.start(1))}",
                                    "columns": columns}


TS_ENTITY = re.compile(r"@Entity\(\s*(?:['\"](\w+)['\"])?[^)]*\)\s*(?:export\s+)?(?:default\s+)?class\s+(\w+)[^{]*\{")
TS_COLUMN = re.compile(r"@(PrimaryGeneratedColumn|PrimaryColumn|Column|CreateDateColumn|UpdateDateColumn|ManyToOne|OneToOne)"
                       r"\(([^)]*(?:\([^)]*\)[^)]*)*)\)\s*(?:@\w+\([^)]*\)\s*)*(\w+)[!?]?\s*:\s*([\w\[\]<>|\s]+?)\s*[;=]")


def typeorm(path, text, tables, refs):
    for m in TS_ENTITY.finditer(text):
        name = m.group(1) or m.group(2)
        head_line = line_of(text, m.start())
        depth, end = 1, m.end()
        while end < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        body = text[m.end():end]
        classes = {}
        columns = []
        for c in TS_COLUMN.finditer(body):
            deco, args, prop, tstype = c.groups()
            line = line_of(text, m.end() + c.start(3))
            nullable = "nullable: true" in args
            if deco in ("ManyToOne", "OneToOne"):
                target = re.search(r"=>\s*(\w+)", args)
                join = re.search(r"@JoinColumn\(\s*\{[^}]*name:\s*['\"](\w+)", body[c.start():c.end()])
                cname = join.group(1) if join else f"{prop}Id"
                columns.append(col(cname, "fk", path, line, nullable, "FK" if deco == "ManyToOne" else "FK,UK",
                                   field=prop))
                if target:
                    classes[cname] = target.group(1)
                continue
            ctype = re.search(r"type:\s*['\"](\w+)", args) or re.match(r"\s*['\"](\w+)['\"]", args)
            key = "PK" if deco.startswith("Primary") else "UK" if "unique: true" in args else ""
            columns.append(col(prop, ctype.group(1) if ctype else tstype.strip(), path, line,
                               nullable and key != "PK", key, kwarg(args, "default")))
        tables[name.lower()] = {"name": name, "ref": f"{path}:{head_line}", "columns": columns, "class": m.group(2)}
        for cname, target in classes.items():
            refs.append({"from": name.lower(), "via": cname, "to": target.lower(), "ref": None, "class_target": True})


def extract(repo, prefixes=()):
    tables, refs = {}, []
    paths = sorted(p for p in repo.paths()
                   if not SKIP_DIR.search(p) and not TEST_PATH.search(p)
                   and (not prefixes or p.startswith(tuple(prefixes)))
                   and Path(p).suffix in (".sql", ".prisma", ".rb", ".py", ".ts"))
    for path, text in repo.read_many(paths):
        if path.endswith(".prisma"):
            prisma(path, text, tables, refs)
        elif path.endswith(".sql"):
            sql(path, text, tables, refs)
        elif path.endswith(".rb") and ("create_table" in text or "add_foreign_key" in text):
            rails(path, text, tables, refs)
        elif path.endswith(".py") and ("models.Model" in text or "__tablename__" in text):
            python_models(path, text, tables, refs)
        elif path.endswith(".ts") and "@Entity" in text:
            typeorm(path, text, tables, refs)
    by_class = {t.get("class", "").lower(): key for key, t in tables.items() if t.get("class")}
    for r in refs:
        if r.pop("class_target", False):
            r["to"] = by_class.get(r["to"], r["to"])
            column = next(c for c in tables[r["from"]]["columns"] if c["name"] == r["via"])
            r["ref"] = column["ref"]
    entities, ids = [], {}
    def defined_at(item):
        path, line = item[1]["ref"].rsplit(":", 1)
        return path, int(line)

    for i, (key, t) in enumerate(sorted(tables.items(), key=defined_at), 1):
        ids[key] = f"E-{i:03d}"
        entities.append({"id": ids[key], "name": t["name"], "label": None, "description": None,
                         "ref": t["ref"], "columns": t["columns"], "tags": [], "covers": []})
    relations, seen = [], set()
    for r in refs:
        if r["from"] in ids and r["to"] in ids and (r["from"], r["via"], r["to"]) not in seen:
            seen.add((r["from"], r["via"], r["to"]))
            relations.append({"id": f"K-{len(relations) + 1:03d}", "from": ids[r["from"]], "to": ids[r["to"]],
                              "kind": "many-to-one", "via": r["via"], "label": None, "ref": r["ref"], "tags": []})
    return entities, relations


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo")
    parser.add_argument("--rev", default="HEAD")
    parser.add_argument("--path", action="append", default=[])
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        repo = Repo(args.repo, args.rev)
    except GitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    entities, relations = extract(repo, args.path)
    text = json.dumps({"entities": entities, "relations": relations}, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    columns = sum(len(e["columns"]) for e in entities)
    print(f"{len(entities)} entities, {columns} columns, {len(relations)} relations at {repo.revision[:12]}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
