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
import math
import posixpath
import re
import sys
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gitio import GitError, Repo, file_lines  # noqa: E402
from inventory import SKIP_DIR, TEST_PATH  # noqa: E402
from model import pointer_part, response_body_problems  # noqa: E402
import output  # noqa: E402

METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")
SCHEMA_MAPS = ("properties", "patternProperties", "dependentSchemas", "dependencies", "$defs", "definitions")
SCHEMA_LISTS = ("allOf", "anyOf", "oneOf", "prefixItems")
SCHEMA_FIELDS = ("additionalItems", "additionalProperties", "contains", "contentSchema", "else", "if",
                 "not", "propertyNames", "then", "unevaluatedItems", "unevaluatedProperties")


class Map(dict):
    """A YAML mapping that remembers the line of each key."""

    def __init__(self):
        super().__init__()
        self.lines = {}


def decimal_number(text):
    try:
        exact = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"unsupported number: {text}") from exc
    approx = float(text)
    if math.isfinite(approx) and exact == Decimal(repr(approx)):
        return approx
    return exact


def yaml_colon(text, index, quoted_key=False):
    return (text[index] == ":" and (quoted_key or index + 1 == len(text)
            or text[index + 1].isspace() or text[index + 1] in ",[]{}"))


def flow_parts(text, separator=",", maxsplit=-1):
    """Split YAML flow values without splitting quoted or nested values."""
    parts, stack, quote, start, i = [], [], None, 0, 0
    scalar_start, quoted_scalar = True, False
    while i < len(text):
        ch = text[i]
        colon = yaml_colon(text, i, quoted_scalar)
        if quote:
            if ch == "\\" and quote == '"':
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        elif ch in "\"'" and scalar_start:
            quote = ch
            scalar_start, quoted_scalar = False, True
        elif ch in "[{":
            stack.append(ch)
            scalar_start, quoted_scalar = True, False
        elif ch in "]}":
            if not stack or stack.pop() != {"]": "[", "}": "{"}[ch]:
                raise ValueError("unbalanced YAML flow value")
            scalar_start, quoted_scalar = False, False
        elif (ch == separator and (ch != ":" or colon) and not stack
              and (maxsplit < 0 or len(parts) < maxsplit)):
            parts.append(text[start:i])
            start = i + 1
            scalar_start, quoted_scalar = True, False
        elif ch == "," or colon:
            scalar_start, quoted_scalar = True, False
        elif not ch.isspace():
            scalar_start, quoted_scalar = False, False
        i += 1
    if quote or stack:
        raise ValueError("unclosed YAML flow value")
    return parts + [text[start:]]


def scalar(text):
    text = text.strip()
    if not text or text in ("~", "null"):
        return None
    if text[0] in "\"'" and text[-1] == text[0] and len(text) > 1:
        return text[1:-1].replace("''", "'") if text[0] == "'" else json.loads(text)
    if text.startswith(("&", "*", "!")):
        raise ValueError("YAML anchors, aliases and tags are not supported")
    if text in ("true", "false"):
        return text == "true"
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [scalar(x) for x in flow_parts(inner) if x.strip()] if inner else []
    if text.startswith("{") and text.endswith("}"):
        out = Map()
        for part in filter(None, (x.strip() for x in flow_parts(text[1:-1]))):
            pair = flow_parts(part, ":", maxsplit=1)
            if len(pair) != 2:
                raise ValueError("a YAML flow mapping entry needs a colon")
            key = scalar(pair[0])
            if key in out:
                raise ValueError(f"duplicate YAML key: {key!r}")
            out[key] = scalar(pair[1])
        return out
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?", text):
        return decimal_number(text)
    return text


def strip_comment(line):
    quote, scalar_start, i = None, True, 0
    quoted_scalar = False
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\" and quote == '"':
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < len(line) and line[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        elif ch in "\"'" and scalar_start:
            quote = ch
            scalar_start, quoted_scalar = False, True
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
        elif ch in "[{," or yaml_colon(line, i, quoted_scalar):
            scalar_start, quoted_scalar = True, False
        elif ch == "-" and scalar_start and i + 1 < len(line) and line[i + 1].isspace():
            pass  # A block sequence marker is followed by a new scalar.
        elif not ch.isspace():
            scalar_start, quoted_scalar = False, False
        i += 1
    return line.rstrip()


def parse_yaml(text):
    """Parse the block YAML subset; returns nested Map/list/scalars."""
    rows = []
    lines = file_lines(text)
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
    value, end = node(rows, 0, rows[0][0] if rows else 0)
    if end != len(rows):
        raise ValueError(f"unsupported YAML structure at line {rows[end][2]}")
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
                value, end = node(sub, 0, indent + 2)
                if end != len(sub):
                    raise ValueError(f"unsupported YAML structure at line {sub[end][2]}")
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
        if key in out:
            raise ValueError(f"duplicate YAML key at line {line}: {key!r}")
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


def pointer_parts(ref):
    if not isinstance(ref, str) or not ref.startswith("#"):
        raise ValueError(f"only local JSON Pointer references are supported: {ref!r}")
    fragment = uri_text(ref[1:])
    if not fragment.startswith("/"):
        raise ValueError(f"only local JSON Pointer references are supported: {ref!r}")
    parts = fragment[1:].split("/")
    if any(re.search(r"~(?![01])", part) for part in parts):
        raise ValueError(f"invalid JSON Pointer: {ref}")
    return tuple(part.replace("~1", "/").replace("~0", "~") for part in parts)


def pointer_lookup(spec, parts, ref, *, schema=False):
    value = spec
    for part in parts:
        if isinstance(value, dict):
            if schema and isinstance(value.get("$id"), str):
                raise ValueError(f"reference crosses a schema resource boundary: {ref}")
            key = part
            if key not in value and isinstance(value, Map) and re.fullmatch(r"0|[1-9]\d*", part):
                key = int(part)
            if key not in value:
                raise ValueError(f"unresolved reference: {ref}")
            value = value[key]
        elif isinstance(value, list) and re.fullmatch(r"0|[1-9]\d*", part) and int(part) < len(value):
            value = value[int(part)]
        else:
            raise ValueError(f"unresolved reference: {ref}")
    return value


def resolve(spec, ref, allow_boolean=False):
    """Resolve a local Reference Object chain without following recursive schemas."""
    seen = set()
    while True:
        pointer = pointer_parts(ref)
        if pointer in seen:
            raise ValueError(f"cyclic reference: {ref}")
        node_ = pointer_lookup(spec, pointer, ref)
        seen.add(pointer)
        if allow_boolean and isinstance(node_, bool):
            return node_
        if not isinstance(node_, dict):
            raise ValueError(f"reference does not name an object: {ref}")
        if "$ref" not in node_:
            return node_
        ref = node_["$ref"]


class UnresolvedResponse(ValueError):
    def __init__(self, reference, detail):
        super().__init__(detail)
        self.reference = reference


def uri_text(part):
    if re.search(r"%(?![0-9a-fA-F]{2})", part):
        raise ValueError(f"invalid URI escape: {part!r}")
    return unquote(part, errors="strict")


class ResponseDocuments:
    def __init__(self, entry, spec, load):
        self.entry = entry
        self.spec = spec
        self.load = load
        self.description_overrides = supports_reference_description(spec)

    def document(self, path):
        if path == self.entry:
            return self.spec
        if self.load is None:
            raise ValueError(f"referenced document unavailable: {path}")
        return self.load(path)

    def location(self, origin, ref):
        if ref != ref.strip() or any(ord(char) < 32 or char == "\\" for char in ref):
            raise ValueError(f"invalid reference URI: {ref!r}")
        uri = urlsplit(ref)
        if uri.scheme or uri.netloc or ref.startswith("/") or "?" in ref.partition("#")[0]:
            raise ValueError(f"reference must use a repository-relative file or JSON Pointer: {ref!r}")
        components = [uri_text(part) for part in uri.path.split("/")]
        if any("/" in part or "\0" in part or "\\" in part for part in components):
            raise ValueError(f"invalid reference path: {ref!r}")
        relative = "/".join(components)
        target = origin
        if relative:
            source = self.document(origin)
            if isinstance(source, dict) and "$self" in source:
                raise ValueError(f"reference uses an explicit document base URI: {ref!r}")
            target = posixpath.normpath(posixpath.join(posixpath.dirname(origin), relative))
            if target == ".." or target.startswith("../"):
                raise ValueError(f"reference leaves the repository: {ref!r}")
        if uri.fragment:
            parts = pointer_parts("#" + uri.fragment)
        else:
            parts = ()
            if target == self.entry:
                raise ValueError(f"reference needs a JSON Pointer within the entry document: {ref!r}")
        return target, parts

    def key(self, location, original):
        target, parts = location
        if target == self.entry and original.startswith("#/"):
            return original
        pointer = "".join("/" + quote(pointer_part(part), safe="") for part in parts)
        filename = "" if target == self.entry else quote(target, safe="/")
        return f"{filename}#{pointer}"

    def object(self, origin, value, label):
        value = mapping_value(value, label)
        seen = set()
        description = None
        while "$ref" in value:
            ref = value["$ref"]
            if not isinstance(ref, str):
                raise ValueError(f"{label} reference must be a string")
            if description is None and self.description_overrides:
                description = value.get("description")
            try:
                location = self.location(origin, ref)
                if location in seen:
                    raise ValueError(f"cyclic reference: {ref}")
                target, parts = location
                value = pointer_lookup(self.document(target), parts, ref)
            except ValueError as exc:
                unresolved = ref if origin == self.entry else f"{origin}: {ref}"
                raise UnresolvedResponse(unresolved, f"{origin}: {ref!r}: {exc}") from exc
            if not isinstance(value, dict):
                problem = f"reference does not name an object: {ref}"
                if target != self.entry or origin != self.entry:
                    unresolved = ref if origin == self.entry else f"{origin}: {ref}"
                    raise UnresolvedResponse(unresolved, f"{origin}: {problem}")
                raise ValueError(problem)
            origin = target
            seen.add(location)
        if description is not None:
            value = {**value, "description": description}
        return origin, value


def supports_reference_description(spec):
    return re.match(r"3\.[1-9]\d*\.", str(spec.get("openapi", ""))) is not None


def mapping_value(value, label):
    """Validate a dictionary of named values; its keys are not schema keywords."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return value


def object_value(spec, value, label):
    value = mapping_value(value, label)
    if "$ref" in value:
        return resolve(spec, value["$ref"])
    return value


def schema_value(spec, value, label):
    """Schema Objects alone may be booleans (JSON Schema 2020-12 section 4.3.2)."""
    if isinstance(value, bool):
        return value
    value = mapping_value(value, label)
    if "$ref" in value:
        return resolve(spec, value["$ref"], allow_boolean=True)
    return value


def schema_type(spec, value, label):
    if isinstance(value, bool):
        return "JSON Schema true (any value)" if value else "JSON Schema false (no valid value)"
    result = value.get("type")
    if "items" in value:
        items = schema_value(spec, value["items"], f"{label} items")
        if isinstance(items, bool):
            return f"{result or 'unspecified type'}; items: {schema_type(spec, items, label)}"
    # Do not descend into object-valued items: a recursive schema may refer to itself.
    return result


def array_value(value, label):
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{label} must be an array")
    return value


def json_schema(value):
    if not isinstance(value, (dict, bool)):
        raise ValueError("response schema must be an object or a boolean")
    pending = [value]
    while pending:
        node_ = pending.pop()
        if isinstance(node_, dict):
            if any(not isinstance(key, str) for key in node_):
                raise ValueError("response schema object keys must be strings")
            pending.extend(node_.values())
        elif isinstance(node_, list):
            pending.extend(node_)
        elif isinstance(node_, float) and not math.isfinite(node_):
            raise ValueError("response schema numbers must be finite")
    return value


def subschemas(schema):
    for key in SCHEMA_MAPS:
        children = schema.get(key)
        if isinstance(children, dict):
            yield from children.values()
    for key in SCHEMA_LISTS:
        children = schema.get(key)
        if isinstance(children, list):
            yield from children
    items = schema.get("items")
    if isinstance(items, list):
        yield from items
    else:
        yield items
    yield from (schema.get(key) for key in SCHEMA_FIELDS)


def response_schema(documents, origin, media, warn):
    bundle = {field: json_schema(media[field]) for field in ("schema", "itemSchema") if field in media}
    references, unresolved = {}, set()
    pending = [(origin, value, False) for value in bundle.values()]
    while pending:
        source, current, scoped = pending.pop()
        if not isinstance(current, dict):
            continue
        scoped = scoped or "$id" in current
        pending.extend((source, child, scoped) for child in subschemas(current))
        for keyword in ("$ref", "$dynamicRef", "$recursiveRef"):
            if keyword not in current:
                continue
            ref = current[keyword]
            if not isinstance(ref, str):
                raise ValueError(f"{keyword} in a response schema must be a string")
            try:
                if scoped or keyword != "$ref":
                    raise ValueError(f"{keyword} {ref!r} uses a schema scope or reference kind that requires manual resolution")
                location = documents.location(source, ref)
                key = documents.key(location, ref)
                if key in references:
                    continue
                filename, parts = location
                target = json_schema(pointer_lookup(documents.document(filename), parts, ref, schema=True))
            except ValueError as exc:
                unresolved.add(ref if source == documents.entry else f"{source}: {ref}")
                warn(f"{source}: {ref!r}: {exc}")
            else:
                references[key] = target
                pending.append((filename, target, False))
    if bundle and origin != documents.entry:
        bundle["schema_document"] = origin
    if references:
        bundle["references"] = references
    if unresolved:
        bundle["unresolved"] = sorted(unresolved)
    numbers = {}
    bundle = preserve_exact_numbers(bundle, "", numbers)
    if numbers:
        bundle["exact_numbers"] = numbers
    return bundle


def preserve_exact_numbers(value, path, numbers):
    if isinstance(value, Decimal):
        numbers[path] = str(value)
        return numbers[path]
    if isinstance(value, dict):
        return {k: preserve_exact_numbers(v, f"{path}/{pointer_part(k)}", numbers) for k, v in value.items()}
    if isinstance(value, list):
        return [preserve_exact_numbers(v, f"{path}/{index}", numbers) for index, v in enumerate(value)]
    return value


def response_contracts(documents, operation, warn):
    spec = documents.spec
    result = []
    for status, value in mapping_value(operation.get("responses"), "responses").items():
        if str(status).startswith("x-"):
            continue
        try:
            response_origin, response = documents.object(documents.entry, value, "response")
        except UnresolvedResponse as exc:
            warn(str(exc))
            description = value.get("description") if documents.description_overrides else None
            result.append({"status": str(status), "meaning": description, "unresolved_ref": exc.reference})
            continue
        entry = {"status": str(status), "meaning": response.get("description")}
        content = {}
        for media, definition in mapping_value(response.get("content"), "response content").items():
            try:
                origin, definition = documents.object(response_origin, definition, "response media type")
            except UnresolvedResponse as exc:
                warn(str(exc))
                content[media] = {"unresolved_ref": exc.reference}
                continue
            content[media] = response_schema(documents, origin, definition, warn)
        if "swagger" in spec and "schema" in response:
            produces = array_value(operation.get("produces", spec.get("produces")), "produces")
            bundle = response_schema(documents, response_origin, {"schema": response["schema"]}, warn)
            if produces:
                content.update(dict.fromkeys(produces, bundle))
            else:
                entry["body"] = bundle
        if content:
            entry["content"] = content
        problems = response_body_problems(entry, f"response {status}")
        if problems:
            raise ValueError("; ".join(problems))
        result.append(entry)
    return result


def authentication(value):
    """Keep alternatives and simultaneous requirements distinct in the display text."""
    alternatives = []
    for requirement in array_value(value, "security"):
        if not isinstance(requirement, dict):
            raise ValueError("a security requirement must be an object")
        schemes = []
        for name, scopes in requirement.items():
            scopes = array_value(scopes, "security scopes")
            if not all(isinstance(scope, str) for scope in scopes):
                raise ValueError("security scopes must be strings")
            schemes.append(str(name) + (f" ({', '.join(scopes)})" if scopes else ""))
        alternatives.append(" AND ".join(schemes) or "anonymous")
    return " OR ".join(f"({a})" if " AND " in a and len(alternatives) > 1 else a
                       for a in alternatives) or None


def openapi(path, text, spec, lines, load=None):
    out = []
    documents = ResponseDocuments(path, spec, load)
    global_auth = authentication(spec.get("security"))
    for api_path, item in mapping_value(spec.get("paths"), "paths").items():
        if str(api_path).startswith("x-"):
            continue
        item = object_value(spec, item, f"path {api_path}")
        shared = array_value(item.get("parameters"), "path parameters")
        for method in METHODS:
            op = item.get(method)
            if op is None:
                continue
            op = object_value(spec, op, f"{method} {api_path}")
            request = []
            parameters = {}
            for prm in shared + array_value(op.get("parameters"), "operation parameters"):
                prm = object_value(spec, prm, "parameter")
                if not isinstance(prm.get("name"), str) or not isinstance(prm.get("in"), str):
                    raise ValueError("a parameter needs a name and a location")
                parameters[(prm["in"], prm["name"])] = prm
            for prm in parameters.values():
                schema = schema_value(spec, prm.get("schema"), "parameter schema")
                request.append({"name": prm["name"], "in": prm.get("in", "query"),
                                "type": schema_type(spec, schema, "parameter schema") or prm.get("type"),
                                "required": bool(prm.get("required")),
                                "description": prm.get("description")})
            request_body = object_value(spec, op.get("requestBody"), "request body")
            content = mapping_value(request_body.get("content"), "request body content")
            media = mapping_value(content.get("application/json"), "JSON media type")
            body = schema_value(spec, media.get("schema"), "request body schema")
            body_object = body if isinstance(body, dict) else {}
            body_items = (schema_value(spec, body_object["items"], "request body items")
                          if "items" in body_object else None)
            if (isinstance(body, bool) or isinstance(body_items, bool)
                    or body_object.get("type") in ("string", "integer", "number", "boolean", "array", "null")):
                request.append({"name": "$", "in": "body", "type": schema_type(spec, body, "request body schema"),
                                "required": bool(request_body.get("required")), "description": "Entire request body"})
            needed = set(array_value(body_object.get("required"), "required properties"))
            for name, prop in mapping_value(body_object.get("properties"), "body properties").items():
                prop = schema_value(spec, prop, "property schema")
                request.append({"name": name, "in": "body", "type": schema_type(spec, prop, "property schema"),
                                "required": name in needed,
                                "description": prop.get("description") if isinstance(prop, dict) else None})
            warnings = set()
            responses = response_contracts(documents, op, warnings.add)
            for warning in sorted(warnings):
                print(f"warning: {path}: {method.upper()} {api_path}: {warning}", file=sys.stderr)
            auth = authentication(op["security"]) if "security" in op else global_auth
            out.append({"method": method.upper(), "path": api_path,
                        "summary": op.get("summary") or op.get("operationId") or op.get("description"),
                        "auth": auth, "request": request, "responses": responses,
                        "ref": f"{path}:{lines.get(api_path, 1)}"})
    return out


GQL_TYPE = re.compile(r"\b(?:extend\s+)?type\s+(Query|Mutation|Subscription)\s*\{", re.S)
GQL_FIELD = re.compile(r"^\s*(\w+)\s*(\(([^)]*)\))?\s*:\s*([\w\[\]!]+)", re.M)
PROTO_SERVICE = re.compile(r"\bservice\s+(\w+)\s*\{")
PROTO_RPC = re.compile(r"\brpc\s+(\w+)\s*\(\s*(stream\s+)?([\w.]+)\s*\)\s*returns\s*\(\s*(stream\s+)?([\w.]+)\s*\)")


def definition_syntax(text, graphql=False):
    """Mask comments and strings in LF-normalized text, preserving source offsets."""
    chars = list(text)
    i = 0
    while i < len(text):
        if ((graphql and text[i] == "#")
                or (not graphql and text.startswith("//", i))):
            end = text.find("\n", i)
            end = len(text) if end < 0 else end
        elif not graphql and text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = len(text) if end < 0 else end + 2
        elif graphql and text.startswith('"""', i):
            end = i + 3
            while end < len(text):
                if text.startswith('\\"""', end):
                    end += 4
                elif text.startswith('"""', end):
                    end += 3
                    break
                else:
                    end += 1
        elif text[i] == '"' or (not graphql and text[i] == "'"):
            quote, end = text[i], i + 1
            while end < len(text):
                if text[end] == "\\":
                    end += 2
                elif text[end] == quote:
                    end += 1
                    break
                else:
                    end += 1
            end = min(end, len(text))
        else:
            i += 1
            continue
        chars[i:end] = ["\n" if ch == "\n" else " " for ch in text[i:end]]
        i = end
    return "".join(chars)


def body_of(text, open_at):
    depth = 0
    for i in range(open_at, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[open_at + 1:i], open_at + 1
    return text[open_at + 1:], open_at + 1


def graphql(path, text):
    # Match source-location checks: CR, LF and CRLF each terminate one line.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out = []
    syntax = definition_syntax(text, graphql=True)
    for m in GQL_TYPE.finditer(syntax):
        body, base = body_of(syntax, m.end() - 1)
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
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out = []
    syntax = definition_syntax(text)
    for m in PROTO_SERVICE.finditer(syntax):
        body, base = body_of(syntax, m.end() - 1)
        for r in PROTO_RPC.finditer(body):
            line = text.count("\n", 0, base + r.start(1)) + 1
            out.append({"method": "RPC", "path": r.group(1), "summary": f"{m.group(1)}.{r.group(1)}",
                        "auth": None, "request": [{"name": r.group(3), "in": "body", "type": "message",
                                                   "required": True, "description": "stream" if r.group(2) else None}],
                        "responses": [{"status": r.group(5), "meaning": "stream" if r.group(4) else None}],
                        "ref": f"{path}:{line}"})
    return out


OPENAPI_SUFFIXES = {".json", ".yaml", ".yml"}


def parse_document(path, text):
    contents = text.lstrip("\ufeff")
    if Path(path).suffix == ".json":
        return json.loads(contents, parse_float=decimal_number), True
    if contents.lstrip().startswith(("{", "[")):
        try:
            return json.loads(contents, parse_float=decimal_number), True
        except json.JSONDecodeError:
            lines = [strip_comment(line).strip() for line in file_lines(contents)]
            lines = [line for line in lines if line]
            if len(lines) == 1:
                return scalar(lines[0]), False
            raise ValueError("multiline YAML flow at document root is not supported") from None
    return parse_yaml(contents), False


def extract(repo, prefixes=()):
    tracked = repo.paths()
    tracked_set = set(tracked)
    paths = [p for p in tracked
             if not SKIP_DIR.search(p) and not TEST_PATH.search(p)
             and (not prefixes or p.startswith(tuple(prefixes)))
             and Path(p).suffix in (".json", ".yaml", ".yml", ".graphql", ".gql", ".proto")]
    found = []

    @lru_cache(maxsize=128)
    def read_reference(path):
        if Path(path).suffix not in OPENAPI_SUFFIXES:
            return None, f"referenced document must be JSON or YAML: {path}"
        if path not in tracked_set:
            return None, f"referenced document unavailable at this revision: {path}"
        try:
            for _, text in repo.read_many([path], regular_only=True):
                return parse_document(path, text)[0], None
        except (ValueError, TypeError, IndexError, RecursionError) as exc:
            return None, f"referenced document could not be parsed: {path}: {exc}"
        return None, f"referenced document unavailable at this revision: {path}"

    def load(path):
        value, problem = read_reference(path)
        if problem:
            raise ValueError(problem)
        return value

    for path, text in repo.read_many(sorted(paths), regular_only=True):
        suffix = Path(path).suffix
        if suffix in (".graphql", ".gql"):
            found += graphql(path, text)
        elif suffix == ".proto":
            found += protobuf(path, text)
        else:
            candidate = re.search(r"""["']?\b(openapi|swagger)["']?\s*:""", text)
            if suffix != ".json" and not candidate:
                continue
            try:
                spec, is_json = parse_document(path, text)
                if not isinstance(spec, dict) or not ("openapi" in spec or "swagger" in spec):
                    continue
                lines = json_lines("\n".join(file_lines(text)), spec) if is_json else getattr(spec.get("paths"), "lines", {})
                found += openapi(path, text, spec, lines, load)
            except (ValueError, TypeError, IndexError) as exc:
                if candidate:
                    print(f"warning: {path}: could not extract ({exc}); enter its endpoints by hand", file=sys.stderr)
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
        target = output.file(args.out, repo.root) if args.out else None
        endpoints = extract(repo, args.path)
    except (GitError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = json.dumps({"endpoints": endpoints}, ensure_ascii=False, indent=2) + "\n"
    if target:
        target.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    print(f"{len(endpoints)} endpoints at {repo.revision[:12]}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
