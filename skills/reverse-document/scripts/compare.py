#!/usr/bin/env python3
"""What changed between two restorations of the same system.

    compare.py <old-out> <new-out> [--out FILE.md]

Pairs entries by content, not by id (ids are renumbered between runs): claims by
statement, conflicts by summary, gaps by question, and model elements by their
natural key (a table's name, a screen's route, an endpoint's method and path, a
feature's, job's or event's name). Lists what was added, removed or regraded,
which conflicts were resolved and which gaps closed, and the columns that came
or went. The language follows the newer ledger. Use it to fill a revision
history entry or the change list sent with a new version of the documents.
"""
import argparse
import json
import sys
from pathlib import Path

TEXT = {
    "en": {"title": "Changes between restorations", "from": "From", "to": "To", "claims": "Statements",
           "added": "Added", "removed": "Removed", "regraded": "Strength changed", "conflicts_new": "New conflicts",
           "conflicts_gone": "Conflicts no longer found", "gaps_new": "New open points", "gaps_gone": "Open points answered",
           "elements": "Model", "columns": "columns", "none": "No changes."},
    "ja": {"title": "復元結果の差分", "from": "比較元", "to": "比較先", "claims": "記述",
           "added": "追加", "removed": "削除", "regraded": "根拠の強さの変化", "conflicts_new": "新たな食い違い",
           "conflicts_gone": "見つからなくなった食い違い", "gaps_new": "新たな未解決点", "gaps_gone": "答えが出た未解決点",
           "elements": "モデル", "columns": "カラム", "none": "変更はありません。"},
}
KEYS = {
    "entities": lambda e: e.get("name", "").lower(),
    "screens": lambda v: v.get("route") or v.get("name"),
    "endpoints": lambda n: f"{n.get('method')} {n.get('path')}",
    "features": lambda f: f.get("name"),
    "jobs": lambda j: j.get("name"),
    "events": lambda b: b.get("name"),
    "sequences": lambda q: q.get("name"),
    "machines": lambda m: m.get("name"),
}


def norm(text):
    return " ".join(str(text or "").split())


def load(out):
    return json.loads((Path(out) / "ledger.json").read_text(encoding="utf-8"))


def by(entries, key):
    return {key(e): e for e in entries}


def diff(old, new):
    result = {}
    oc, nc = by(old.get("claims", []), lambda c: norm(c.get("statement"))), by(new.get("claims", []), lambda c: norm(c.get("statement")))
    result["added"] = [nc[k] for k in nc if k not in oc]
    result["removed"] = [oc[k] for k in oc if k not in nc]
    result["regraded"] = [(oc[k], nc[k]) for k in nc if k in oc and oc[k].get("grade") != nc[k].get("grade")]
    od, nd = by(old.get("conflicts", []), lambda d: norm(d.get("summary"))), by(new.get("conflicts", []), lambda d: norm(d.get("summary")))
    result["conflicts_new"] = [nd[k] for k in nd if k not in od]
    result["conflicts_gone"] = [od[k] for k in od if k not in nd]
    og, ng = by(old.get("gaps", []), lambda g: norm(g.get("question"))), by(new.get("gaps", []), lambda g: norm(g.get("question")))
    result["gaps_new"] = [ng[k] for k in ng if k not in og]
    result["gaps_gone"] = [og[k] for k in og if k not in ng]
    elements = []
    for array, key in KEYS.items():
        o, n = by(old.get(array, []), key), by(new.get(array, []), key)
        elements += [("+", array, k, None) for k in n if k not in o]
        elements += [("-", array, k, None) for k in o if k not in n]
        if array == "entities":
            for k in n.keys() & o.keys():
                before = {c["name"] for c in o[k].get("columns", [])}
                after = {c["name"] for c in n[k].get("columns", [])}
                if before != after:
                    elements.append(("~", array, k, (sorted(after - before), sorted(before - after))))
    result["elements"] = elements
    return result


def markdown(old, new, result):
    t = TEXT.get(new["meta"].get("lang"), TEXT["en"])
    out = [f"# {t['title']}", "", f"- {t['from']}: `{old['meta'].get('revision')}`",
           f"- {t['to']}: `{new['meta'].get('revision')}`", ""]
    empty = True
    for key in ("added", "removed"):
        if result[key]:
            empty = False
            out += [f"## {t['claims']}: {t[key]}", ""] + [f"- {c.get('statement')} ({c.get('grade')})" for c in result[key]] + [""]
    if result["regraded"]:
        empty = False
        out += [f"## {t['regraded']}", ""] + [f"- {n.get('statement')}: {o.get('grade')} → {n.get('grade')}"
                                               for o, n in result["regraded"]] + [""]
    for key, field in (("conflicts_new", "summary"), ("conflicts_gone", "summary"), ("gaps_new", "question"), ("gaps_gone", "question")):
        if result[key]:
            empty = False
            out += [f"## {t[key]}", ""] + [f"- {x.get(field)}" for x in result[key]] + [""]
    if result["elements"]:
        empty = False
        out += [f"## {t['elements']}", ""]
        for sign, array, key, extra in result["elements"]:
            if sign == "~":
                added, removed = extra
                parts = [f"+{c}" for c in added] + [f"-{c}" for c in removed]
                out.append(f"- ~ {array} `{key}` {t['columns']}: {' '.join(parts)}")
            else:
                out.append(f"- {sign} {array} `{key}`")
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
    old, new = load(args.old), load(args.new)
    text = markdown(old, new, diff(old, new))
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
