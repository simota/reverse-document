#!/usr/bin/env python3
"""What changed between two restorations of the same system.

    compare.py <old-out> <new-out> [--out FILE.md]

Pairs entries by content, not by id (ids are renumbered between runs): claims by
statement, conflicts by summary, gaps by question, and model elements by their
natural keys. References are resolved to those keys before comparing attributes,
including columns, API contracts, permissions, relations and transitions. Source
locations and captured-image filenames are not specification changes. Sequence
steps retain their order; named collections and reference sets do not.

A missing conflict or gap is only reported as absent, never as resolved. A
duplicate natural key is ambiguous and fails instead of hiding an entry. The
language follows the newer ledger. Use it to fill a revision history entry or
the change list sent with a new version of the documents.
"""
import argparse
import json
import sys
from pathlib import Path

import output
from model import response_body_problems

TEXT = {
    "en": {"title": "Changes between restorations", "from": "From", "to": "To", "claims": "Statements",
           "added": "Added", "removed": "Removed", "regraded": "Strength changed", "conflicts_new": "New conflicts",
           "conflicts_gone": "Conflicts no longer found", "gaps_new": "New open points", "gaps_gone": "Open points no longer found",
           "elements": "Model", "details": "Record details", "absent": "not recorded", "none": "No changes.",
           "absence_note": "Absence does not establish a resolution; the scope or wording may have changed."},
    "ja": {"title": "復元結果の差分", "from": "比較元", "to": "比較先", "claims": "記述",
           "added": "追加", "removed": "削除", "regraded": "根拠の強さの変化", "conflicts_new": "新たな食い違い",
           "conflicts_gone": "見つからなくなった食い違い", "gaps_new": "新たな未解決点", "gaps_gone": "見つからなくなった未解決点",
           "elements": "モデル", "details": "記録内容の変更", "absent": "記録なし", "none": "変更はありません。",
           "absence_note": "記載がなくなったことは解決を意味しません。対象範囲や表現が変わった可能性があります。"},
}
MODEL = ("actors", "entities", "screens", "endpoints", "features", "jobs", "events",
         "sequences", "machines", "relations", "transitions", "permissions")
REFERENCE_FIELDS = {
    "machines": {"entity"}, "relations": {"from", "to"},
    "transitions": {"from", "to"}, "permissions": {"role", "target"},
}
REFERENCE_LISTS = {"features": {"screens", "endpoints", "sequences"}}
# These collections have their own natural keys. Sequence steps are deliberately
# absent: exchanging two steps changes the process even if their contents match.
CHILDREN = {
    "entities": {"columns": ("name",)}, "screens": {"items": ("name",)},
    "machines": {"states": ("name",), "transitions": ("from", "to", "event")},
    "endpoints": {"request": ("in", "name"), "responses": ("status",)},
    "events": {"payload": ("name",)},
}
# Match the optional values that the model and renderers treat as unrecorded.
# Do not apply this to arbitrary fields: a column's explicit SQL default null,
# for example, must remain distinct from an omitted default.
OPTIONAL_TEXT = {
    "relations": ("via", "label"), "screens": ("route",),
    "transitions": ("condition",), "features": ("label", "description"),
    "permissions": ("condition",), "sequences": ("description",),
    "entities.columns": ("key", "constraint", "meaning", "field"),
    "endpoints": ("auth",), "endpoints.request": ("type", "description"),
    "endpoints.responses": ("meaning",), "events": ("description", "producer", "consumer"),
    "events.payload": ("type", "description"),
    "jobs": ("schedule", "trigger", "inputs", "outputs", "on_failure"),
}
NULL_COLLECTIONS = {"endpoints": {"request", "responses"}, "events": {"payload"}}
PROVENANCE = {"id", "ref", "sources", "covers", "image"}
MISSING = object()


def norm(text):
    return " ".join(str(text or "").split())


def load(out):
    path = Path(out) / "ledger.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    validate(data)
    meta = data.get("meta")
    if not isinstance(meta, dict) or not isinstance(meta.get("revision"), str) or not meta["revision"].strip():
        raise ValueError(f"{path}: meta.revision must be a nonempty string")
    if "lang" in meta and not isinstance(meta["lang"], str):
        raise ValueError(f"{path}: meta.lang must be a string")
    return data


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("ledger must be a JSON object")
    for name in ("claims", "conflicts", "gaps", *MODEL):
        entries = data.get(name, [])
        if not isinstance(entries, list) or any(not isinstance(e, dict) for e in entries):
            raise ValueError(f"{name} must be an array of objects")


def by(entries, key, context):
    result = {}
    for entry in entries:
        k = key(entry)
        if k in result:
            raise ValueError(f"{context}: ambiguous natural key {k!r}; give the entries distinct identities")
        result[k] = entry
    return result


def fields(entry, names, context):
    values = tuple(entry.get(n) for n in names)
    if any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError(f"{context}: {', '.join(names)} must be nonempty strings")
    return values


def resolved(value, references):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("model references must be strings or null")
    # Comparing partial restorations is useful too. Keep an unresolved reference
    # visible instead of treating two different missing targets as the same one.
    return references.get(value, f"unresolved[{value}]")


def natural_key(array, entry, references):
    if array == "screens":
        return fields(entry, ("route",) if entry.get("route") else ("name",), array)
    if array == "endpoints":
        return fields(entry, ("method", "path"), array)
    if array == "events":
        return fields(entry, ("name", "direction", "channel"), array)
    if array in ("relations", "transitions", "permissions"):
        names = {"relations": ("from", "to", "via"), "transitions": ("from", "to", "trigger"),
                 "permissions": ("role", "target")}[array]
        values = []
        for name in names:
            if name in REFERENCE_FIELDS[array]:
                values.append(resolved(entry.get(name), references))
            elif name == "via" and entry.get(name) in (None, ""):
                values.append(None)
            else:
                values.append(fields(entry, (name,), array)[0])
        return tuple(values)
    return fields(entry, ("name",), array)


def reference_map(data):
    references = {}

    def add(entry, array, key):
        if "id" not in entry:
            return
        identifier = entry["id"]
        if not isinstance(identifier, str) or not identifier:
            raise ValueError(f"{array}: id must be a nonempty string")
        if identifier in references:
            raise ValueError(f"duplicate id {identifier!r}")
        references[identifier] = array + json.dumps(key, ensure_ascii=False, separators=(",", ":"))

    for array, field in (("claims", "statement"), ("conflicts", "summary"), ("gaps", "question")):
        for entry in data.get(array, []):
            add(entry, array, [norm(fields(entry, (field,), array)[0])])
    # The final three arrays refer only to the preceding model arrays.
    for array in MODEL:
        entries = by(data.get(array, []), lambda e: natural_key(array, e, references), array)
        for key, entry in entries.items():
            add(entry, array, key)
    return references


def semantic(entry, array, references):
    entry = dict(entry)
    if array == "endpoints.responses":
        problems = response_body_problems(entry, array)
        if problems:
            raise ValueError("; ".join(problems))
        if entry.get("content") == {}:
            del entry["content"]
    for field in OPTIONAL_TEXT.get(array, ()):
        if entry.get(field) in (None, ""):
            entry[field] = None
    for field in ("tags", *REFERENCE_LISTS.get(array, ())):
        if entry.get(field) is None:
            entry[field] = []
    if array == "features" and entry.get("crud") is None:
        entry["crud"] = {}
    for field in CHILDREN.get(array, {}):
        if field not in entry or (field in NULL_COLLECTIONS.get(array, ()) and entry[field] is None):
            entry[field] = []
    if array == "sequences":
        entry.setdefault("steps", [])
    if array == "actors" and entry.get("direction") is None:
        entry["direction"] = "in" if entry.get("kind") == "person" else "out"
    if array == "machines":
        entry.setdefault("entity", None)
    if array == "transitions":
        entry.setdefault("from", None)
    if array == "machines.states" and entry.get("label") in (None, ""):
        entry["label"] = entry.get("name")
    for field in {"entities.columns": ("nullable", "implicit"), "endpoints.request": ("required",)}.get(array, ()):
        if entry.get(field) is None:
            entry[field] = False
    result = {}
    for field, value in entry.items():
        if field in PROVENANCE:
            continue
        if field in REFERENCE_FIELDS.get(array, set()):
            value = resolved(value, references)
        elif field == "tags" or field in REFERENCE_LISTS.get(array, set()):
            if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
                raise ValueError(f"{array}.{field} must be an array of references")
            value = sorted({resolved(v, references) for v in value})
        elif array == "features" and field == "crud":
            if not isinstance(value, dict) or any(not isinstance(v, str) for v in value.values()):
                raise ValueError("features.crud must map entity ids to operation strings")
            value = {resolved(k, references): "".join(sorted(set(v))) for k, v in value.items()}
        elif field in CHILDREN.get(array, {}):
            if not isinstance(value, list) or any(not isinstance(v, dict) for v in value):
                raise ValueError(f"{array}.{field} must be an array of objects")
            key_fields = CHILDREN[array][field]
            def child_key(child):
                if field == "responses" and type(child.get("status")) is int:
                    child = {**child, "status": str(child["status"])}
                return fields(child, key_fields, f"{array}.{field}")
            children = by(value, child_key, f"{array}.{field}")
            value = {(key[0] if len(key) == 1 else json.dumps(key, ensure_ascii=False)):
                     semantic(child, f"{array}.{field}", references) for key, child in children.items()}
        elif array == "sequences" and field == "steps":
            if not isinstance(value, list) or any(not isinstance(v, dict) for v in value):
                raise ValueError("sequences.steps must be an array of objects")
            value = [semantic(step, "step", references) for step in value]
        result[field] = value
    if array == "step":
        result.setdefault("kind", "call")
    return result


def changed_fields(old, new, path=""):
    if isinstance(old, dict) and isinstance(new, dict):
        result = []
        for key in sorted(old.keys() | new.keys()):
            where = f"{path}.{key}" if path else key
            result.extend(changed_fields(old.get(key, MISSING), new.get(key, MISSING), where))
        return result
    if isinstance(old, list) and isinstance(new, list):
        result = []
        for index in range(max(len(old), len(new))):
            result.extend(changed_fields(old[index] if index < len(old) else MISSING,
                                         new[index] if index < len(new) else MISSING, f"{path}[{index + 1}]"))
        return result
    # bool is an int subclass, but JSON true and 1 do not express the same rule.
    return [] if type(old) is type(new) and old == new else [(path, old, new)]


def diff(old, new):
    validate(old)
    validate(new)
    result = {}
    def index(data, array, field):
        return by(data.get(array, []), lambda e: norm(fields(e, (field,), array)[0]), array)

    oc, nc = index(old, "claims", "statement"), index(new, "claims", "statement")
    result["added"] = [nc[k] for k in nc if k not in oc]
    result["removed"] = [oc[k] for k in oc if k not in nc]
    result["regraded"] = [(oc[k], nc[k]) for k in nc if k in oc and oc[k].get("grade") != nc[k].get("grade")]
    od, nd = index(old, "conflicts", "summary"), index(new, "conflicts", "summary")
    result["conflicts_new"] = [nd[k] for k in nd if k not in od]
    result["conflicts_gone"] = [od[k] for k in od if k not in nd]
    og, ng = index(old, "gaps", "question"), index(new, "gaps", "question")
    result["gaps_new"] = [ng[k] for k in ng if k not in og]
    result["gaps_gone"] = [og[k] for k in og if k not in ng]
    details = []
    for array, before, after, names in (
            ("claims", oc, nc, ("doc", "reasoning", "change", "before")),
            ("conflicts", od, nd, ("reading",)), ("gaps", og, ng, ("doc", "statement", "why", "ask"))):
        for key in after:
            if key in before:
                changes = changed_fields({k: before[key][k] for k in names if k in before[key]},
                                         {k: after[key][k] for k in names if k in after[key]})
                if changes:
                    details.append((array, key, changes))
    result["details"] = details
    elements = []
    old_refs, new_refs = reference_map(old), reference_map(new)
    for array in MODEL:
        o = {k: semantic(e, array, old_refs) for k, e in
             by(old.get(array, []), lambda e: natural_key(array, e, old_refs), array).items()}
        n = {k: semantic(e, array, new_refs) for k, e in
             by(new.get(array, []), lambda e: natural_key(array, e, new_refs), array).items()}
        elements += [("+", array, k, None) for k in n if k not in o]
        elements += [("-", array, k, None) for k in o if k not in n]
        for k in n:
            if k in o:
                changes = changed_fields(o[k], n[k])
                if changes:
                    elements.append(("~", array, k, changes))
    result["elements"] = elements
    return result


def prose(value):
    """Keep source text on one line without letting it become Markdown or HTML."""
    text = norm(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for char in "\\`*_[]":
        text = text.replace(char, "\\" + char)
    return text


def code(value):
    value = str(value).replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")
    fence = "`"
    while fence in value:
        fence += "`"
    return f"{fence} {value} {fence}" if "`" in value else f"{fence}{value}{fence}"


def shown(value, t, gap_refs=None, path=""):
    if value is MISSING:
        return t["absent"]
    if gap_refs:
        def display(v, field):
            if isinstance(v, dict):
                return {k: display(item, k) for k, item in v.items()}
            if isinstance(v, list):
                return [display(item, field) for item in v]
            if isinstance(v, str) and (field == "tags" or field.startswith("tags[")):
                return gap_refs.get(v, v)
            return v
        value = display(value, path.rsplit(".", 1)[-1])
    return code(json.dumps(value, ensure_ascii=False, sort_keys=True))


def markdown(old, new, result):
    t = TEXT.get(new["meta"].get("lang"), TEXT["en"])
    out = [f"# {t['title']}", "", f"- {t['from']}: {code(old['meta'].get('revision'))}",
           f"- {t['to']}: {code(new['meta'].get('revision'))}", ""]
    empty = True
    for key in ("added", "removed"):
        if result[key]:
            empty = False
            out += [f"## {t['claims']}: {t[key]}", ""] + [f"- {prose(c.get('statement'))} ({prose(c.get('grade'))})" for c in result[key]] + [""]
    if result["regraded"]:
        empty = False
        out += [f"## {t['regraded']}", ""] + [f"- {prose(n.get('statement'))}: {prose(o.get('grade'))} → {prose(n.get('grade'))}"
                                               for o, n in result["regraded"]] + [""]
    for key in ("conflicts_new", "conflicts_gone", "gaps_new", "gaps_gone"):
        if result[key]:
            empty = False
            out += [f"## {t[key]}", ""]
            for entry in result[key]:
                if key.startswith("gaps_"):
                    label = code(entry["id"]) + " " if entry.get("id") else ""
                    out.append(f"- {label}{prose(entry.get('statement') or entry.get('why') or t['absent'])}")
                else:
                    out.append(f"- {prose(entry['summary'])}")
            out.append("")
            if key.endswith("_gone"):
                out += [t["absence_note"], ""]
    if result["details"]:
        empty = False
        out += [f"## {t['details']}", ""]
        gap_labels = {norm(g["question"]): g.get("id") or g.get("statement") or g.get("doc") or t["absent"]
                      for g in new.get("gaps", [])}
        for array, key, changes in result["details"]:
            if array == "gaps":
                key = gap_labels[key]
            for path, before, after in changes:
                out.append(f"- {array} {code(key)} {code(path)}: {shown(before, t)} → {shown(after, t)}")
        out.append("")
    if result["elements"]:
        empty = False
        out += [f"## {t['elements']}", ""]
        def gap_refs(data):
            return {"gaps" + json.dumps([norm(g["question"])], ensure_ascii=False):
                    " ".join(filter(None, (g.get("id"), g.get("statement") or g.get("why"))))
                    for g in data.get("gaps", [])}
        old_gaps, new_gaps = gap_refs(old), gap_refs(new)
        for sign, array, key, extra in result["elements"]:
            name = " / ".join(str(part) if part is not None else "∅" for part in key)
            if sign == "~":
                for path, before, after in extra:
                    out.append(f"- ~ {array} {code(name)} {code(path)}: "
                               f"{shown(before, t, old_gaps, path)} → {shown(after, t, new_gaps, path)}")
            else:
                out.append(f"- {sign} {array} {code(name)}")
        out.append("")
    if empty:
        out += [t["none"], ""]
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        old, new = load(args.old), load(args.new)
        text = markdown(old, new, diff(old, new))
        if args.out:
            target = Path(args.out)
            for source in (Path(args.old) / "ledger.json", Path(args.new) / "ledger.json"):
                if target.resolve() == source.resolve() or (target.exists() and target.samefile(source)):
                    raise ValueError("--out must not overwrite an input ledger")
            target = output.file(target, [old["meta"].get("repo"), new["meta"].get("repo")])
            target.write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
