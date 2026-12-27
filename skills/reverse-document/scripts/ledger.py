#!/usr/bin/env python3
"""The claim ledger behind a restored specification.

    ledger.py merge  <out>/ledger.json <fragment.json>...
    ledger.py render <out>
    ledger.py check  <out> [--repo <checkout>]

merge   adds or replaces entries by id (and drops the ids listed in "remove").
render  writes the generated files: index.md, evidence.md, spec/open-questions.md,
        spec/database.md and spec/screens.md when declared, diagrams/*.svg from the
        model, report.html with everything on one page, and review.md and review.html
        when the ledger holds an implementation review.
check   is the gate: each located source resolves at its recorded revision and contains
        its quote, every claim's grade matches its sources and its tag, every
        paragraph of the hand-written documents carries a tag, every element of
        the model is tagged and every schema location names its table or column,
        every inventory item is covered or ruled out, the inventory holds what inventory.py
        finds (system mode) or is empty only where it finds nothing (feature and change),
        the review applies every lens to the whole surface, and the generated files are current.

The format is in reference/ledger-schema.md and reference/model-schema.md.
"""
import argparse
import base64
import datetime
import hashlib
import os
import json
import re
import sys
from contextlib import nullcontext
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brand  # noqa: E402
import diagrams  # noqa: E402
import generated  # noqa: E402
import inventory  # noqa: E402
import model  # noqa: E402
import output  # noqa: E402
import report  # noqa: E402
import review  # noqa: E402
import slides  # noqa: E402
from gitio import GitError, Repo, file_lines  # noqa: E402
from labels import GENERATED, TEXT, TITLES, revision_rows, source_ref  # noqa: E402

ARRAYS = ("inventory", "sources", "claims", "conflicts", "gaps", "reviews", "findings") + model.MODEL
PREFIX = {"inventory": "I", "sources": "S", "claims": "C", "conflicts": "D", "gaps": "G", "reviews": "L",
          "findings": "R", **model.MODEL_PREFIX}
DOCS = ("overview", "glossary", "requirements", "features", "rules", "screens", "flows", "data-model", "database",
        "interfaces", "api", "events", "jobs", "non-functional", "decisions", "history")
FROM_MODEL = tuple(model.DOC_SOURCE)
HAND_WRITTEN = tuple(d for d in DOCS if d not in FROM_MODEL)
DIAGRAM_LINK = re.compile(r"!\[[^\]]*\]\((?:\.\./)?diagrams/([\w.-]+\.svg)\)")
DIAGRAM_ONLY = re.compile(r"(?:\s*!\[[^\]]*\]\((?:\.\./)?diagrams/[\w.-]+\.svg\)\s*)+")
CODE_LIKE = [
    re.compile(r"\b[A-Za-z_]\w*\.[a-z_]\w*\("),
    re.compile(r"\b\w+\(\)"),
    re.compile(r"\b[a-z]{2,}(?:[A-Z][a-z0-9]+)+\b"),
    re.compile(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b"),
]
PROSE_ONLY = re.compile(r"`[^`]*`|!?\[[^\]]*\]\([^)]*\)|<!--.*?-->|https?://\S+")
DRAWN_BY_HAND = re.compile(r"^\s*(```|~~~)\s*(mermaid|plantuml|puml|dot|graphviz)\b", re.M | re.I)
GRADES = ("stated", "pinned", "implemented", "inferred")
UNRECORDED = {"implemented", "inferred"}
LOCATED = model.LOCATED
KINDS = LOCATED | {"commit", "pr", "issue", "requester", "external"}
INTENT_KINDS = {"pr", "issue", "commit", "doc", "requester", "external"}
IMPL_KINDS = {"code", "config", "migration", "ui"}
MODES = ("system", "feature", "change")
READINGS = ("bug", "spec-change", "unknown")
AUDIENCES = ("client", "team")
TAG = re.compile(r"\[([CDG])-(\d{3,})(\?)?\]")
LOC = re.compile(r"^(?P<path>[^:]+):(?P<a>\d+)(?:-(?P<b>\d+))?$")
DIGEST = re.compile(r"<!-- reverse-document digest: ([0-9a-f]{64}) -->")
SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")
ITEM = re.compile(r"^([-*+]|\d+[.)])\s")
CONTEXT = "<!-- context -->"
DECK = "deck.md"
DECK_IMAGE = re.compile(r"!\[[^\]]*\]\((screens/[^)\s]+)\)")



def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def empty():
    return {"meta": {}, **{key: [] for key in ARRAYS}}


def structure_problems(data):
    """Reject malformed containers before validating their meaning or reading assets."""
    if not isinstance(data, dict):
        return ["the ledger or fragment must be a JSON object"]
    problems = []

    def strings(value, where):
        if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
            problems.append(f"{where} must be an array of strings")

    def objects(value, where):
        if not isinstance(value, list) or any(not isinstance(x, dict) for x in value):
            problems.append(f"{where} must be an array of objects")
            return []
        return value

    def fields(entry, where, boolean_fields=()):
        for field in ("tags", "sources", "covers", "intent", "actual", "participants"):
            if field in entry and entry[field] is not None:
                strings(entry[field], f"{where}.{field}")
        for field in ("id", "name", "kind", "ref", "quote", "note", "doc", "grade", "statement", "reasoning",
                      "reading", "question", "why", "ask", "audience", "plain", "from", "to", "via", "entity", "role", "target",
                      "access", "method", "path", "in", "change", "before", "image"):
            if field in entry and entry[field] is not None and not isinstance(entry[field], str):
                problems.append(f"{where}.{field} must be a string")
        for field in boolean_fields:
            if entry.get(field) is not None and not isinstance(entry[field], bool):
                problems.append(f"{where}.{field} must be a boolean or null")

    meta = data.get("meta", {})
    if not isinstance(meta, dict):
        problems.append("meta must be an object")
    else:
        for key in ("repo", "revision", "base_revision", "lang", "mode", "scope", "title", "review_skipped"):
            if key in meta and not isinstance(meta[key], str):
                problems.append(f"meta.{key} must be a string")
        for key in ("documents", "inventory_paths"):
            if key in meta:
                strings(meta[key], f"meta.{key}")
        if "not_applicable" in meta and (not isinstance(meta["not_applicable"], dict)
                or any(not isinstance(v, str) for v in meta["not_applicable"].values())):
            problems.append("meta.not_applicable must map document names to reasons")
        for key in ("brand", "document"):
            value = meta.get(key)
            if value is None:
                continue
            if not isinstance(value, dict):
                problems.append(f"meta.{key} must be an object")
                continue
            if key == "brand":
                for field in ("primary", "accent", "font", "name", "logo"):
                    if value.get(field) is not None and not isinstance(value[field], dict):
                        problems.append(f"meta.brand.{field} must be an object")
            else:
                for field in ("history", "approvals"):
                    if field in value:
                        objects(value[field], f"meta.document.{field}")
    nested = {"entities": ("columns",), "screens": ("items",), "machines": ("states", "transitions"),
              "charts": ("steps", "links"), "sequences": ("steps",), "endpoints": ("request", "responses")}
    boolean_fields = {("entities", "columns"): ("nullable", "implicit"),
                      ("endpoints", "request"): ("required",)}
    for key in ARRAYS:
        if key not in data:
            continue
        for index, entry in enumerate(objects(data[key], key)):
            where = f"{key}[{index}]"
            if not isinstance(entry.get("id"), str):
                problems.append(f"{where} needs a string id")
            fields(entry, where)
            if key in ("reviews", "findings"):
                for field in (*review.REVIEW_TEXT, *review.FINDING_TEXT):
                    if entry.get(field) is not None and not isinstance(entry[field], str):
                        problems.append(f"{where}.{field} must be a string")
                if entry.get("concerns") is not None:
                    strings(entry["concerns"], f"{where}.concerns")
            if key == "sources" and "side" in entry and entry["side"] not in ("base", "target"):
                problems.append(f"{where}.side must be base or target")
            if key == "features":
                for field in ("screens", "endpoints", "sequences"):
                    if field in entry and entry[field] is not None:
                        strings(entry[field], f"{where}.{field}")
                crud = entry.get("crud")
                if crud is not None and (not isinstance(crud, dict) or any(not isinstance(v, str) for v in crud.values())):
                    problems.append(f"{where}.crud must map entity ids to CRUD strings")
            for field in nested.get(key, ()):
                if field in entry:
                    # The endpoint model and renderer treat null request and
                    # response lists as unrecorded, just like omitted lists.
                    if key == "endpoints" and entry[field] is None:
                        continue
                    for i, child in enumerate(objects(entry[field], f"{where}.{field}")):
                        location = f"{where}.{field}[{i}]"
                        fields(child, location, boolean_fields.get((key, field), ()))
                        if key == "endpoints" and field == "responses":
                            problems.extend(model.response_body_problems(child, location))
    if "remove" in data:
        strings(data["remove"], "remove")
    return problems


def id_order(entry):
    m = re.match(r"^[A-Z]-(\d+)$", str(entry.get("id", "")))
    return (0, int(m.group(1))) if m else (1, str(entry.get("id")))


def merge(ledger_path, fragments):
    path = output.file(ledger_path)
    data = load(path) if path.exists() else empty()
    problems = structure_problems(data)
    if problems:
        raise ValueError("; ".join(problems))
    original_repo = data["meta"].get("repo")
    for name in fragments:
        frag = load(name)
        problems = structure_problems(frag)
        if problems:
            raise ValueError(f"{name}: " + "; ".join(problems))
        unknown = set(frag) - {"meta", "remove", *ARRAYS}
        if unknown:
            raise SystemExit(f"{name}: unknown keys {sorted(unknown)}")
        data["meta"].update(frag.get("meta", {}))
        for key in ARRAYS:
            data.setdefault(key, [])
            index = {e["id"]: i for i, e in enumerate(data[key])}
            for entry in frag.get(key, []):
                if not isinstance(entry, dict) or "id" not in entry:
                    raise SystemExit(f"{name}: an entry in {key} has no id")
                if entry["id"] in index:
                    data[key][index[entry["id"]]] = entry
                else:
                    index[entry["id"]] = len(data[key])
                    data[key].append(entry)
        drop = set(frag.get("remove", []))
        for key in ARRAYS:
            data[key] = [e for e in data[key] if e["id"] not in drop]
    for key in ARRAYS:
        data[key].sort(key=id_order)
    path = output.file(path, [original_repo, data["meta"].get("repo")])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    counts = ", ".join(f"{len(data[k])} {k}" for k in ARRAYS)
    print(f"merged {len(fragments)} fragment(s) -> {path}: {counts}")


def digest(ledger_path):
    canonical = json.dumps(load(ledger_path), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def page_digest(out, documents):
    """Digest of the ledger, the hand-written documents and the deck script, which the pages contain."""
    h = hashlib.sha256(digest(Path(out) / "ledger.json").encode("ascii"))
    for name in sorted(documents):
        path = Path(out) / "spec" / f"{name}.md"
        if name in HAND_WRITTEN and path.exists():
            h.update(name.encode("utf-8") + b"\0" + path.read_bytes())
    script = Path(out) / DECK
    if script.exists():
        h.update(DECK.encode("utf-8") + b"\0" + script.read_bytes())
    for folder in ("screens", "brand"):
        shots = Path(out) / folder
        if shots.is_dir():
            model.asset_path(out, f"{folder}/asset", folder)
            for path in sorted(shots.rglob("*")):
                if path.is_file():
                    rel = path.relative_to(out).as_posix()
                    safe = model.asset_path(out, rel, folder)
                    h.update(rel.encode("utf-8") + b"\0" + safe.read_bytes())
    return h.hexdigest()


PDF = "specification.pdf"
PRINTED = {"specification.pdf": "print.html", "slides.pdf": "slides.html"}
MANIFEST = "generated-manifest.json"
GENERATORS = ("ledger.py", "model.py", "generated.py", "diagrams.py", "report.py", "slides.py", "labels.py", "brand.py", "review.py", "output.py", "sqlnames.py")


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def generator_digest():
    h = hashlib.sha256()
    for name in GENERATORS:
        h.update(name.encode("ascii") + b"\0" + Path(__file__).with_name(name).read_bytes())
    return h.hexdigest()


def generated_paths(data):
    documents = data["meta"]["documents"]
    return sorted(["index.md", "evidence.md", f"spec/{GENERATED}.md", "report.html", "print.html", "slides.html"]
                  + review.paths(data)
                  + [f"spec/{name}.md" for name in FROM_MODEL if name in documents]
                  + [f"diagrams/{name}" for name in generated.diagram_set(data)])


def write_manifest(out, data, detected_brand):
    out = output.directory(out, data["meta"].get("repo"))
    target = output.file(out / MANIFEST)
    record = {"version": 1, "ledger_sha256": digest(out / "ledger.json"),
              "page_sha256": page_digest(out, data["meta"]["documents"]),
              "generator_sha256": generator_digest(),
              "files": {name: file_sha(out / name) for name in generated_paths(data)}}
    if detected_brand is not None:
        record["detected_brand"] = detected_brand
    target.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def check_manifest(out, data, repo):
    try:
        record = load(out / MANIFEST)
    except (OSError, ValueError):
        return [f"{MANIFEST} is missing or invalid; run ledger.py render"]
    expected = generated_paths(data)
    if (not isinstance(record, dict) or record.get("version") != 1
            or not isinstance(record.get("files"), dict) or set(record["files"]) != set(expected)):
        return [f"{MANIFEST} does not describe the generated files; run ledger.py render"]
    problems = []
    expected_brand = brand.choose(brand.scan(repo)) if data["meta"].get("brand") is None else None
    if record.get("detected_brand") != expected_brand:
        problems.append(f"{MANIFEST} does not match the brand at the documented revision; run ledger.py render")
    if (record.get("ledger_sha256") != digest(out / "ledger.json")
            or record.get("page_sha256") != page_digest(out, data["meta"]["documents"])
            or record.get("generator_sha256") != generator_digest()):
        problems.append(f"{MANIFEST} is stale; run ledger.py render")
    for name in expected:
        path = out / name
        if not path.is_file() or record["files"][name] != file_sha(path):
            problems.append(f"{name} differs from the rendered content; run ledger.py render")
    return problems


def leaks(text, meta, out):
    """Local paths a shared page must not carry: the checkout, the output folder, the home directory."""
    found = []
    for label, value in (("the checkout path", meta.get("repo")), ("the output path", str(Path(out).resolve())),
                         ("the home directory", os.path.expanduser("~"))):
        if value and len(value) > 1 and value in text:
            found.append(label)
    if "file://" in text:
        found.append("a file:// link")
    return found


def logo_uri(name, content):
    mime = {".svg": "image/svg+xml", ".png": "image/png"}.get(Path(name).suffix.lower())
    return f"data:{mime};base64," + base64.b64encode(content).decode("ascii") if mime and content else None


def check_brand(info, repo, out):
    """The brand is evidence: every value names the line it came from, and the logo is the repository's file."""
    problems = []
    if not info:
        return problems
    for key in ("primary", "accent", "font", "name"):
        entry = info.get(key)
        if entry is None:
            continue
        if key in ("primary", "accent") and not re.fullmatch(r"#[0-9a-f]{6}", str(entry.get("value", ""))):
            problems.append(f"meta.brand.{key}: value {entry.get('value')!r} is not a #rrggbb colour")
        why = model.located(repo, entry.get("ref"), entry.get("quote") or entry.get("value"))
        if why:
            problems.append(f"meta.brand.{key}: {why}")
    logo = info.get("logo")
    if logo:
        original = repo.blob(str(logo.get("ref", "")))
        try:
            copy = model.asset_path(out, logo.get("path", ""), "brand")
        except (ValueError, OSError, RuntimeError) as exc:
            problems.append(f"meta.brand.logo: {exc}")
            return problems
        if original is None:
            problems.append(f"meta.brand.logo: {logo.get('ref')} does not exist at {repo.revision[:12]}")
        elif not copy.is_file():
            problems.append("meta.brand.logo: the copy must be in brand/ in the output folder (brand.py copies it)")
        elif copy.read_bytes() != original:
            problems.append(f"meta.brand.logo: {logo['path']} differs from {logo['ref']} at the revision")
    return problems


def norm(text):
    return " ".join(str(text).split())


def evidence_text(out, kind, ref):
    m = re.fullmatch(r"#(\d+)", str(ref))
    if not m:
        return None, f"ref {ref!r} is not #N"
    path = Path(out) / "evidence" / ("prs" if kind == "pr" else "issues") / f"{m.group(1)}.json"
    if not path.exists():
        return None, f"{path.relative_to(out)} was not harvested (evidence.py harvest --pr/--issue)"
    try:
        data = load(path)
    except (OSError, ValueError) as exc:
        return None, f"{path.relative_to(out)} is invalid: {exc}"
    if not isinstance(data, dict):
        return None, f"{path.relative_to(out)} must contain an object"
    parts = [data.get("title", ""), data.get("body", "")]
    for key in ("comments", "reviews", "reviewComments"):
        entries = data.get(key) or []
        if not isinstance(entries, list) or any(not isinstance(c, dict) for c in entries):
            return None, f"{path.relative_to(out)}: {key} must be an array of objects"
        parts += [c.get("body", "") for c in entries]
    if any(p is not None and not isinstance(p, str) for p in parts):
        return None, f"{path.relative_to(out)}: evidence text must be a string"
    return "\n".join(p or "" for p in parts), None


def resolve(source, repo, out, base=None):
    """Return the problem with one source, or None."""
    kind, ref, quote = source.get("kind"), source.get("ref"), source.get("quote")
    if kind not in KINDS:
        return f"kind {kind!r} is not one of {sorted(KINDS)}"
    if "side" in source and kind not in LOCATED:
        return "side is only valid for a located source"
    if source.get("side") == "base":
        if base is None:
            return "side base requires meta.base_revision"
        repo = base
    if not ref:
        return "has no ref"
    if not isinstance(quote, str) or not quote.strip():
        return "has no quote"
    q = norm(quote)
    if kind in LOCATED:
        m = LOC.match(str(ref))
        if not m:
            return f"ref {ref!r} is not path:line or path:start-end"
        text = repo.file(m["path"])
        if text is None:
            return f"{m['path']} does not exist at {repo.revision[:12]}"
        lines = file_lines(text)
        a = int(m["a"])
        b = int(m["b"] or a)
        if not 1 <= a <= b <= len(lines):
            return f"lines {a}-{b} are outside {m['path']} ({len(lines)} lines)"
        if q not in norm("\n".join(lines[a - 1:b])):
            return f"quote not found in {ref}"
        return None
    if kind == "commit":
        found = repo.commit(str(ref))
        if found is None:
            return f"commit {ref} is not reachable from {repo.revision[:12]}"
        return None if q in norm(found[1]) else f"quote not found in the message of {ref}"
    if kind in ("pr", "issue"):
        text, why = evidence_text(out, kind, ref)
        if text is None:
            return why
        return None if q in norm(text) else f"quote not found in {kind} {ref}"
    if not source.get("note"):
        return f"a {kind} source needs a note saying who said it and where"
    return None


def blocks(text):
    """Yield (line number, block text) for each paragraph, list item and table body row."""
    lines = text.splitlines()
    current, start, fence, exempt = [], 0, False, False

    def flush():
        nonlocal current, exempt
        if current and not exempt:
            yield start, "\n".join(current)
        current, exempt = [], False

    for n, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("```") or s.startswith("~~~"):
            yield from flush()
            fence = not fence
            continue
        if fence:
            continue
        if not s or report.HEADING.match(s):
            yield from flush()
            continue
        if s == CONTEXT:
            yield from flush()
            exempt = True
            continue
        if s.startswith("<!--"):
            continue
        if s.startswith("|"):
            if SEPARATOR.match(s):
                continue
            header = n < len(lines) and SEPARATOR.match(lines[n].strip())
            yield from flush()
            if not header:
                yield n, s
            continue
        if ITEM.match(s) and current:
            yield from flush()
        if not current:
            start = n
        current.append(s)
    yield from flush()


def code_words(text):
    """Identifiers in prose outside code spans and fences: the altitude check."""
    fence = False
    for n, line in enumerate(text.splitlines(), 1):
        if line.strip().startswith(("```", "~~~")):
            fence = not fence
            continue
        if fence:
            continue
        prose = PROSE_ONLY.sub(" ", line)
        for pattern in CODE_LIKE:
            m = pattern.search(prose)
            if m:
                yield n, m.group(0)
                break


def tags_in(text):
    yield from report.tags_in(text)


def missing_deliverables(out):
    out = Path(out)
    problems = [] if (out / DECK).exists() else [f"{DECK} is missing; write the deck script (reference/documents.md)"]
    for name in PRINTED:
        if not (out / name).exists():
            problems.append(f"{name} is missing; run pdf.py{' --slides' if name == 'slides.pdf' else ''}")
    try:
        data = load(out / "ledger.json")
    except (OSError, ValueError):
        return problems
    return problems if structure_problems(data) else problems + review.missing(data)


def check_inventory(meta, listed, repo, base):
    """A system inventory holds every scanned item; a feature or change one is empty only if the scan is."""
    if listed and meta["mode"] != "system":
        return []
    prefixes = meta.get("inventory_paths") or []
    tracked = repo.paths() + (base.paths() if base else [])
    unmatched = [p for p in prefixes if not any(path.startswith(p) for path in tracked)]
    if unmatched:
        return [f"meta.inventory_paths: {p!r} matches no file at {repo.revision[:12]}" for p in unmatched]
    found, _, _ = inventory.scan(repo, prefixes)
    if found and not listed:
        return [f"the inventory is empty, but inventory.py finds {len(found)} item(s) ({inventory.tally(found)}) "
                f"at {repo.revision[:12]}; merge its fragment (reference/evidence.md)"]

    def key(item):
        return inventory.identity(item.get("kind"), item.get("name"), str(item.get("where")))

    known, scanned = {key(i) for i in listed}, {key(i) for i in found}
    reworded = [i for i in listed if key(i) not in scanned]
    named = {(i.get("kind"), i.get("name")) for i in reworded}
    places = [m for i in reworded if (m := LOC.match(str(i.get("where"))))]

    def stands(item):
        path, line = item["where"].rsplit(":", 1)
        return (item["kind"], item["name"]) in named or any(
            m["path"] == path and int(m["a"]) <= int(line) <= int(m["b"] or m["a"]) for m in places)

    return [f"the inventory lacks {i['kind']} {i['name']} at {i['where']}, which inventory.py finds; "
            "add it, then cover it or mark it out_of_scope"
            for i in found if key(i) not in known and not stands(i)]


def check(out, repo_root=None):
    try:
        return _check(out, repo_root)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, GitError) as exc:
        return [f"invalid restoration: {exc}"], {}


def _check(out, repo_root=None):
    out = output.directory(out)
    problems = []
    miss = problems.append
    ledger_path = out / "ledger.json"
    if not ledger_path.exists():
        return [f"{ledger_path} does not exist"], {}
    data = load(ledger_path)
    problems += structure_problems(data)
    if problems:
        return problems, {}
    meta = data.get("meta", {})
    for key in ("repo", "revision", "lang", "mode", "scope", "documents"):
        if not meta.get(key):
            miss(f"meta.{key} is missing")
    if problems:
        return problems, {}
    if meta["lang"] not in TEXT:
        miss(f"meta.lang {meta['lang']!r} is not ja or en")
    if meta["mode"] not in MODES:
        miss(f"meta.mode {meta['mode']!r} is not one of {MODES}")
    if not re.fullmatch(r"[0-9a-f]{40}", meta["revision"]):
        miss("meta.revision is not a full commit SHA")
    try:
        repo = Repo(repo_root or meta["repo"], meta["revision"])
    except GitError as exc:
        return problems + [str(exc)], {}

    base = None
    if "base_revision" in meta:
        sha = meta["base_revision"]
        if meta["mode"] != "change":
            return problems + ["meta.base_revision is only valid in change mode"], {}
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            return problems + ["meta.base_revision must be a full commit SHA"], {}
        try:
            base = Repo(repo.root, sha)
        except GitError as exc:
            return problems + [f"meta.base_revision: {exc}"], {}
        if base.revision != sha:
            return problems + ["meta.base_revision must identify the commit itself"], {}
        if repo.revision != meta["revision"]:
            return problems + ["meta.revision must identify the target commit itself"], {}
        if sha == repo.revision or not repo.includes_commit(sha):
            return problems + ["meta.base_revision must be a strict ancestor of meta.revision"], {}

    with repo.batch_files(), base.batch_files() if base else nullcontext():
        return _check_revision(out, data, repo, problems, base)


def _check_revision(out, data, repo, problems, base):
    meta = data["meta"]
    ledger_path = out / "ledger.json"
    miss = problems.append
    documents = list(meta["documents"])
    if len(set(documents)) != len(documents):
        miss("meta.documents contains a duplicate document")
    na = meta.get("not_applicable") or {}
    for name in set(na) - set(DOCS):
        miss(f"meta.not_applicable names unknown document {name!r}")
    for name in documents:
        if name not in DOCS:
            miss(f"meta.documents names {name!r}, which is not one of {DOCS}")
    for name in DOCS:
        if (name in documents) == (name in na):
            miss(f"document {name!r} must be in exactly one of meta.documents and meta.not_applicable")
        elif name in na and not str(na[name]).strip():
            miss(f"meta.not_applicable.{name} has no reason")

    ids = {}
    for key in ARRAYS:
        ids[key] = {}
        for entry in data.get(key, []):
            eid = entry.get("id")
            if not re.fullmatch(rf"{PREFIX[key]}-\d{{3,}}", str(eid)):
                miss(f"{key}: id {eid!r} is not {PREFIX[key]}-NNN")
            elif eid in ids[key]:
                miss(f"{key}: {eid} appears twice")
            ids[key][eid] = entry
    sources, claims = ids["sources"], ids["claims"]

    for sid, source in sources.items():
        why = resolve(source, repo, out, base)
        if why:
            miss(f"{sid} ({source.get('kind')} {source.get('ref')}): {why}")

    used = set()
    covered = set()
    for cid, claim in claims.items():
        if claim.get("doc") not in documents:
            miss(f"{cid}: doc {claim.get('doc')!r} is not in meta.documents")
        if not str(claim.get("statement", "")).strip():
            miss(f"{cid}: no statement")
        grade = claim.get("grade")
        refs = claim.get("sources") or []
        unknown = [s for s in refs if s not in sources]
        if unknown:
            miss(f"{cid}: unknown sources {unknown}")
        used.update(refs)
        graded = [sources[s] for s in dict.fromkeys(refs) if s in sources]
        if base is not None:
            change = claim.get("change")
            sides = {s.get("side", "target") for s in graded if s.get("kind") in LOCATED}
            if change in ("changed", "removed") and "base" not in sides:
                miss(f"{cid}: a {change} claim needs a located source at the base revision")
            if change in ("added", "changed") and "target" not in sides:
                miss(f"{cid}: a {change} claim needs a located source at the target revision")
            if change != "removed":
                graded = [s for s in graded if s.get("side") != "base"]
                if not graded:
                    miss(f"{cid}: a current claim needs evidence beyond the base revision")
        kinds = {s.get("kind") for s in graded}
        if grade not in GRADES:
            miss(f"{cid}: grade {grade!r} is not one of {GRADES}")
        elif grade == "stated" and not kinds & INTENT_KINDS:
            miss(f"{cid}: stated needs a source of kind {sorted(INTENT_KINDS)}")
        elif grade == "pinned" and "test" not in kinds:
            miss(f"{cid}: pinned needs a test source")
        elif grade == "implemented" and not kinds & IMPL_KINDS:
            miss(f"{cid}: implemented needs a source of kind {sorted(IMPL_KINDS)}")
        elif grade == "inferred" and (len(graded) < 2 or not str(claim.get("reasoning") or "").strip()):
            miss(f"{cid}: inferred needs at least two sources and its reasoning")
        for iid in claim.get("covers") or []:
            if iid not in ids["inventory"]:
                miss(f"{cid}: covers unknown inventory item {iid}")
            covered.add(iid)

    for did, conflict in ids["conflicts"].items():
        intent, actual = conflict.get("intent") or [], conflict.get("actual") or []
        for side, refs, allowed in (("intent", intent, INTENT_KINDS | {"test"}), ("actual", actual, IMPL_KINDS)):
            if not refs:
                miss(f"{did}: no {side} sources")
            for s in refs:
                if s not in sources:
                    miss(f"{did}: unknown {side} source {s}")
                elif sources[s].get("kind") not in allowed:
                    miss(f"{did}: {side} source {s} is a {sources[s].get('kind')}, not one of {sorted(allowed)}")
            used.update(refs)
        if base is not None and actual and not any(
                s in sources and sources[s].get("side") != "base" and sources[s].get("kind") in IMPL_KINDS
                for s in actual):
            miss(f"{did}: actual needs implementation evidence at the target revision")
        if conflict.get("reading") not in READINGS:
            miss(f"{did}: reading must be one of {READINGS}")
        if not str(conflict.get("summary", "")).strip():
            miss(f"{did}: no summary")

    for gid, gap in ids["gaps"].items():
        for key in ("question", "why"):
            if not str(gap.get(key, "")).strip():
                miss(f"{gid}: no {key}")

    for pid, point in {**ids["conflicts"], **ids["gaps"]}.items():
        if point.get("audience") not in (None, *AUDIENCES):
            miss(f"{pid}: audience must be one of {AUDIENCES}")

    problems += check_brand(meta.get("brand"), repo, out)
    found, model_used, model_covered = model.check(data, ids, repo, documents, out)
    problems += found
    used |= model_used
    covered |= model_covered
    found, review_used = review.check(data, sources, IMPL_KINDS)
    problems += found
    used |= review_used
    for iid in model_covered - set(ids["inventory"]):
        miss(f"a model element covers unknown inventory item {iid}")

    for iid, item in ids["inventory"].items():
        if item.get("out_of_scope") is not None:
            if not isinstance(item["out_of_scope"], str) or not item["out_of_scope"].strip():
                miss(f"{iid}: out_of_scope must be a non-empty reason")
            continue
        if iid not in covered:
            miss(f"{iid} ({item.get('kind')} {item.get('name')} at {item.get('where')}): "
                 "no claim or model element covers it and it is not marked out_of_scope")

    problems += check_inventory(meta, list(ids["inventory"].values()), repo, base)

    for sid in sources:
        if sid not in used:
            miss(f"{sid}: no claim, conflict, screen or finding cites it")

    spec = out / "spec"
    tagged = {}
    diagram_names = generated.diagram_set(data)

    def written(label, text):
        """A hand-written text: every block traced, no code in prose, diagrams only from the model."""
        for line, block in blocks(text):
            if not any(tags_in(block)) and not DIAGRAM_ONLY.fullmatch(block):
                miss(f"{label}:{line}: no tag; trace it, or mark navigation with {CONTEXT}")
        for line, word in code_words(text):
            miss(f"{label}:{line}: {word!r} reads as code; write the domain term, "
                 "or put a contract identifier (an endpoint, a field, an error code) in backticks")
        if DRAWN_BY_HAND.search(text):
            miss(f"{label}: a diagram drawn by hand; add it to the model and link diagrams/<name>.svg")
        for svg in DIAGRAM_LINK.findall(text):
            if svg not in diagram_names:
                miss(f"{label}: diagrams/{svg} is not drawn from the model")

    def traced(label, text):
        """The tags of a text name ledger entries, a claim's '?' following its grade; yields each tag."""
        for tag, unsure in tags_in(text):
            kind = {"C": "claims", "D": "conflicts", "G": "gaps"}[tag[0]]
            if tag not in ids[kind]:
                miss(f"{label}: [{tag}] is not in the ledger")
            elif kind == "claims":
                grade = claims[tag].get("grade")
                if unsure != (grade in UNRECORDED):
                    want = f"[{tag}?]" if grade in UNRECORDED else f"[{tag}]"
                    miss(f"{label}: {tag} is {grade}; tag it {want}")
            elif unsure:
                miss(f"{label}: [{tag}?] - only claims take '?'")
            yield tag

    for name in documents:
        path = spec / f"{name}.md"
        if not path.exists():
            miss(f"spec/{name}.md does not exist")
            continue
        text = path.read_text(encoding="utf-8")
        if name in HAND_WRITTEN:
            written(f"spec/{name}.md", text)
        for tag in traced(f"spec/{name}.md", text):
            tagged.setdefault(tag, set()).add(name)
    if (out / DECK).exists():
        script = (out / DECK).read_text(encoding="utf-8")
        written(DECK, script)
        for image in dict.fromkeys(DECK_IMAGE.findall(script)):
            model.miss_image(miss, DECK, image, out)
        for _ in traced(DECK, script):
            pass
        if not re.search(r"^## \S", script, re.M):
            miss(f"{DECK}: no slide; start each slide with a '## ' heading")
    if spec.exists():
        for path in sorted(spec.glob("*.md")):
            if path.stem not in documents and path.stem != GENERATED:
                miss(f"spec/{path.name} is not declared in meta.documents")
    for cid, claim in claims.items():
        if claim.get("doc") not in tagged.get(cid, set()):
            miss(f"{cid}: not tagged in spec/{claim.get('doc')}.md")
    for key in ("conflicts", "gaps"):
        for eid in ids[key]:
            if eid not in tagged:
                miss(f"{eid}: not tagged in any document")

    want = digest(ledger_path)
    expected = ["index.md", "evidence.md", f"spec/{GENERATED}.md"]
    expected += [f"spec/{d}.md" for d in FROM_MODEL if d in documents]
    expected += [f"diagrams/{n}" for n in diagram_names]
    expected += review.paths(data)
    for rel in expected:
        path = out / rel
        if not path.exists():
            miss(f"{rel} is missing; run ledger.py render")
            continue
        m = DIGEST.search(path.read_text(encoding="utf-8"))
        if not m or m.group(1) != want:
            miss(f"{rel} is stale; run ledger.py render")
    folder = out / "diagrams"
    drawn = {p.name for p in folder.glob("*.svg")} if folder.exists() else set()
    for name in sorted(drawn - set(diagram_names)):
        miss(f"diagrams/{name} is not in the model any more; run ledger.py render")
    for page_name in ("report.html", "print.html", "slides.html"):
        page_path = out / page_name
        text = page_path.read_text(encoding="utf-8") if page_path.exists() else ""
        m = DIGEST.search(text)
        if not m or m.group(1) != page_digest(out, documents):
            miss(f"{page_name} is missing or stale; run ledger.py render")
        for leak in leaks(text, meta, out):
            miss(f"{page_name} contains {leak}; it is meant to be shared")
    if review.recorded(data) and (out / "review.html").exists():
        for leak in leaks((out / "review.html").read_text(encoding="utf-8"), meta, out):
            miss(f"review.html contains {leak}; it is meant to be shared")
    problems += check_manifest(out, data, repo)
    for name, source in PRINTED.items():
        pdf = out / name
        if not pdf.exists():
            continue
        sidecar = out / f"{name}.json"
        record = load(sidecar) if sidecar.exists() else {}
        printed = out / source
        if (not printed.exists() or record.get("source_sha256") != file_sha(printed)
                or record.get("pdf_sha256") != file_sha(pdf)):
            miss(f"{name} is stale; run pdf.py{' --slides' if name == 'slides.pdf' else ''}")

    counts = {g: sum(1 for c in claims.values() if c.get("grade") == g) for g in GRADES}
    counts.update(conflicts=len(ids["conflicts"]), gaps=len(ids["gaps"]), inventory=len(ids["inventory"]))
    counts.update({key: len(ids[key]) for key in ("reviews", "findings", *model.MODEL) if ids[key]})
    return problems, counts


def render(out):
    out = output.directory(out)
    ledger_path = out / "ledger.json"
    data = load(ledger_path)
    problems = structure_problems(data)
    if problems:
        raise ValueError("; ".join(problems))
    meta = data["meta"]
    output.directory(out, meta.get("repo"))
    for folder in ("spec", "diagrams"):
        output.directory(out / folder)
    for name in [*generated_paths(data), MANIFEST]:
        output.file(out / name)
    detected_brand, logo = None, None
    if meta.get("brand") is None:
        if meta.get("repo") and Path(meta["repo"]).is_dir():
            repo = Repo(meta["repo"], meta["revision"])
            detected_brand = brand.choose(brand.scan(repo))
            if "logo" in detected_brand:
                ref = detected_brand["logo"]["ref"]
                logo = logo_uri(ref, repo.blob(ref))
        else:
            print("brand discovery skipped: the documented checkout is unavailable", file=sys.stderr)
            detected_brand = {}
        meta["brand"] = detected_brand
    elif rel := (meta["brand"].get("logo") or {}).get("path"):
        path = model.asset_path(out, rel, "brand")
        if path.is_file():
            logo = logo_uri(rel, path.read_bytes())
    t, titles = TEXT[meta["lang"]], TITLES[meta["lang"]]
    stamp = f"<!-- reverse-document digest: {digest(ledger_path)} -->"
    sources = {s["id"]: s for s in data["sources"]}
    documents = [d for d in DOCS if d in meta["documents"]]

    def cite(sid):
        s = sources.get(sid, {})
        return f"`{sid}` {s.get('kind')} `{source_ref(s, meta, t)}`: “{norm(s.get('quote', ''))}”"

    def tag(claim):
        return f"[{claim['id']}{'?' if claim.get('grade') in UNRECORDED else ''}]"

    claims = {c["id"]: c for c in data["claims"]}
    pal = brand.palette(meta.get("brand"))
    if pal.get("diagram"):
        diagrams.theme(pal["accent_text"], pal["accent_soft"])
    else:
        diagrams.theme()
    svgs = generated.write_diagrams(out, data, claims, t, stamp)
    (out / "spec").mkdir(parents=True, exist_ok=True)
    writers = {
        "features": lambda: generated.features_md(data, claims, sources, t, titles, stamp),
        "flows": lambda: generated.flows_md(data, claims, t, titles, stamp),
        "screens": lambda: generated.screens_md(data, claims, sources, t, titles, stamp),
        "database": lambda: generated.database_md(data, claims, t, titles, stamp),
        "api": lambda: generated.api_md(data, claims, t, titles, stamp),
        "events": lambda: generated.events_md(data, claims, t, titles, stamp),
        "jobs": lambda: generated.jobs_md(data, claims, t, titles, stamp),
    }
    for name in FROM_MODEL:
        if name in documents:
            (out / "spec" / f"{name}.md").write_text(writers[name](), encoding="utf-8")
        else:
            stale = out / "spec" / f"{name}.md"
            if stale.is_file() and DIGEST.search(stale.read_text(encoding="utf-8")):
                stale.unlink()

    revisions = [f"{label}: `{sha}`" for label, sha in revision_rows(meta, t)]
    index = [f"# {t['title']}", "", stamp, f"<!-- {t['generated']} -->", "",
             f"- {t['scope']}: {meta['scope']}", f"- {t['mode']}: {meta['mode']}",
             *(f"- {revision}" for revision in revisions), f"- [{t['report']}](report.html)", ""]
    if "context.svg" in svgs:
        index += [f"![{t['context']}](diagrams/context.svg)", ""]
    delta = generated.delta_md(data, claims, t)
    if delta:
        index += delta + [""]
    index += [f"## {t['documents']}", ""]
    for name in documents + [GENERATED]:
        mine = [c for c in data["claims"] if c.get("doc") == name]
        tally = ", ".join(f"{t['grade'][g]} {n}" for g in GRADES
                          if (n := sum(1 for c in mine if c.get("grade") == g)))
        index.append(f"- [{titles[name]}](spec/{name}.md)" + (f" — {tally}" if tally else ""))
    index.append(f"- [{t['evidence']}](evidence.md)")
    if review.recorded(data):
        index.append(f"- [{t['review_title']}](review.md)")
    if svgs:
        index += ["", f"## {t['diagrams']}", ""] + [f"- [{n}](diagrams/{n})" for n in svgs]
    na = meta.get("not_applicable") or {}
    if na:
        index += ["", f"## {t['not_applicable']}", ""]
        index += [f"- {titles[n]}: {na[n]}" for n in DOCS if n in na]
    inv = data["inventory"]
    if inv:
        ruled_out = sum(1 for i in inv if i.get("out_of_scope"))
        index += ["", f"## {t['inventory']}", "",
                  f"- {len(inv) - ruled_out} / {len(inv)} ({t['out_of_scope']}: {ruled_out})"]
    index += ["", f"## {t['legend']}", ""] + [f"- {line}" for line in t["legend_lines"]]
    (out / "index.md").write_text("\n".join(index) + "\n", encoding="utf-8")

    ev = [f"# {t['evidence']}", "", stamp, f"<!-- {t['generated']} -->", "", "\n\n".join(revisions)]
    for name in documents:
        mine = [c for c in data["claims"] if c.get("doc") == name]
        if not mine:
            continue
        ev += ["", f"## {titles[name]}"]
        for c in mine:
            ev += ["", f"### {tag(c)} {t['grade'].get(c.get('grade'), c.get('grade'))}", "", norm(c.get("statement", "")), ""]
            ev += [f"- {cite(s)}" for s in c.get("sources", [])]
            if c.get("reasoning"):
                ev.append(f"- {t['reasoning']}: {norm(c['reasoning'])}")
            if c.get("covers"):
                ev.append(f"- {t['covers']}: " + ", ".join(c["covers"]))
    (out / "evidence.md").write_text("\n".join(ev) + "\n", encoding="utf-8")

    oq = [f"# {titles[GENERATED]}", "", stamp, f"<!-- {t['generated']} -->", "", f"## {t['conflicts']}", ""]
    if not data["conflicts"]:
        oq += [f"<!-- context -->", t["none"]]
    for d in data["conflicts"]:
        oq += [f"### [{d['id']}] {norm(d['summary'])}", "",
               f"- {t['reading']}: {t['readings'].get(d.get('reading'), d.get('reading'))}"]
        oq += [f"- {t['intent']}: {cite(s)}" for s in d.get("intent", [])]
        oq += [f"- {t['actual']}: {cite(s)}" for s in d.get("actual", [])]
        oq.append("")
    oq += ["", f"## {t['gaps']}", ""]
    if not data["gaps"]:
        oq += [f"<!-- context -->", t["none"]]
    for g in data["gaps"]:
        oq += [f"### [{g['id']}] {norm(g.get('statement') or t['gap_limit'])}", "",
               f"- {t['why']}: {norm(g['why'])}"]
        if g.get("doc") in documents:
            oq.append(f"- [{titles[g['doc']]}]({g['doc']}.md)")
        oq.append("")
    (out / "spec" / f"{GENERATED}.md").write_text("\n".join(oq).rstrip() + "\n", encoding="utf-8")

    docs = [(n, (out / "spec" / f"{n}.md").read_text(encoding="utf-8")) for n in documents
            if (out / "spec" / f"{n}.md").exists()]
    page_stamp = f"<!-- reverse-document digest: {page_digest(out, documents)} -->"
    images = {}
    for v in data.get("screens", []):
        if not v.get("image"):
            continue
        path = model.asset_path(out, v["image"], "screens")
        if path.is_file():
            mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
            images[v["image"]] = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    script = (out / DECK).read_text(encoding="utf-8") if (out / DECK).exists() else None
    for image in DECK_IMAGE.findall(script or ""):
        path = model.asset_path(out, image, "screens")
        if image not in images and path.is_file():
            mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
            images[image] = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    issued = datetime.date.today().isoformat()
    extra = {"images": images, "delta": delta, "pal": pal, "logo": logo, "issued": issued}
    (out / "report.html").write_text(report.page(data, docs, svgs, t, titles, page_stamp, GRADES, **extra),
                                     encoding="utf-8")
    (out / "print.html").write_text(report.page(data, docs, svgs, t, titles, page_stamp, GRADES, edition="print",
                                                **extra), encoding="utf-8")
    flow = generated.screen_pages(data, claims, t, slides.FLOW_BOX)
    (out / "slides.html").write_text(slides.deck(data, svgs, images, t, page_stamp, issued, pal, logo, flow, docs,
                                                 script), encoding="utf-8")
    if review.recorded(data):
        (out / "review.md").write_text(review.markdown(data, t, stamp), encoding="utf-8")
        (out / "review.html").write_text(review.html_page(data, t, stamp, pal, logo), encoding="utf-8")
    else:
        for name in review.FILES:
            stale = output.file(out / name)
            if stale.is_file() and DIGEST.search(stale.read_text(encoding="utf-8")):
                stale.unlink()
    write_manifest(out, data, detected_brand)
    print(f"rendered {out / 'report.html'}, {out / 'index.md'}, {out / 'evidence.md'}, "
          f"{len(svgs)} diagram(s) in {out / 'diagrams'}")


def _main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("merge")
    m.add_argument("ledger")
    m.add_argument("fragments", nargs="+")
    r = sub.add_parser("render")
    r.add_argument("out")
    c = sub.add_parser("check")
    c.add_argument("out")
    c.add_argument("--repo", help="checkout to resolve sources in (default: meta.repo)")
    args = parser.parse_args(argv)
    if args.cmd == "merge":
        merge(args.ledger, args.fragments)
        return 0
    if args.cmd == "render":
        render(args.out)
        return 0
    problems, counts = check(args.out, args.repo)
    problems += missing_deliverables(args.out)
    for p in problems:
        print(f"MISS {p}", file=sys.stderr)
    if problems:
        print(f"check FAILED - {len(problems)} problem(s)", file=sys.stderr)
        return 1
    print("check ok - " + ", ".join(f"{n} {k}" for k, n in counts.items()))
    return 0


def main(argv=None):
    try:
        return _main(argv)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, GitError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
