#!/usr/bin/env python3
"""Extract API operations from OpenAPI, GraphQL and protobuf files at one revision.

    apispec.py <checkout> [--rev REV] [--path PREFIX]... [--out FRAGMENT.json]

OpenAPI 3 and Swagger 2 in JSON or YAML (the block-style subset specifications
use: mappings, sequences, scalars, flow lists, block strings; no anchors or
tags), GraphQL SDL (fields of Query, Mutation and Subscription) and protobuf
services (rpc). Writes a ledger fragment of `endpoints`, each with its method,
path, summary, parameters, responses, authentication and the path:line that
defines it. The agent then adds tags (reference/model-schema.md). Endpoints that
exist only in code (an Express route) are entered by hand from the inventory.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gitio import GitError, Repo  # noqa: E402
from inventory import SKIP_DIR, TEST_PATH  # noqa: E402

METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")


class Map(dict):
    """A YAML mapping that remembers the line of each key."""

    def __init__(self):
        super().__init__()
        self.lines = {}


def scalar(text):
    text = text.strip()
    if not text or text in ("~", "null"):
        return None
    if text[0] in "\"'" and text[-1] == text[0] and len(text) > 1:
        return text[1:-1].replace("''", "'") if text[0] == "'" else json.loads(text)
    if text in ("true", "false"):
        return text == "true"
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [scalar(x) for x in re.split(r",\s*", inner)] if inner else []
    if text.startswith("{") and text.endswith("}"):
        out = Map()
        for part in filter(None, (x.strip() for x in text[1:-1].split(","))):
            k, _, v = part.partition(":")
            out[scalar(k)] = scalar(v)
        return out
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def strip_comment(line):
    quote = None
    for i, ch in enumerate(line):
        if quote:
            quote = None if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


def parse_yaml(text):
    """Parse the block YAML subset; returns nested Map/list/scalars."""
    rows = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = strip_comment(lines[i])
        if raw.strip() and not raw.strip().startswith(("---", "...")):
            indent = len(raw) - len(raw.lstrip(" "))
            body = raw.strip()
            m = re.match(r"^(-\s+)?([^\s\"'][^:]*?|\"[^\"]*\"|'[^']*'):\s*([|>][-+]?)\s*$", body)
            if m:
                block, j = [], i + 1
                while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip(" ")) > indent):
                    block.append(lines[j].strip())
                    j += 1
                joiner = "\n" if m.group(3).startswith("|") else " "
                value = json.dumps(joiner.join(block).strip())
                body = f"{m.group(1) or ''}{m.group(2)}: {value}"
                rows.append((indent, body, i + 1))
                i = j
                continue
            rows.append((indent, body, i + 1))
        i += 1
    value, _ = node(rows, 0, rows[0][0] if rows else 0)
    return value


KEY = re.compile(r"^(\"[^\"]*\"|'[^']*'|[^\s\"'#][^:]*?):(?:\s+(.*))?$")


def node(rows, i, indent):
    if i >= len(rows):
        return None, i
    if rows[i][1].startswith("- ") or rows[i][1] == "-":
        items = []
        while i < len(rows) and rows[i][0] == indent and (rows[i][1].startswith("- ") or rows[i][1] == "-"):
            rest = rows[i][1][1:].strip()
            if not rest:
                value, i = node(rows, i + 1, rows[i + 1][0] if i + 1 < len(rows) else indent + 2)
                items.append(value)
                continue
            if KEY.match(rest):
                sub = [(indent + 2, rest, rows[i][2])]
                j = i + 1
                while j < len(rows) and rows[j][0] > indent:
                    sub.append(rows[j])
                    j += 1
                value, _ = node(sub, 0, indent + 2)
                items.append(value)
                i = j
            else:
                items.append(scalar(rest))
                i += 1
        return items, i
    out = Map()
    while i < len(rows) and rows[i][0] == indent:
        m = KEY.match(rows[i][1])
        if not m:
            return scalar(rows[i][1]), i + 1
        key, rest, line = scalar(m.group(1)), m.group(2), rows[i][2]
        out.lines[key] = line
        if rest is None or rest == "":
            if i + 1 < len(rows) and rows[i + 1][0] > indent:
                out[key], i = node(rows, i + 1, rows[i + 1][0])
            elif i + 1 < len(rows) and rows[i + 1][0] == indent and rows[i + 1][1].startswith("-"):
                out[key], i = node(rows, i + 1, indent)
            else:
                out[key], i = None, i + 1
        else:
            out[key], i = scalar(rest), i + 1
    return out, i


def json_lines(text, data):
    """Line of each path key in a JSON OpenAPI document."""
    start = text.find('"paths"')
    lines = {}
    for path in (data.get("paths") or {}):
        at = text.find(json.dumps(path), max(start, 0))
        if at >= 0:
            lines[path] = text.count("\n", 0, at) + 1
    return lines


def resolve(spec, ref):
    node_ = spec
    for part in ref.lstrip("#/").split("/"):
        node_ = (node_ or {}).get(part)
    return node_ or {}


def openapi(path, text, spec, lines):
    out = []
    global_auth = [next(iter(s), "") for s in spec.get("security") or [] if s]
    for api_path, item in (spec.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        shared = item.get("parameters") or []
        for method in METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            request = []
            for prm in shared + (op.get("parameters") or []):
                if isinstance(prm, dict) and "$ref" in prm:
                    prm = resolve(spec, prm["$ref"])
                if not isinstance(prm, dict) or not prm.get("name"):
                    continue
                schema = prm.get("schema") or {}
                request.append({"name": prm["name"], "in": prm.get("in", "query"),
                                "type": schema.get("type") or prm.get("type"), "required": bool(prm.get("required")),
                                "description": prm.get("description")})
            body = (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema") or {}
            if "$ref" in body:
                body = resolve(spec, body["$ref"])
            needed = set(body.get("required") or [])
            for name, prop in (body.get("properties") or {}).items():
                prop = prop if isinstance(prop, dict) else {}
                request.append({"name": name, "in": "body", "type": prop.get("type"), "required": name in needed,
                                "description": prop.get("description")})
            responses = [{"status": str(code), "meaning": (r or {}).get("description") if isinstance(r, dict) else None}
                         for code, r in (op.get("responses") or {}).items()]
            auth = [next(iter(s), "") for s in op["security"] if s] if "security" in op else global_auth
            out.append({"method": method.upper(), "path": api_path,
                        "summary": op.get("summary") or op.get("operationId") or op.get("description"),
                        "auth": ", ".join(a for a in auth if a) or None, "request": request, "responses": responses,
                        "ref": f"{path}:{lines.get(api_path, 1)}"})
    return out


GQL_TYPE = re.compile(r"\b(?:extend\s+)?type\s+(Query|Mutation|Subscription)\s*\{", re.S)
GQL_FIELD = re.compile(r"^\s*(\w+)\s*(\(([^)]*)\))?\s*:\s*([\w\[\]!]+)", re.M)
PROTO_SERVICE = re.compile(r"\bservice\s+(\w+)\s*\{")
PROTO_RPC = re.compile(r"\brpc\s+(\w+)\s*\(\s*(stream\s+)?([\w.]+)\s*\)\s*returns\s*\(\s*(stream\s+)?([\w.]+)\s*\)")


def body_of(text, open_at):
    depth = 0
    for i in range(open_at, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[open_at + 1:i], open_at + 1
    return text[open_at + 1:], open_at + 1


def graphql(path, text):
    out = []
    for m in GQL_TYPE.finditer(text):
        body, base = body_of(text, m.end() - 1)
        for f in GQL_FIELD.finditer(body):
            args = []
            for arg in filter(None, (a.strip() for a in re.split(r"[,\n]", f.group(3) or ""))):
                name, _, kind = arg.partition(":")
                kind = kind.split("=")[0].strip()
                args.append({"name": name.strip(), "in": "body", "type": kind, "required": kind.endswith("!"),
                             "description": None})
            line = text.count("\n", 0, base + f.start(1)) + 1
            out.append({"method": m.group(1).upper(), "path": f.group(1), "summary": f"{m.group(1)}.{f.group(1)}: {f.group(4)}",
                        "auth": None, "request": args, "responses": [{"status": f.group(4), "meaning": None}],
                        "ref": f"{path}:{line}"})
    return out


def protobuf(path, text):
    out = []
    for m in PROTO_SERVICE.finditer(text):
        body, base = body_of(text, m.end() - 1)
        for r in PROTO_RPC.finditer(body):
            line = text.count("\n", 0, base + r.start(1)) + 1
            out.append({"method": "RPC", "path": r.group(1), "summary": f"{m.group(1)}.{r.group(1)}",
                        "auth": None, "request": [{"name": r.group(3), "in": "body", "type": "message",
                                                   "required": True, "description": "stream" if r.group(2) else None}],
                        "responses": [{"status": r.group(5), "meaning": "stream" if r.group(4) else None}],
                        "ref": f"{path}:{line}"})
    return out


def extract(repo, prefixes=()):
    paths = [p for p in repo.paths()
             if not SKIP_DIR.search(p) and not TEST_PATH.search(p)
             and (not prefixes or p.startswith(tuple(prefixes)))
             and Path(p).suffix in (".json", ".yaml", ".yml", ".graphql", ".gql", ".proto")]
    found = []
    for path, text in repo.read_many(sorted(paths)):
        suffix = Path(path).suffix
        if suffix in (".graphql", ".gql"):
            found += graphql(path, text)
        elif suffix == ".proto":
            found += protobuf(path, text)
        elif re.search(r"""^\s*["']?(openapi|swagger)["']?\s*:""", text, re.M):
            try:
                spec = json.loads(text) if suffix == ".json" else parse_yaml(text)
            except (ValueError, IndexError) as exc:
                print(f"warning: {path}: could not parse ({exc}); enter its endpoints by hand", file=sys.stderr)
                continue
            if not isinstance(spec, dict):
                continue
            lines = json_lines(text, spec) if suffix == ".json" else getattr(spec.get("paths"), "lines", {})
            found += openapi(path, text, spec, lines)
    for i, e in enumerate(found, 1):
        e.update(id=f"N-{i:03d}", tags=[], covers=[])
    return found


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
    endpoints = extract(repo, args.path)
    text = json.dumps({"endpoints": endpoints}, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    print(f"{len(endpoints)} endpoints at {repo.revision[:12]}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
