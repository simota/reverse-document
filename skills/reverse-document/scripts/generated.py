"""The documents generated from the model: spec/database.md and spec/screens.md, and the diagrams."""
import json

import diagrams
import output
from labels import source_ref
from model import ACTOR_KINDS, RELATION_KINDS, status, tag_text

JSON_LINE_SEPARATORS = {0x85: r"\u0085", 0x2028: r"\u2028", 0x2029: r"\u2029"}


def cell(value):
    return str(value if value not in (None, "") else "—").replace("|", "\\|").replace("\n", " ")


def code(value):
    return f"`{value}`" if value not in (None, "") else "—"


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]
    return out


def resolvable(data):
    """The model with every reference that does not resolve left out; check reports those."""
    entities = {e["id"] for e in data.get("entities", [])}
    screens = {v["id"] for v in data.get("screens", [])}
    machines = []
    for m in data.get("machines", []):
        states = {s.get("name") for s in m.get("states", [])} | {"[*]"}
        machines.append({**m, "transitions": [t for t in m.get("transitions", [])
                                              if t.get("from") in states and t.get("to") in states]})
    charts = []
    for c in data.get("charts", []):
        steps = {s.get("name") for s in c.get("steps", [])}
        charts.append({**c, "links": [link for link in c.get("links", [])
                                      if link.get("from") in steps and link.get("to") in steps]})
    return {**data, "machines": machines, "charts": charts,
            "relations": [r for r in data.get("relations", []) if r.get("from") in entities and r.get("to") in entities
                          and r.get("kind") in RELATION_KINDS],
            "transitions": [t for t in data.get("transitions", [])
                            if t.get("to") in screens and (t.get("from") is None or t.get("from") in screens)],
            "actors": [a for a in data.get("actors", []) if a.get("kind") in ACTOR_KINDS],
            "sequences": [{**q, "steps": [st for st in q.get("steps", [])
                                          if st.get("from") in (q.get("participants") or [])
                                          and st.get("to") in (q.get("participants") or [])]}
                          for q in data.get("sequences", [])]}


def diagram_set(data):
    """{file name: (kind, element)} for every diagram the model calls for."""
    names = {}
    if data.get("actors"):
        names["context.svg"] = ("context", None)
    if data.get("entities"):
        names["er.svg"] = ("er", None)
    if data.get("screens"):
        names["screens.svg"] = ("screens", None)
    for m in data.get("machines", []):
        names[output.filename(f"state-{m['id']}.svg")] = ("machine", m)
    for q in data.get("sequences", []):
        names[output.filename(f"sequence-{q['id']}.svg")] = ("sequence", q)
    for c in data.get("charts", []):
        names[output.filename(f"chart-{c['id']}.svg")] = ("chart", c)
    return names


def screen_pages(data, claims, t, box):
    """The screen transition diagram as drawings that each fit box (width, height), for the deck, which shows no ids."""
    if not data.get("screens"):
        return []
    data = resolvable(data)
    return diagrams.screens(data["screens"], data.get("transitions", []), lambda tags: status(tags, claims), t, "", box,
                            ids=False)


def write_diagrams(out, data, claims, t, stamp):
    folder = output.directory(out, data.get("meta", {}).get("repo")) / "diagrams"
    data = resolvable(data)
    def traced(tags):
        return status(tags, claims)

    wanted = diagram_set(data)
    stale = [path for path in folder.glob("*.svg") if path.name not in wanted]
    output.directory(folder)
    for path in [*(folder / name for name in wanted), *stale]:
        output.file(path)
    folder.mkdir(parents=True, exist_ok=True)
    inline = {}
    for name in sorted(wanted):
        kind, element = wanted[name]
        if kind == "context":
            svg = diagrams.context(data["meta"].get("title") or data["meta"]["scope"], data["actors"], traced, t, stamp)
        elif kind == "er":
            svg = diagrams.er(data["entities"], data.get("relations", []), traced, t, stamp)
        elif kind == "screens":
            svg = diagrams.screens(data["screens"], data.get("transitions", []), traced, t, stamp)
        elif kind == "sequence":
            svg = diagrams.sequence(element, traced, t, stamp)
        elif kind == "chart":
            svg = diagrams.chart(element, traced, t, stamp)
        else:
            svg = diagrams.machine(element, traced, t, stamp)
        (folder / name).write_text(svg.replace('<a href="#', '<a href="../report.html#'), encoding="utf-8")
        inline[name] = svg.replace(stamp + "\n", "", 1)
    for path in stale:
        path.unlink()
    return inline


def machine_section(m, claims, t, level="###"):
    out = [f"{level} {t['states']}: {m['name']}", "", f"![{m['name']}](../diagrams/state-{m['id']}.svg)", ""]
    out += table([t["col_name"], t["col_desc"], t["col_tags"]],
                 [(code(s["name"]), s.get("label") or s["name"], tag_text(s.get("tags"), claims))
                  for s in m.get("states", [])])
    out.append("")
    out += table([t["col_from"], t["col_to"], t["col_event"], t["col_tags"]],
                 [(code(tr["from"]), code(tr["to"]), tr.get("event"), tag_text(tr.get("tags"), claims))
                  for tr in m.get("transitions", [])])
    return out + [""]


def database_md(data, claims, t, titles, stamp):
    data = resolvable(data)
    entities, relations = data.get("entities", []), data.get("relations", [])
    by_id = {e["id"]: e for e in entities}
    machines = data.get("machines", [])
    out = [f"# {titles['database']}", "", stamp, f"<!-- {t['generated']} -->", "",
           f"## {t['er']}", "", f"![{t['er']}](../diagrams/er.svg)", "", f"## {t['tables']}", ""]
    out += table([t["col_table"], t["col_name"], t["col_desc"], t["col_tags"]],
                 [(code(e["name"]), e.get("label"), e.get("description"), tag_text(e.get("tags"), claims))
                  for e in entities])
    for e in entities:
        out += ["", f"## {code(e['name'])} {e.get('label') or ''}".rstrip(), "",
                f"{e.get('description') or ''} {tag_text(e.get('tags'), claims)}".strip(), "",
                f"- {t['defined_at']}: {code(e.get('ref'))}", ""]
        rows = []
        for i, c in enumerate(e.get("columns", []), 1):
            evidence = tag_text(c.get("tags"), claims) or t["definition_only"]
            rows.append((i, code(c["name"]), code(c.get("type")), t["yes"] if c.get("nullable") else t["no"],
                         c.get("key"), code(c.get("default")), code(c.get("constraint")), c.get("meaning"),
                         f"{evidence} {code(c.get('ref'))}"))
        out += table(["#", t["col_column"], t["col_type"], t["col_null"], t["col_key"], t["col_default"],
                      t["col_constraint"], t["col_meaning"], t["col_tags"]], rows)
        mine = [r for r in relations if e["id"] in (r["from"], r["to"])]
        if mine:
            out += ["", f"### {t['relations']}", ""]
            rows = []
            for r in mine:
                other = by_id[r["to"] if r["from"] == e["id"] else r["from"]]
                near, far = r["kind"].split("-to-")
                kind = f"{'N' if near == 'many' else '1'}:{'N' if far == 'many' else '1'}"
                if r["to"] == e["id"] and r["from"] != e["id"]:
                    kind = ":".join(reversed(kind.split(":")))
                rows.append((code(other["name"]), kind, code(r.get("via")), r.get("label"),
                             tag_text(r.get("tags"), claims) or t["definition_only"]))
            out += table([t["col_target"], t["col_kind"], t["col_via"], t["col_desc"], t["col_tags"]], rows)
        for m in machines:
            if m.get("entity") == e["id"]:
                out += [""] + machine_section(m, claims, t)
    others = [m for m in machines if m.get("entity") not in by_id]
    if others:
        out += ["", f"## {t['other_machines']}", ""]
        for m in others:
            out += machine_section(m, claims, t)
    return "\n".join(out).rstrip() + "\n"


def screens_md(data, claims, sources, t, titles, stamp):
    data = resolvable(data)
    screens, transitions = data.get("screens", []), data.get("transitions", [])
    by_id = {v["id"]: v for v in screens}
    out = [f"# {titles['screens']}", "", stamp, f"<!-- {t['generated']} -->", "",
           f"## {t['screen_flow']}", "", f"![{t['screen_flow']}](../diagrams/screens.svg)", ""]
    entries = [tr for tr in transitions if tr.get("from") is None]
    if entries:
        out += [f"- {t['entry']} → {by_id[tr['to']]['name']}: {tr['trigger']} {tag_text(tr.get('tags'), claims)}"
                for tr in entries] + [""]
    out += [f"## {t['screen_list']}", ""]
    out += table(["ID", t["col_screen"], t["col_route"], t["col_purpose"], t["col_tags"]],
                 [(v["id"], v["name"], code(v.get("route")), v.get("purpose"), tag_text(v.get("tags"), claims))
                  for v in screens])
    for v in screens:
        refs = ", ".join(code(source_ref(sources[s], data["meta"], t)) for s in v.get("sources", []) if s in sources)
        out += ["", f"## {v['id']} {v['name']}", "", f"{v.get('purpose')} {tag_text(v.get('tags'), claims)}", "",
                f"- {t['col_route']}: {code(v.get('route'))}", f"- {t['implemented_in']}: {refs or '—'}", ""]
        if v.get("image"):
            out += [f"![{t['image']}: {v['name']}](../{v['image']})", ""]
        if v.get("items"):
            out += [f"### {t['items']}", ""]
            out += table([t["col_item"], t["col_item_kind"], t["col_spec"], t["col_tags"]],
                         [(i["name"], t["item_kinds"].get(i.get("kind"), i.get("kind")), i.get("spec"),
                           tag_text(i.get("tags"), claims)) for i in v["items"]])
            out.append("")
        outgoing = [tr for tr in transitions if tr.get("from") == v["id"]]
        if outgoing:
            out += [f"### {t['transitions']}", ""]
            out += table([t["col_action"], t["col_to"], t["col_condition"], t["col_tags"]],
                         [(tr["trigger"], f"{tr['to']} {by_id[tr['to']]['name']}", tr.get("condition"),
                           tag_text(tr.get("tags"), claims)) for tr in outgoing])
    return "\n".join(out).rstrip() + "\n"


def names_of(ids, index, field="name"):
    return ", ".join(f"{i} {index[i][field]}" for i in ids or [] if i in index) or "—"


def features_md(data, claims, sources, t, titles, stamp):
    features = data.get("features", [])
    entities = {e["id"]: e for e in data.get("entities", [])}
    screens = {v["id"]: v for v in data.get("screens", [])}
    endpoints = {n["id"]: {**n, "name": f"{n['method']} {n['path']}"} for n in data.get("endpoints", [])}
    out = [f"# {titles['features']}", "", stamp, f"<!-- {t['generated']} -->", "", f"## {t['feature_list']}", ""]
    out += table(["ID", t["col_feature"], t["col_desc"], t["col_tags"]],
                 [(f["id"], f"{f.get('label') + ' ' if f.get('label') else ''}{f['name']}", f.get("description"),
                   tag_text(f.get("tags"), claims)) for f in features])
    used = [e for e in entities.values() if any(e["id"] in (f.get("crud") or {}) for f in features)]
    if used:
        out += ["", f"## {t['crud']}", ""]
        out += table([t["col_feature"]] + [code(e["name"]) for e in used],
                     [[f"{f['id']} {f['name']}"] + [(f.get("crud") or {}).get(e["id"], "") or "" for e in used]
                      for f in features])
    perms = data.get("permissions", [])
    if perms:
        actors = {a["id"]: a for a in data.get("actors", [])}
        targets = {**{f["id"]: f["name"] for f in features}, **{v: screens[v]["name"] for v in screens},
                   **{n: endpoints[n]["name"] for n in endpoints}}
        roles = [r for r in actors if any(p["role"] == r for p in perms)]
        cols = list(dict.fromkeys(p["target"] for p in perms if p["target"] in targets))
        cell = {(p["role"], p["target"]): p for p in perms}
        rows = []
        for target in cols:
            row = [f"{target} {targets[target]}"]
            for r in roles:
                p = cell.get((r, target))
                if p is None:
                    row.append(t["not_recorded"])
                else:
                    mark = t["access"][p["access"]]
                    cond = f" ({p['condition']})" if p.get("condition") else ""
                    row.append(f"{mark}{cond} {tag_text(p.get('tags'), claims)}")
            rows.append(row)
        out += ["", f"## {t['permissions']}", ""]
        out += table([t["col_feature"]] + [actors[r]["name"] for r in roles], rows)
    out += ["", f"## {t['traceability']}", ""]
    rows = []
    for f in features:
        tests = sorted({source_ref(sources[s], data["meta"], t) for c in f.get("tags") or [] if c in claims
                        for s in claims[c].get("sources", []) if sources.get(s, {}).get("kind") == "test"})
        crud = ", ".join(f"{entities[e]['name']}({ops})" for e, ops in (f.get("crud") or {}).items() if e in entities)
        rows.append((f"{f['id']} {f['name']}", names_of(f.get("screens"), screens),
                     names_of(f.get("endpoints"), endpoints), crud or "—",
                     ", ".join(code(x) for x in tests) or t["not_recorded"], tag_text(f.get("tags"), claims)))
    out += table([t["col_feature"], t["col_screen"], t["col_endpoints"], t["col_table"], t["col_tests"], t["col_tags"]], rows)
    return "\n".join(out).rstrip() + "\n"


def flows_md(data, claims, t, titles, stamp):
    data = resolvable(data)
    out = [f"# {titles['flows']}", "", stamp, f"<!-- {t['generated']} -->"]
    for q in data.get("sequences", []):
        out += ["", f"## {q['id']} {q['name']}", ""]
        if q.get("description"):
            out += [f"{q['description']} {tag_text(q.get('tags'), claims)}".strip(), ""]
        out += [f"![{q['name']}](../diagrams/sequence-{q['id']}.svg)", ""]
        out += table([t["col_step"], t["col_from"], t["col_to"], t["col_message"], t["col_step_kind"], t["col_tags"]],
                     [(i, s["from"], s["to"], s["message"], t["step_kinds"].get(s.get("kind", "call")),
                       tag_text(s.get("tags"), claims)) for i, s in enumerate(q.get("steps", []), 1)])
    for c in data.get("charts", []):
        out += ["", f"## {c['id']} {c['name']}", ""]
        if c.get("description"):
            out += [f"{c['description']} {tag_text(c.get('tags'), claims)}".strip(), ""]
        out += [f"![{c['name']}](../diagrams/chart-{c['id']}.svg)", ""]
        out += table([t["col_name"], t["col_chart_kind"], t["col_desc"], t["col_tags"]],
                     [(code(s["name"]), t["chart_kinds"].get(s.get("kind")), s.get("label"), tag_text(s.get("tags"), claims))
                      for s in c.get("steps", [])])
        out.append("")
        out += table([t["col_from"], t["col_to"], t["col_condition"], t["col_tags"]],
                     [(code(link["from"]), code(link["to"]), link.get("label"), tag_text(link.get("tags"), claims))
                      for link in c.get("links", [])])
    return "\n".join(out).rstrip() + "\n"


def api_md(data, claims, t, titles, stamp):
    endpoints = data.get("endpoints", [])
    out = [f"# {titles['api']}", "", stamp, f"<!-- {t['generated']} -->", "", f"## {t['endpoint_list']}", ""]
    out += table(["ID", t["col_method"], t["col_path"], t["col_summary"], t["col_tags"]],
                 [(n["id"], n["method"], code(n["path"]), n.get("summary"), tag_text(n.get("tags"), claims))
                  for n in endpoints])
    for n in endpoints:
        out += ["", f"## {n['id']} {n['method']} {code(n['path'])}", "",
                f"{n.get('summary')} {tag_text(n.get('tags'), claims)}", "",
                f"- {t['auth']}: {n.get('auth') or t['not_recorded']}", f"- {t['defined_at']}: {code(n.get('ref'))}", ""]
        if n.get("request"):
            out += [f"### {t['request']}", ""]
            out += table([t["col_param"], t["col_in"], t["col_type"], t["col_required"], t["col_desc"]],
                         [(code(r["name"]), r.get("in"), code(r.get("type")), t["required_yes"] if r.get("required") else t["required_no"],
                           r.get("description")) for r in n["request"]])
            out.append("")
        if n.get("responses"):
            out += [f"### {t['responses']}", ""]
            out += table([t["col_status"], t["col_desc"]], [(code(r.get("status")), r.get("meaning")) for r in n["responses"]])
            for response in n["responses"]:
                bodies = sorted(response.get("content", {}).items())
                if "body" in response:
                    bodies.append((t["media_unspecified"], response["body"]))
                if "unresolved_ref" in response:
                    bodies.append((t["media_unspecified"], {"unresolved_ref": response["unresolved_ref"]}))
                for media, body in bodies:
                    out += ["", f"#### {t['response_body']} {code(response.get('status'))} · {code(media)}", ""]
                    if body.keys() & {"schema", "itemSchema", "unresolved_ref"}:
                        if body.get("unresolved") or "unresolved_ref" in body:
                            out += [t["response_unresolved"], ""]
                        if body.get("exact_numbers"):
                            out += [t["response_exact_numbers"], ""]
                        payload = json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True)
                        out += ["```json", payload.translate(JSON_LINE_SEPARATORS), "```"]
                    else:
                        out.append(t["response_schema_unspecified"])
    return "\n".join(out).rstrip() + "\n"


def events_md(data, claims, t, titles, stamp):
    events = data.get("events", [])
    out = [f"# {titles['events']}", "", stamp, f"<!-- {t['generated']} -->", "", f"## {t['event_list']}", ""]
    out += table(["ID", t["col_event_name"], t["col_direction"], t["col_channel"], t["col_tags"]],
                 [(b["id"], code(b["name"]), t["directions"].get(b.get("direction")), code(b.get("channel")),
                   tag_text(b.get("tags"), claims)) for b in events])
    for b in events:
        out += ["", f"## {b['id']} {code(b['name'])}", "", f"{b.get('description') or ''} {tag_text(b.get('tags'), claims)}".strip(), "",
                f"- {t['col_direction']}: {t['directions'].get(b.get('direction'))}", f"- {t['col_channel']}: {code(b.get('channel'))}",
                f"- {t['producer']}: {b.get('producer') or t['not_recorded']}", f"- {t['consumer']}: {b.get('consumer') or t['not_recorded']}",
                f"- {t['defined_at']}: {code(b.get('ref'))}", ""]
        if b.get("payload"):
            out += [f"### {t['payload']}", ""]
            out += table([t["col_name"], t["col_type"], t["col_desc"]],
                         [(code(f["name"]), code(f.get("type")), f.get("description")) for f in b["payload"]])
    return "\n".join(out).rstrip() + "\n"


def jobs_md(data, claims, t, titles, stamp):
    jobs = data.get("jobs", [])
    out = [f"# {titles['jobs']}", "", stamp, f"<!-- {t['generated']} -->", "", f"## {t['job_list']}", ""]
    out += table(["ID", t["col_job"], t["col_schedule"], t["col_purpose"], t["col_tags"]],
                 [(j["id"], code(j["name"]), code(j.get("schedule")) if j.get("schedule") else j.get("trigger"),
                   j.get("purpose"), tag_text(j.get("tags"), claims)) for j in jobs])
    for j in jobs:
        out += ["", f"## {j['id']} {code(j['name'])}", "", f"{j.get('purpose')} {tag_text(j.get('tags'), claims)}", ""]
        for key in ("schedule", "trigger"):
            if j.get(key):
                out.append(f"- {t['col_' + key]}: {code(j[key]) if key == 'schedule' else j[key]}")
        for key in ("inputs", "outputs", "on_failure"):
            out.append(f"- {t[key]}: {j.get(key) or t['not_recorded']}")
        out += [f"- {t['defined_at']}: {code(j.get('ref'))}"]
    return "\n".join(out).rstrip() + "\n"


def delta_md(data, claims, t):
    """The change list of a change-mode restoration, from claims marked added, changed or removed."""
    changed = [c for c in data.get("claims", []) if c.get("change")]
    if not changed:
        return []
    out = [f"## {t['delta']}", ""]
    out += table([t["col_change"], t["before"], t["this_version"], t["col_tags"]],
                 [(t["changes"][c["change"]], c.get("before"), c["statement"], tag_text([c["id"]], claims))
                  for c in changed])
    return out
