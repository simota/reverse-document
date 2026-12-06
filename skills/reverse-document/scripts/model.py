"""The structured model behind the generated documents and diagrams.

Thirteen arrays in ledger.json, each element carrying `tags` (ids of claims, conflicts
or gaps) so every box, column, row and arrow is traced like a sentence:

  actors       A-NNN  people and external systems around the system (context diagram)
  entities     E-NNN  tables with their columns (DB design document, ER diagram)
  relations    K-NNN  references between entities (ER diagram)
  screens      V-NNN  screens with their items (screen specification)
  transitions  T-NNN  moves between screens (screen transition diagram)
  machines     M-NNN  state machines, usually of one entity (state diagrams)
  charts       W-NNN  decision flows of steps and branches (flowcharts)
  features     F-NNN  functions, linked to screens, endpoints and tables (feature list, CRUD, traceability)
  permissions  P-NNN  which actor may use which feature, screen or endpoint (permission matrix)
  sequences    Q-NNN  message flows between participants (sequence diagrams, processing flows)
  endpoints    N-NNN  API operations with parameters and responses (API specification)
  events       B-NNN  messages published or consumed (event specification)
  jobs         J-NNN  scheduled or triggered batch work (batch and job design)

The format is in reference/model-schema.md.
"""
import re
from pathlib import Path

from gitio import file_lines
import sqlnames

MODEL = ("actors", "entities", "relations", "screens", "transitions", "machines", "charts",
         "features", "permissions", "sequences", "endpoints", "events", "jobs")
MODEL_PREFIX = {"actors": "A", "entities": "E", "relations": "K", "screens": "V", "transitions": "T", "machines": "M",
                "charts": "W", "features": "F", "permissions": "P", "sequences": "Q", "endpoints": "N", "events": "B", "jobs": "J"}
DOC_SOURCE = {"features": "features", "flows": "sequences", "screens": "screens", "database": "entities",
              "api": "endpoints", "events": "events", "jobs": "jobs"}
CRUD = set("CRUD")
ACCESS = ("allow", "deny", "conditional")
STEP_KINDS = ("call", "return", "async")
EVENT_DIRECTIONS = ("publish", "consume")
PARAM_PLACES = ("path", "query", "header", "body", "cookie")
CHANGES = ("added", "changed", "removed")
IMAGE_TYPES = {b"\x89PNG\r\n\x1a\n": ".png", b"\xff\xd8\xff": ".jpg"}
ACTOR_KINDS = ("person", "external")
DIRECTIONS = ("in", "out", "both")
ITEM_KINDS = ("display", "input", "action", "message")
CHART_KINDS = ("start", "step", "decision", "end")
RELATION_KINDS = ("many-to-one", "one-to-one", "one-to-many", "many-to-many")
KEYS = {"PK", "FK", "UK"}
TERMINAL = "[*]"
UNRECORDED = {"implemented", "inferred"}
LOCATED = {"code", "test", "config", "migration", "doc", "ui"}
LOC = re.compile(r"^(?P<path>[^:]+):(?P<line>\d+)$")


def status(tags, claims):
    """The drawing class of an element: conflict, stated, unrecorded or gap."""
    tags = tags or []
    if any(t.startswith("D-") for t in tags):
        return "conflict"
    grades = [claims[t].get("grade") for t in tags if t in claims]
    if any(g not in UNRECORDED for g in grades):
        return "stated"
    return "unrecorded" if grades else "gap"


def tag_text(tags, claims):
    out = []
    for t in tags or []:
        unsure = t in claims and claims[t].get("grade") in UNRECORDED
        out.append(f"[{t}{'?' if unsure else ''}]")
    return " ".join(out)


def pointer_part(value):
    return value.replace("~", "~0").replace("/", "~1")


def response_reference_key(value):
    if not isinstance(value, str):
        return False
    if value.startswith("#/"):
        return True
    path, marker, fragment = value.partition("#")
    if not marker or "#" in fragment or (fragment and not fragment.startswith("/")):
        return False
    return (bool(fragment) if not path else
            not re.search(r"[\s\\:?#]", path) and all(p not in ("", ".", "..") for p in path.split("/")))


def response_body_problems(response, where):
    problems = []
    if "unresolved_ref" in response and not isinstance(response["unresolved_ref"], str):
        problems.append(f"{where}.unresolved_ref must be a reference string")
    bodies = []
    if "body" in response:
        bodies.append((response["body"], f"{where}.body"))
    if "content" in response:
        content = response["content"]
        if not isinstance(content, dict):
            problems.append(f"{where}.content must map media types to response bodies")
        else:
            for media, body in content.items():
                if not isinstance(media, str) or not media or media.strip() != media or len(media.splitlines()) != 1:
                    problems.append(f"{where}.content needs single-line media types without surrounding whitespace")
                bodies.append((body, f"{where}.content[{media!r}]"))
    for body, location in bodies:
        if not isinstance(body, dict):
            problems.append(f"{location} must be an object")
            continue
        for field in ("schema", "itemSchema"):
            if field in body and not isinstance(body[field], (bool, dict)):
                problems.append(f"{location}.{field} must be an object or boolean")
        if "unresolved_ref" in body and not isinstance(body["unresolved_ref"], str):
            problems.append(f"{location}.unresolved_ref must be a reference string")
        if "schema_document" in body:
            name = body["schema_document"]
            if not isinstance(name, str) or not name or any(p in ("", ".", "..") for p in name.split("/")):
                problems.append(f"{location}.schema_document must be a repository-relative path")
        references = body.get("references", {})
        if not isinstance(references, dict) or any(
                not response_reference_key(ref) or not isinstance(schema, (dict, bool))
                for ref, schema in references.items()):
            problems.append(f"{location}.references must map document or JSON Pointer references to schema objects or booleans")
        unresolved = body.get("unresolved", [])
        if not isinstance(unresolved, list) or any(not isinstance(ref, str) for ref in unresolved):
            problems.append(f"{location}.unresolved must be an array of reference strings")
        numbers = body.get("exact_numbers", {})
        if not isinstance(numbers, dict) or any(
                not isinstance(path, str) or not path.startswith("/") or not isinstance(number, str)
                or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", number)
                for path, number in numbers.items()):
            problems.append(f"{location}.exact_numbers must map JSON Pointers to numeric literals")
        if not (body.keys() & {"schema", "itemSchema"}) and (references or unresolved or numbers):
            problems.append(f"{location} needs a schema for its references")
    return problems


def elements(data):
    """Yield (label, tags, required) for every traced element of the model."""
    for a in data.get("actors", []):
        yield a["id"], a.get("tags"), True
    for e in data.get("entities", []):
        yield e["id"], e.get("tags"), True
        for c in e.get("columns", []):
            yield f"{e['id']}.{c.get('name')}", c.get("tags"), bool(c.get("meaning"))
    for r in data.get("relations", []):
        yield r["id"], r.get("tags"), not r.get("ref")
    for v in data.get("screens", []):
        yield v["id"], v.get("tags"), True
        for item in v.get("items", []):
            yield f"{v['id']}.{item.get('name')}", item.get("tags"), True
    for t in data.get("transitions", []):
        yield t["id"], t.get("tags"), True
    for m in data.get("machines", []):
        for s in m.get("states", []):
            yield f"{m['id']}.{s.get('name')}", s.get("tags"), True
        for i, t in enumerate(m.get("transitions", []), 1):
            yield f"{m['id']} transition {i}", t.get("tags"), True
    for c in data.get("charts", []):
        for s in c.get("steps", []):
            yield f"{c['id']}.{s.get('name')}", s.get("tags"), True
        for i, link in enumerate(c.get("links", []), 1):
            yield f"{c['id']} link {i}", link.get("tags"), True
    for key in ("features", "permissions", "endpoints", "events", "jobs"):
        for x in data.get(key, []):
            yield x["id"], x.get("tags"), True
    for q in data.get("sequences", []):
        for i, step in enumerate(q.get("steps", []), 1):
            yield f"{q['id']} step {i}", step.get("tags"), True


def located(repo, ref, name, *alternatives):
    """Problem with a path:line that must name `name` (or one of the alternatives), or None."""
    m = LOC.match(str(ref or ""))
    if not m:
        return f"ref {ref!r} is not path:line"
    text = repo.file(m["path"])
    if text is None:
        return f"{m['path']} does not exist at {repo.revision[:12]}"
    lines = file_lines(text)
    n = int(m["line"])
    if not 1 <= n <= len(lines):
        return f"line {n} is outside {m['path']}"
    line = lines[n - 1]
    def mentioned(value):
        # A qualified or quoted SQL name must match as a whole. The lexical
        # fallback remains for API paths, ORM attributes and other contracts.
        parts = sqlnames.components(value) if Path(m["path"]).suffix.lower() == ".sql" else None
        if parts is not None:
            if sqlnames.mentions(line, value):
                return True
            return len(parts) > 1 and sqlnames.mentions("\n".join(lines[n - 1:]), value, first_line_only=True)
        return re.search(r"(?<!\w)" + re.escape(str(value).lower()) + r"(?!\w)", line.lower())
    if not any(mentioned(x) for x in (name, *alternatives) if x):
        return f"{ref} does not mention {name!r}"
    return None


def asset_path(out, image, folder):
    """Resolve a local asset without allowing traversal or symlink escapes."""
    rel = Path(str(image))
    if (out is None or rel.is_absolute() or ".." in rel.parts or len(rel.parts) < 2
            or rel.parts[0] != folder):
        raise ValueError(f"{image!r} must be a path under {folder}/ in the output folder")
    base = Path(out).resolve()
    path = base / rel
    if not path.resolve().is_relative_to(base / folder):
        raise ValueError(f"{image!r} escapes {folder}/ in the output folder")
    return path


def miss_image(miss, vid, image, out):
    try:
        path = asset_path(out, image, "screens")
    except (ValueError, OSError, RuntimeError) as exc:
        miss(f"{vid}: image {exc}")
        return
    if not path.is_file():
        miss(f"{vid}: image {image} does not exist")
        return
    head = path.read_bytes()[:8]
    if not any(head.startswith(sig) and path.suffix.lower() in ((".jpg", ".jpeg") if ext == ".jpg" else (ext,))
               for sig, ext in IMAGE_TYPES.items()):
        miss(f"{vid}: image {image} is not a PNG or JPEG matching its extension")


def require(miss, eid, entry, *fields):
    for f in fields:
        if not str(entry.get(f) or "").strip():
            miss(f"{eid}: no {f}")


def check(data, ids, repo, documents, out=None):
    """Return (problems, sources used, inventory ids covered)."""
    problems, used, covered = [], set(), set()
    miss = problems.append
    known = {**ids["claims"], **ids["conflicts"], **ids["gaps"]}
    claims = ids["claims"]
    historical_only = set()
    if data["meta"].get("base_revision"):
        for cid, claim in claims.items():
            refs = claim.get("sources") or []
            if refs and all(ids["sources"].get(s, {}).get("side") == "base" for s in refs):
                historical_only.add(cid)

    for label, tags, required in elements(data):
        for t in tags or []:
            if t not in known:
                miss(f"{label}: tag {t} is not in the ledger")
        if required and not tags:
            miss(f"{label}: no tags")
        elif required and historical_only.issuperset(tags):
            miss(f"{label}: the tags only cite base files; trace the target model or record a gap")

    for aid, a in ids["actors"].items():
        require(miss, aid, a, "name", "interaction")
        if a.get("kind") not in ACTOR_KINDS:
            miss(f"{aid}: kind must be one of {ACTOR_KINDS}")
        if a.get("direction") not in (None, *DIRECTIONS):
            miss(f"{aid}: direction must be one of {DIRECTIONS}")

    entities = ids["entities"]
    names = {}
    for eid, e in entities.items():
        require(miss, eid, e, "name", "label", "description")
        why = located(repo, e.get("ref"), e.get("name"))
        if why:
            miss(f"{eid}: {why}")
        identity = sqlnames.key(e.get("name", ""))
        if identity in names:
            miss(f"{eid}: entity name {e.get('name')!r} appears twice")
        names[identity] = eid
        seen = set()
        for c in e.get("columns", []):
            cname = c.get("name")
            where = f"{eid}.{cname}"
            if not cname or not c.get("type"):
                miss(f"{where}: a column needs a name and a type")
            if cname in seen:
                miss(f"{where}: appears twice")
            seen.add(cname)
            bad = {k.strip() for k in str(c.get("key") or "").split(",") if k.strip()} - KEYS
            if bad:
                miss(f"{where}: key {sorted(bad)} is not one of {sorted(KEYS)}")
            why = (located(repo, c.get("ref"), e.get("name")) if c.get("implicit")
                   else located(repo, c.get("ref"), cname, c.get("field")))
            if why:
                miss(f"{where}: {why}")
        covered.update(e.get("covers") or [])

    for kid, r in ids["relations"].items():
        for side in ("from", "to"):
            if r.get(side) not in entities:
                miss(f"{kid}: {side} {r.get(side)!r} is not an entity id")
        if r.get("kind") not in RELATION_KINDS:
            miss(f"{kid}: kind must be one of {RELATION_KINDS}")
        via = r.get("via")
        if via and r.get("from") in entities:
            if via not in {c.get("name") for c in entities[r["from"]].get("columns", [])}:
                miss(f"{kid}: via {via!r} is not a column of {r['from']}")
        if r.get("ref"):
            via_field = next((c.get("field") for c in entities.get(r.get("from"), {}).get("columns", [])
                              if c.get("name") == via), None)
            why = located(repo, r["ref"], via or entities.get(r.get("to"), {}).get("name", ""), via_field,
                          entities.get(r.get("to"), {}).get("name"))
            if why:
                miss(f"{kid}: {why}")

    screens = ids["screens"]
    for vid, v in screens.items():
        require(miss, vid, v, "name", "purpose")
        refs = v.get("sources") or []
        if not refs:
            miss(f"{vid}: no sources (the UI files that implement it)")
        for s in refs:
            if s not in ids["sources"]:
                miss(f"{vid}: unknown source {s}")
            elif ids["sources"][s].get("side") == "base":
                miss(f"{vid}: source {s} describes a base revision screen; cite the target UI")
        used.update(refs)
        for item in v.get("items", []):
            require(miss, f"{vid}.{item.get('name')}", item, "name", "spec")
            if item.get("kind") not in ITEM_KINDS:
                miss(f"{vid}.{item.get('name')}: kind must be one of {ITEM_KINDS}")
        covered.update(v.get("covers") or [])

    for tid, t in ids["transitions"].items():
        require(miss, tid, t, "trigger")
        if t.get("from") is not None and t.get("from") not in screens:
            miss(f"{tid}: from {t.get('from')!r} is not a screen id (null for an entry)")
        if t.get("to") not in screens:
            miss(f"{tid}: to {t.get('to')!r} is not a screen id")

    for mid, m in ids["machines"].items():
        require(miss, mid, m, "name")
        if m.get("entity") is not None and m.get("entity") not in entities:
            miss(f"{mid}: entity {m.get('entity')!r} is not an entity id")
        states = [s.get("name") for s in m.get("states", [])]
        if not states:
            miss(f"{mid}: no states")
        if len(set(states)) != len(states):
            miss(f"{mid}: a state appears twice")
        for i, t in enumerate(m.get("transitions", []), 1):
            for side in ("from", "to"):
                if t.get(side) not in (*states, TERMINAL):
                    miss(f"{mid} transition {i}: {side} {t.get(side)!r} is not a state or {TERMINAL}")
            require(miss, f"{mid} transition {i}", t, "event")

    for wid, c in ids["charts"].items():
        require(miss, wid, c, "name")
        steps = [s.get("name") for s in c.get("steps", [])]
        if not steps:
            miss(f"{wid}: no steps")
        if len(set(steps)) != len(steps):
            miss(f"{wid}: a step appears twice")
        for s in c.get("steps", []):
            require(miss, f"{wid}.{s.get('name')}", s, "label")
            if s.get("kind") not in CHART_KINDS:
                miss(f"{wid}.{s.get('name')}: kind must be one of {CHART_KINDS}")
        for i, link in enumerate(c.get("links", []), 1):
            for side in ("from", "to"):
                if link.get(side) not in steps:
                    miss(f"{wid} link {i}: {side} {link.get(side)!r} is not a step")

    for vid, v in screens.items():
        if v.get("image"):
            miss_image(miss, vid, v["image"], out)

    actors = ids["actors"]
    for fid, f in ids["features"].items():
        require(miss, fid, f, "name")
        for key, kind in (("screens", "screens"), ("endpoints", "endpoints"), ("sequences", "sequences")):
            for ref in f.get(key) or []:
                if ref not in ids[kind]:
                    miss(f"{fid}: {key} names {ref!r}, which is not in the ledger")
        for eid, ops in (f.get("crud") or {}).items():
            if eid not in entities:
                miss(f"{fid}: crud names {eid!r}, which is not an entity id")
            if not ops or set(ops) - CRUD:
                miss(f"{fid}: crud for {eid} must be letters from CRUD, not {ops!r}")

    targets = {**ids["features"], **screens, **ids["endpoints"]}
    for pid, perm in ids["permissions"].items():
        if actors.get(perm.get("role"), {}).get("kind") != "person":
            miss(f"{pid}: role {perm.get('role')!r} is not a person actor")
        if perm.get("target") not in targets:
            miss(f"{pid}: target {perm.get('target')!r} is not a feature, screen or endpoint")
        if perm.get("access") not in ACCESS:
            miss(f"{pid}: access must be one of {ACCESS}")
        if perm.get("access") == "conditional":
            require(miss, pid, perm, "condition")

    for qid, q in ids["sequences"].items():
        require(miss, qid, q, "name")
        participants = q.get("participants") or []
        if len(participants) < 2:
            miss(f"{qid}: a sequence needs at least two participants")
        if not q.get("steps"):
            miss(f"{qid}: no steps")
        for i, step in enumerate(q.get("steps", []), 1):
            for side in ("from", "to"):
                if step.get(side) not in participants:
                    miss(f"{qid} step {i}: {side} {step.get(side)!r} is not a participant")
            if step.get("kind", "call") not in STEP_KINDS:
                miss(f"{qid} step {i}: kind must be one of {STEP_KINDS}")
            require(miss, f"{qid} step {i}", step, "message")

    for nid, n in ids["endpoints"].items():
        require(miss, nid, n, "method", "path", "summary")
        why = located(repo, n.get("ref"), n.get("path"))
        if why:
            miss(f"{nid}: {why}")
        for prm in n.get("request") or []:
            require(miss, f"{nid}.{prm.get('name')}", prm, "name")
            if prm.get("in") not in PARAM_PLACES:
                miss(f"{nid}.{prm.get('name')}: in must be one of {PARAM_PLACES}")
        covered.update(n.get("covers") or [])

    for bid, b in ids["events"].items():
        require(miss, bid, b, "name", "channel")
        if b.get("direction") not in EVENT_DIRECTIONS:
            miss(f"{bid}: direction must be one of {EVENT_DIRECTIONS}")
        why = located(repo, b.get("ref"), b.get("name"))
        if why:
            miss(f"{bid}: {why}")
        covered.update(b.get("covers") or [])

    for jid, j in ids["jobs"].items():
        require(miss, jid, j, "name", "purpose")
        if not (j.get("schedule") or j.get("trigger")):
            miss(f"{jid}: a job needs a schedule or a trigger")
        why = located(repo, j.get("ref"), j.get("name"))
        if why:
            miss(f"{jid}: {why}")
        covered.update(j.get("covers") or [])

    for cid, claim in claims.items():
        change = claim.get("change")
        if change is not None and change not in CHANGES:
            miss(f"{cid}: change must be one of {CHANGES}")
        if change in ("changed", "removed") and not str(claim.get("before") or "").strip():
            miss(f"{cid}: a {change} claim needs `before`, the behaviour as it was")

    for doc, key in DOC_SOURCE.items():
        if doc in documents and not ids[key]:
            miss(f"document {doc!r} is declared but the ledger has no {key}")

    for iid, item in ids["inventory"].items():
        name = str(item.get("name", ""))
        if item.get("kind") == "entity" and sqlnames.key(name.split(" ", 1)[-1]) in names:
            covered.add(iid)
    return problems, used, covered
