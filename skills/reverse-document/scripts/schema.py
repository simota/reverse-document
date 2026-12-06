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
import output  # noqa: E402
import sqlnames  # noqa: E402

IDENT = "(" + sqlnames.NAME + ")"
CREATE = sqlnames.CREATE
ALTER = re.compile(r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?" + IDENT + r"\s+([^;]+)(?:;|\Z)", re.I)
DROP = re.compile(r"DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?" + IDENT + r"(?=\s*(?:;|\Z|CASCADE\b|RESTRICT\b))", re.I)
TABLE_CONSTRAINT = re.compile(r'^(?:CONSTRAINT\s+(?:"(?:[^"]|"")*"|`[^`]*`|\[[^]]*\]|\w+)\s+)?(PRIMARY\s+KEY|FOREIGN\s+KEY|UNIQUE|CHECK|INDEX|KEY|EXCLUDE)\b', re.I)
REFERENCES = re.compile(r"\bREFERENCES\s+" + IDENT + r"(?![\w$.\"`\[\]])", re.I)
CHECK = re.compile(r"\bCHECK\s*(\((?:[^()]|\([^()]*\))*\))", re.I)
COLUMN_STOP = re.compile(r"\s(NOT\s+NULL|NULL|PRIMARY|UNIQUE|DEFAULT|REFERENCES|CHECK|CONSTRAINT|GENERATED|COLLATE|AUTO_INCREMENT|AUTOINCREMENT)\b", re.I)
PRISMA_MODEL = re.compile(r"^model\s+(\w+)\s*\{(.*?)^\}", re.M | re.S)
PRISMA_FIELD = re.compile(r"^[ \t]*(\w+)[ \t]+(\w+)(\[\])?(\?)?([^\n]*)$", re.M)


def line_of(text, offset):
    return text.count("\n", 0, offset) + 1


def warning(path, line, message):
    print(f"warning: {path}:{line}: {message}; confirm the schema by hand", file=sys.stderr)


def quoted_end(text, start):
    """End of an SQL literal/quoted identifier, or None when not at one."""
    ch = text[start]
    if ch == "$":
        tag = re.match(r"\$(?:[A-Za-z_]\w*)?\$", text[start:])
        if not tag:
            return None
        close = text.find(tag[0], start + len(tag[0]))
        return close + len(tag[0]) if close >= 0 else len(text)
    if ch not in "'\"`[":
        return None
    close = "]" if ch == "[" else ch
    escaped = (ch == "'" and start > 0 and text[start - 1] in "Ee"
               and (start == 1 or not (text[start - 2].isalnum() or text[start - 2] in "_$")))
    i = start + 1
    while i < len(text):
        if text[i] == "\\" and escaped:
            i += 2
        elif text[i] == close:
            if i + 1 < len(text) and text[i + 1] == close:
                i += 2
            else:
                return i + 1
        else:
            i += 1
    return len(text)


def sql_text(text, hide_literals=False, hide_identifiers=False):
    """Mask comments/selected quoted tokens without changing source offsets."""
    chars = list(text)
    i = 0
    while i < len(text):
        hidden = False
        if text.startswith("--", i):
            end = text.find("\n", i)
            end = len(text) if end < 0 else end
            hidden = True
        elif text.startswith("/*", i):
            depth, end = 1, i + 2
            while end < len(text) and depth:
                if text.startswith("/*", end):
                    depth, end = depth + 1, end + 2
                elif text.startswith("*/", end):
                    depth, end = depth - 1, end + 2
                else:
                    end += 1
            hidden = True
        else:
            end = quoted_end(text, i)
            if end is None:
                i += 1
                continue
            hidden = ((hide_literals and text[i] in "'$")
                      or (hide_identifiers and text[i] in '\"`['))
        if hidden:
            chars[i:end] = ["\n" if c == "\n" else " " for c in text[i:end]]
        i = end
    return "".join(chars)


def top_level_sql(text):
    """Keywords outside quoted names, literals and parenthesized expressions."""
    syntax = sql_text(text, hide_literals=True, hide_identifiers=True)
    chars, depth = list(syntax), 0
    for offset, ch in enumerate(syntax):
        if ch == "(":
            depth += 1
        if depth and ch != "\n":
            chars[offset] = " "
        if ch == ")":
            depth = max(0, depth - 1)
    return "".join(chars)


def split_top(body):
    """Split on commas outside parentheses and quotes, keeping each part's offset."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(body):
        end = quoted_end(body, i)
        if end is not None:
            i = end
            continue
        ch = body[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append((start, body[start:i]))
            start = i + 1
        i += 1
    parts.append((start, body[start:]))
    return parts


def closing(text, open_at):
    depth, i = 0, open_at
    while i < len(text):
        end = quoted_end(text, i)
        if end is not None:
            i = end
            continue
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(text)


def identifier_list(text, start, path, line):
    """A parenthesized column list, keeping delimiters inside quoted names."""
    while start < len(text) and text[start].isspace():
        start += 1
    if start == len(text) or text[start] != "(":
        return None
    end = closing(text, start)
    if end == len(text):
        warning(path, line + text.count("\n", 0, start), "unclosed column list")
        return None
    body = text[start + 1:end]
    names = []
    for offset, part in split_top(body):
        value = part.strip()
        if not re.fullmatch(sqlnames.PART, value):
            warning(path, line + text.count("\n", 0, start + 1 + offset), "unsupported column list")
            return None
        names.append(sqlnames.display(value))
    return names, start + 1 + len(body) - len(body.lstrip()), end + 1


def referenced_columns(text, path, line):
    """The REFERENCES target and optional column list; None means no clause."""
    keyword = re.search(r"\bREFERENCES\b", top_level_sql(text), re.I)
    if keyword is None:
        return None
    match = REFERENCES.match(text, keyword.start())
    if match is None:
        warning(path, line + text.count("\n", 0, keyword.start()), "unsupported REFERENCES target")
        return None
    start = match.end()
    while start < len(text) and text[start].isspace():
        start += 1
    if start < len(text) and text[start] == "(":
        columns = identifier_list(text, start, path, line)
        if columns is None:
            return None
        return match.group(1), columns[0]
    return match.group(1), None


def default_value(text, syntax):
    keyword = re.search(r"\bDEFAULT\b", syntax, re.I)
    if not keyword:
        return None
    start = keyword.end()
    while start < len(text) and text[start].isspace():
        start += 1
    if start == len(text):
        return None
    quote = start + 1 if text[start:start + 2].lower() == "e'" else start
    end = quoted_end(text, quote)
    if end is not None:
        return text[start:end]
    if text[start] == "(":
        return text[start:closing(text, start) + 1]
    return re.match(r"[^\s,]+", text[start:])[0]


def column(definition, path, line):
    m = re.match(r"\s*(" + sqlnames.PART + r")\s+(.*)", definition, re.S)
    if not m:
        return None, None
    name, rest = sqlnames.display(m.group(1)), " " + m.group(2).strip()
    if (definition.lstrip()[0] not in '`"[' and name.upper() in
            {"CONSTRAINT", "PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "INDEX", "KEY", "EXCLUDE",
             "LIKE", "FULLTEXT", "SPATIAL", "PARTITION", "PERIOD"}):
        return None, None
    syntax = top_level_sql(rest)
    stop = COLUMN_STOP.search(syntax)
    ctype = " ".join((rest[:stop.start()] if stop else rest).split())
    primary = bool(re.search(r"\bPRIMARY\s+KEY\b", syntax, re.I))
    not_null = bool(re.search(r"\bNOT\s+NULL\b", syntax, re.I))
    keys = [k for k, hit in (("PK", primary), ("UK", re.search(r"\bUNIQUE\b", syntax, re.I)),
                             ("FK", re.search(r"\bREFERENCES\b", syntax, re.I))) if hit]
    check = CHECK.search(sql_text(rest, hide_literals=True, hide_identifiers=True))
    ref = referenced_columns(rest, path, line)
    col = {"name": name, "type": ctype or "?", "nullable": not (not_null or primary),
           "key": ",".join(keys), "default": default_value(rest, syntax),
           "constraint": f"CHECK {rest[check.start(1):check.end(1)]}" if check else None,
           "ref": f"{path}:{line}", "meaning": None, "tags": []}
    return col, ref


def sql_reference(name, columns, target, target_columns, ref, constraint=None):
    """Keep target columns internally so later DDL can remove dependencies."""
    return {"from": sqlnames.key(name), "via": columns[0], "to": sqlnames.key(target), "ref": ref,
            "_sql": True, "_columns": columns,
            "_target_columns": target_columns,
            "_constraint": constraint}


def remove_references(tables, refs, removed):
    """Remove a dependency and its FK badge, retaining other keys and FKs."""
    removed_ids = {id(ref) for ref in removed}
    refs[:] = [ref for ref in refs if id(ref) not in removed_ids]
    for ref in removed:
        for name in ref.get("_columns", [ref["via"]]):
            for col in tables.get(ref["from"], {}).get("columns", []):
                if sqlnames.key(col["name"]) != sqlnames.key(name):
                    continue
                if not any(other["from"] == ref["from"] and sqlnames.key(name) in
                           {sqlnames.key(value) for value in other.get("_columns", [other["via"]])}
                           for other in refs):
                    col["key"] = ",".join(key for key in col["key"].split(",") if key != "FK")
                constraint = ref.get("_constraint")
                if constraint and col.get("constraint"):
                    col["constraint"] = "; ".join(part for part in col["constraint"].split("; ")
                                                   if part != constraint) or None


def sql(path, text, tables, refs):
    text = sql_text(text)
    syntax = sql_text(text, hide_literals=True)
    events = [(m.start(), "create", m) for m in CREATE.finditer(syntax)]
    events += [(m.start(), "alter", m) for m in ALTER.finditer(syntax)]
    events += [(m.start(), "drop", m) for m in DROP.finditer(syntax)]
    # DDL-looking words within a quoted identifier are not statements.
    quoted, cursor = [], 0
    while cursor < len(syntax):
        end = quoted_end(syntax, cursor)
        if end is None:
            cursor += 1
        else:
            quoted.append((cursor, end))
            cursor = end
    events = [event for event in events if not any(a <= event[0] < b for a, b in quoted)]
    recognized = {event[0] for event in events}
    for candidate in re.finditer(r"\b(?:CREATE\s+(?:TEMP(?:ORARY)?\s+)?TABLE|ALTER\s+TABLE|DROP\s+TABLE)\b", syntax, re.I):
        if candidate.start() not in recognized and not any(a <= candidate.start() < b for a, b in quoted):
            warning(path, line_of(text, candidate.start()), "unsupported table statement")
    for _, kind, m in sorted(events, key=lambda e: e[0]):
        name = sqlnames.display(m.group(1))
        identity = sqlnames.key(name)
        if kind == "create":
            if identity in tables and re.search(r"\bIF\s+NOT\s+EXISTS\b", m.group(0), re.I):
                continue
            open_at = m.end() - 1
            end = closing(text, open_at)
            if end == len(text):
                warning(path, line_of(text, m.start()), "unclosed CREATE TABLE definition")
                continue
            body = text[open_at + 1:end]
            table = {"name": name, "ref": f"{path}:{line_of(text, m.start(1))}", "columns": []}
            tables[identity] = table
            refs[:] = [r for r in refs if r["from"] != identity]
            constraints = []
            for offset, part in split_top(body):
                stripped = part.strip()
                if not stripped:
                    continue
                at = open_at + 1 + offset + (len(part) - len(part.lstrip()))
                line = line_of(text, at)
                if TABLE_CONSTRAINT.match(stripped):
                    constraints.append((stripped, f"{path}:{line}"))
                    continue
                col, ref = column(stripped, path, line)
                if col:
                    table["columns"].append(col)
                    if ref:
                        refs.append(sql_reference(name, [col["name"]], ref[0], ref[1], col["ref"]))
                else:
                    warning(path, line, "unsupported CREATE TABLE element")
            for definition, location in constraints:
                table_constraint(definition, table, refs, name, location)
        elif kind == "alter":
            if identity not in tables:
                warning(path, line_of(text, m.start()), f"ALTER TABLE {name} has no exact table; search_path is not resolved")
                continue
            for offset, part in split_top(text[m.start(2):m.end(2)]):
                line = line_of(text, m.start(2) + offset + len(part) - len(part.lstrip()))
                alter(part.strip(), tables[identity], refs, name, path, line, tables)
        elif kind == "drop":
            if identity not in tables and not re.search(r"\bIF\s+EXISTS\b", m.group(0), re.I):
                warning(path, line_of(text, m.start()), f"DROP TABLE {name} has no exact table; search_path is not resolved")
            remove_references(tables, refs, [r for r in refs if identity in (r["from"], r["to"])])
            tables.pop(identity, None)


def alter(action, table, refs, name, path, line, tables):
    add = re.match(r"ADD\s+(?:COLUMN\s+)?(IF\s+NOT\s+EXISTS\s+)?(.*)", action, re.I | re.S)
    drop = re.fullmatch(r"DROP\s+(?:COLUMN\s+)?(?:IF\s+EXISTS\s+)?(" + sqlnames.PART + r")(?:\s+(CASCADE|RESTRICT))?", action, re.I)
    identity = sqlnames.key(name)
    if add:
        definition = add.group(2)
        definition_line = line + action.count("\n", 0, add.start(2))
        if TABLE_CONSTRAINT.match(definition):
            table_constraint(definition, table, refs, name, f"{path}:{definition_line}")
            return
        if re.match(r"(?:CONSTRAINT|PARTITION|PERIOD)\b", definition, re.I):
            warning(path, line, "unsupported ADD clause")
            return
        col, target = column(definition, path, definition_line)
        if col:
            if add.group(1) and any(sqlnames.key(c["name"]) == sqlnames.key(col["name"]) for c in table["columns"]):
                return
            table["columns"] = [c for c in table["columns"] if sqlnames.key(c["name"]) != sqlnames.key(col["name"])] + [col]
            refs[:] = [r for r in refs if not (r["from"] == identity and sqlnames.key(r["via"]) == sqlnames.key(col["name"]))]
            if target:
                refs.append(sql_reference(name, [col["name"]], target[0], target[1], col["ref"]))
            return
    elif drop:
        gone = sqlnames.key(drop.group(1))
        primary = [c["name"] for c in table["columns"] if "PK" in c["key"].split(",")]
        inbound = [r for r in refs if r["to"] == identity and r.get("_sql")
                   and gone in {sqlnames.key(c) for c in (r.get("_target_columns") or primary)}]
        if any(r["from"] != identity for r in inbound) and (drop.group(2) or "").upper() != "CASCADE":
            warning(path, line, "DROP COLUMN has dependent foreign keys without CASCADE; statement not applied")
            return
        outgoing = [r for r in refs if r["from"] == identity
                    and gone in {sqlnames.key(c) for c in r.get("_columns", [r["via"]])}]
        remove_references(tables, refs, inbound + outgoing)
        for constraint in list(table.get("_constraints", [])):
            if gone not in {sqlnames.key(c) for c in constraint["columns"]}:
                continue
            for col in table["columns"]:
                if sqlnames.key(col["name"]) in {sqlnames.key(c) for c in constraint["columns"]}:
                    if constraint["key"] == "PK":
                        col["key"] = ",".join(k for k in col["key"].split(",") if k != "PK")
                    col["constraint"] = "; ".join(p for p in (col.get("constraint") or "").split("; ")
                                                   if p != constraint["text"]) or None
            table["_constraints"].remove(constraint)
        table["columns"] = [c for c in table["columns"] if sqlnames.key(c["name"]) != gone]
        return
    warning(path, line, "unsupported ALTER TABLE clause")


def table_constraint(text, table, refs, name, ref):
    match = TABLE_CONSTRAINT.match(text)
    if not match:
        return
    kind = " ".join(match.group(1).upper().split())
    key = {"PRIMARY KEY": "PK", "FOREIGN KEY": "FK", "UNIQUE": "UK"}.get(kind)
    if key is None:
        path, line = ref.rsplit(":", 1)
        warning(path, line, f"{kind} table constraint is not represented")
        return
    path, line = ref.rsplit(":", 1)
    cols = identifier_list(text, match.end(), path, int(line))
    if cols is None:
        warning(path, line, "table constraint needs a supported column list")
        return
    names, first_column, _ = cols
    if key in ("PK", "UK") and len(names) > 1:
        table.setdefault("_constraints", []).append({"key": key, "columns": names, "text": text})
    for c in table["columns"]:
        if sqlnames.key(c["name"]) in {sqlnames.key(n) for n in names} and key:
            if key != "UK" or len(names) == 1:
                c["key"] = ",".join(sorted(set(filter(None, c["key"].split(","))) | {key}))
            if len(names) > 1:
                c["constraint"] = "; ".join(filter(None, [c.get("constraint"), text]))
            if key == "PK":
                c["nullable"] = False
    if key == "FK" and names:
        if len(names) > 1:
            path, line = ref.rsplit(":", 1)
            warning(path, line, "composite foreign key needs a manual relation")
        target = referenced_columns(text, path, int(line))
        if target:
            ref = f"{path}:{int(line) + text.count(chr(10), 0, first_column)}"
            refs.append(sql_reference(name, names, target[0], target[1], ref, text))


def prisma(path, text, tables, refs):
    models = {m.group(1) for m in PRISMA_MODEL.finditer(text)}
    for m in PRISMA_MODEL.finditer(text):
        model, body, base = m.group(1), m.group(2), m.start(2)
        mapped = re.search(r'@@map\(\s*"(\w+)"', body)
        table = {"name": model, "ref": f"{path}:{line_of(text, m.start())}", "columns": [],
                 "table": mapped.group(1) if mapped else None}
        compound_refs = []
        for f in PRISMA_FIELD.finditer(body):
            fname, ftype, many, optional, attrs = f.groups()
            line = line_of(text, base + f.start(1))
            if ftype in models:
                rel = re.search(r"fields:\s*\[([^]]+)\]", attrs)
                if rel and not many:
                    fields = [field.strip() for field in rel.group(1).split(",")]
                    if len(fields) > 1:
                        compound_refs.append((fields, attrs.strip()))
                        warning(path, line, "composite foreign key needs a manual relation")
                    else:
                        refs.append({"from": model.lower(), "via": fields[0], "to": ftype.lower(), "ref": f"{path}:{line}"})
                continue
            keys = [k for k, hit in (("PK", "@id" in attrs), ("UK", "@unique" in attrs)) if hit]
            default = re.search(r"@default\(((?:[^()]|\([^()]*\))*)\)", attrs)
            table["columns"].append({"name": fname, "type": ftype + ("[]" if many else ""), "nullable": bool(optional),
                                     "key": ",".join(keys), "default": default.group(1) if default else None,
                                     "constraint": None, "ref": f"{path}:{line}", "meaning": None, "tags": []})
        tables[model.lower()] = table
        for fields, constraint in compound_refs:
            for c in table["columns"]:
                if c["name"] in fields:
                    c["key"] = ",".join(filter(None, [c["key"], "FK"]))
                    c["constraint"] = constraint
        for compound in re.finditer(r"@@(id|unique)\(\s*\[([^]]+)\]", body):
            key = "PRIMARY KEY" if compound.group(1) == "id" else "UNIQUE"
            table_constraint(f"{key} ({compound.group(2)})", table, refs, model,
                             f"{path}:{line_of(text, base + compound.start())}")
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
                primary = kwarg(args, "primary_key") == "True"
                unique = kwarg(args, "unique") == "True"
                explicit_pk |= primary
                nullable = kwarg(args, "null") == "True" and not primary
                if kind in ("ForeignKey", "OneToOneField"):
                    target = re.match(r"\s*['\"]?(?:\w+\.)?(\w+)", args)
                    key = ",".join(k for k, hit in (("FK", True), ("UK", kind == "OneToOneField" or unique),
                                                    ("PK", primary)) if hit)
                    columns.append(col(f"{fname}_id", "integer", path, line, nullable,
                                       key, field=fname))
                    if target:
                        refs.append({"from": m.group(1).lower(), "via": f"{fname}_id", "to": target.group(1).lower(),
                                     "ref": f"{path}:{line}"})
                    continue
                key = "PK" if primary else "UK" if unique else ""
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
                primary = kwarg(args, "primary_key") == "True"
                nullable_arg = kwarg(args, "nullable")
                if primary:
                    nullable = False
                elif nullable_arg in ("True", "False"):
                    nullable = nullable_arg == "True"
                elif kind == "mapped_column" and annotation:
                    nullable = "Optional" in annotation or "None" in annotation
                else:
                    nullable = True
                key = ",".join(k for k, hit in (("PK", primary), ("FK", fk),
                                                ("UK", kwarg(args, "unique") == "True")) if hit)
                columns.append(col(fname, ctype, path, line, nullable, key, kwarg(args, "default")))
                if fk:
                    refs.append({"from": name.lower(), "via": fname, "to": fk.group(1).lower(), "ref": f"{path}:{line}"})
            tables[name.lower()] = {"name": name, "ref": f"{path}:{line_of(text, body_start + tablename.start(1))}",
                                    "columns": columns}


TS_ENTITY = re.compile(r"@Entity\(\s*(?:['\"](\w+)['\"])?[^)]*\)\s*(?:export\s+)?(?:default\s+)?class\s+(\w+)[^{]*\{")
TS_DECORATOR = re.compile(r"@(\w+)\s*\(")
TS_PROPERTY = re.compile(r"(\w+)[!?]?\s*:\s*([\w\[\]<>|\s]+?)\s*[;=]")
TS_COLUMNS = {"PrimaryGeneratedColumn", "PrimaryColumn", "Column", "CreateDateColumn",
              "UpdateDateColumn", "ManyToOne", "OneToOne"}


def ts_closing(text, start):
    """Match a decorator call's parentheses, respecting JavaScript string escapes."""
    depth, quote, i = 0, None, start
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "'\"`":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def decorated_properties(body):
    """Yield a property's whole decorator block, independent of decorator order."""
    cursor = 0
    while match := TS_DECORATOR.search(body, cursor):
        decorators = []
        while match:
            end = ts_closing(body, match.end() - 1)
            if end is None:
                return
            decorators.append((match.group(1), body[match.end():end]))
            cursor = end + 1
            while cursor < len(body):
                if body[cursor].isspace():
                    cursor += 1
                elif body.startswith("//", cursor):
                    end = body.find("\n", cursor + 2)
                    cursor = len(body) if end < 0 else end
                elif body.startswith("/*", cursor):
                    end = body.find("*/", cursor + 2)
                    cursor = len(body) if end < 0 else end + 2
                else:
                    break
            match = TS_DECORATOR.match(body, cursor)
        prop = TS_PROPERTY.match(body, cursor)
        if prop:
            yield decorators, prop
            cursor = prop.end()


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
        for decorators, prop_match in decorated_properties(body):
            column_decorator = next(((name, args) for name, args in decorators if name in TS_COLUMNS), None)
            if column_decorator is None:
                continue
            deco, args = column_decorator
            prop, tstype = prop_match.groups()
            line = line_of(text, m.end() + prop_match.start(1))
            nullable = "nullable: true" in args
            if deco in ("ManyToOne", "OneToOne"):
                join_args = next((value for name, value in decorators if name == "JoinColumn"), None)
                if deco == "OneToOne" and join_args is None:
                    # Only the owning side stores the foreign key.
                    continue
                target = re.search(r"=>\s*(\w+)", args)
                join = re.search(r"\bname:\s*['\"](\w+)", join_args or "")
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
    unique_columns = {}
    for key, table in tables.items():
        primary = {c["name"] for c in table["columns"] if "PK" in c["key"].split(",")}
        unique_columns[key] = {c["name"] for c in table["columns"] if "UK" in c["key"].split(",")}
        if len(primary) == 1:
            unique_columns[key].update(primary)
    for r in refs:
        if r.get("_sql") and (r["from"] not in ids or r["to"] not in ids):
            path, line = r["ref"].rsplit(":", 1)
            warning(path, line, f"foreign key target {r['to']} has no exact table; search_path is not resolved")
            continue
        if r.get("_sql") and r.get("_target_columns"):
            target_columns = {sqlnames.key(c["name"]) for c in tables[r["to"]]["columns"]}
            if any(sqlnames.key(c) not in target_columns for c in r["_target_columns"]):
                path, line = r["ref"].rsplit(":", 1)
                warning(path, line, "foreign key names an unavailable target column")
                continue
        if len(r.get("_columns", [])) > 1:
            continue
        if r["from"] in ids and r["to"] in ids and (r["from"], r["via"], r["to"]) not in seen:
            seen.add((r["from"], r["via"], r["to"]))
            relations.append({"id": f"K-{len(relations) + 1:03d}", "from": ids[r["from"]], "to": ids[r["to"]],
                              "kind": "one-to-one" if r["via"] in unique_columns[r["from"]] else "many-to-one",
                              "via": r["via"], "label": None, "ref": r["ref"], "tags": []})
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
        target = output.file(args.out, repo.root) if args.out else None
    except (GitError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    entities, relations = extract(repo, args.path)
    text = json.dumps({"entities": entities, "relations": relations}, ensure_ascii=False, indent=2) + "\n"
    if target:
        target.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    columns = sum(len(e["columns"]) for e in entities)
    print(f"{len(entities)} entities, {columns} columns, {len(relations)} relations at {repo.revision[:12]}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
