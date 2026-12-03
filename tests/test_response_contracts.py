"""Response contracts survive the public restoration workflow."""
import html
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

import fixture


ORDER_REF = "#/components/schemas/Order"
MONEY_REF = "#/components/schemas/Money"
REMOTE_REF = "remote.json#/Totals"


def openapi(responses, schemas):
    return {
        "openapi": "3.1.0",
        "info": {"title": "Shop", "version": "1"},
        "paths": {
            "/orders/{id}": {"get": {"summary": "Read an order", "responses": responses}},
            "/health": {"get": {"summary": "Check readiness",
                                "responses": {"204": {"description": "Ready"}}}},
        },
        "components": {"schemas": schemas},
    }


class ResponseContracts(unittest.TestCase):
    def setUp(self):
        tmp = fixture.tmpdir()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo, self.original = fixture.make_repo(self.base)

    def cli(self, script, *args):
        result = subprocess.run([sys.executable, str(fixture.SCRIPTS / script), *map(str, args)],
                                capture_output=True, text=True, env=fixture.GIT_ENV)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def commit(self, spec):
        fixture.write(self.repo / "api.json", spec)
        fixture.git(self.repo, "add", "api.json")
        fixture.git(self.repo, "commit", "-qm", "Update the API contract")
        return fixture.git(self.repo, "rev-parse", "HEAD")

    def restore(self, name, revision, *extract_args):
        out = fixture.make_out(self.base / name, self.repo, self.original)
        extracted_path = out / "extracted.json"
        result = self.cli("apispec.py", self.repo, "--rev", revision, "--out", extracted_path, *extract_args)
        fragment = json.loads(extracted_path.read_text(encoding="utf-8"))
        metadata = fixture.ledger(self.repo, revision)["meta"]
        metadata["documents"].append("api")
        del metadata["not_applicable"]["api"]
        fragment.update(meta=metadata, claims=[], sources=[])
        for index, endpoint in enumerate(fragment["endpoints"], 6):
            claim_id = f"C-{index:03d}"
            source_id = f"S-{index:03d}"
            endpoint["tags"] = [claim_id]
            fragment["sources"].append({"id": source_id, "kind": "doc", "ref": endpoint["ref"],
                                        "quote": json.dumps(endpoint["path"])})
            fragment["claims"].append({"id": claim_id, "doc": "api", "grade": "stated",
                                       "statement": endpoint["summary"], "sources": [source_id]})
        fragment_path = out / "reviewed.json"
        fixture.write(fragment_path, fragment)
        self.cli("ledger.py", "merge", out / "ledger.json", fragment_path)
        self.cli("ledger.py", "render", out)
        fixture.deliver(out)
        self.cli("ledger.py", "check", out)
        model = json.loads((out / "ledger.json").read_text(encoding="utf-8"))
        return out, {entry["path"]: entry for entry in model["endpoints"]}, result.stderr

    def test_referenced_type_change_reaches_the_document_and_comparison(self):
        responses = {"200": {"description": "Order details", "content": {
            "application/json": {"schema": {"$ref": ORDER_REF}},
            "text/plain": {"schema": {"type": "string", "const": "配送\u0085状況\u2028連絡\u2029完了"}},
        }}}
        order = {"type": "object", "required": ["total"], "properties": {
            "total": {"$ref": MONEY_REF}, "previous": {"$ref": ORDER_REF},
        }}
        old_sha = self.commit(openapi(responses, {"Order": order, "Money": {"type": "integer"}}))
        new_sha = self.commit(openapi(responses, {"Order": order, "Money": {"type": "string"}}))

        old, previous, _ = self.restore("old", old_sha)
        new, current, _ = self.restore("new", new_sha)
        comparison = self.cli("compare.py", old, new).stdout
        self.assertRegex(comparison, r'GET[^\n]*/orders/\{id\}[^\n]*Money[^\n]*"integer"[^\n]*→[^\n]*"string"')
        old_json = previous["/orders/{id}"]["responses"][0]["content"]["application/json"]
        self.assertEqual(old_json["references"][MONEY_REF], {"type": "integer"})
        response = current["/orders/{id}"]["responses"][0]
        self.assertEqual(response["content"]["application/json"], {
            "schema": {"$ref": ORDER_REF}, "references": {ORDER_REF: order, MONEY_REF: {"type": "string"}},
        })
        plain = responses["200"]["content"]["text/plain"]["schema"]
        self.assertEqual(response["content"]["text/plain"]["schema"], plain)
        for path in (new / "spec/api.md", new / "report.html", new / "print.html"):
            with self.subTest(path=path.name):
                output = html.unescape(path.read_text(encoding="utf-8"))
                for token in ("Order details", "application/json", "text/plain", ORDER_REF, MONEY_REF,
                              '"required"', '"total"', '"type": "string"'):
                    self.assertIn(token, output)
        report = (new / "report.html").read_text(encoding="utf-8")
        blocks = [json.loads(html.unescape(block)) for block in re.findall(r"<pre><code>(.*?)</code></pre>", report, re.S)]
        self.assertIn({"schema": plain}, blocks)

    def test_unresolved_body_reference_preserves_boolean_schema_and_other_operations(self):
        responses = {"200": {"description": "Order details", "content": {
            "application/json": {"schema": {"$ref": REMOTE_REF}},
            "application/problem+json": {"schema": False},
        }}}
        revision = self.commit(openapi(responses, {}))
        out, endpoints, diagnostics = self.restore("unresolved", revision)

        self.assertIn(REMOTE_REF, diagnostics)
        content = endpoints["/orders/{id}"]["responses"][0]["content"]
        self.assertEqual(content["application/json"]["schema"], {"$ref": REMOTE_REF})
        self.assertEqual(content["application/json"]["unresolved"], [REMOTE_REF])
        self.assertIs(content["application/problem+json"]["schema"], False)
        self.assertEqual(endpoints["/health"]["responses"], [{"status": "204", "meaning": "Ready"}])
        output = html.unescape((out / "report.html").read_text(encoding="utf-8"))
        self.assertIn("Ready", output)
        self.assertIn(REMOTE_REF, output)
        self.assertRegex(output, r"(?i)unresolved")

    def test_response_objects_and_stream_items_are_preserved(self):
        document = openapi({
            "200": {"$ref": "#/components/responses/List", "description": "Orders for this request"},
            "404": {"$ref": "other.yaml#/OrdersMissing", "description": "Unavailable"},
        }, {})
        document["openapi"] = "3.2.0"
        document["components"].update(
            responses={"List": {"description": "Generic response", "content": {
                "application/jsonl": {"$ref": "#/components/mediaTypes/OrderStream"},
                "application/yaml": {"$ref": "other.yaml#/OrderMedia"},
            }}},
            mediaTypes={"OrderStream": {"itemSchema": {"type": "integer"}}},
        )
        out, endpoints, diagnostics = self.restore("stream", self.commit(document))
        ok, missing = endpoints["/orders/{id}"]["responses"]
        self.assertEqual(ok["meaning"], "Orders for this request")
        self.assertEqual(ok["content"]["application/jsonl"], {"itemSchema": {"type": "integer"}})
        self.assertEqual(ok["content"]["application/yaml"], {"unresolved_ref": "other.yaml#/OrderMedia"})
        self.assertEqual(missing, {"status": "404", "meaning": "Unavailable", "unresolved_ref": "other.yaml#/OrdersMissing"})
        self.assertIn("other.yaml#/OrdersMissing", diagnostics)
        self.assertIn("/health", endpoints)
        chapter = (out / "spec/api.md").read_text(encoding="utf-8")
        for token in ('"itemSchema"', "other.yaml#/OrdersMissing", "other.yaml#/OrderMedia"):
            self.assertIn(token, chapter)

    def test_split_response_compares_the_shared_schema_at_each_commit(self):
        entry_path = "api/entry.json"
        document = openapi({
            "200": {"$ref": "../shared/http/response.yaml", "description": "Order at the requested revision"},
        }, {})
        document["openapi"] = "3.2.0"
        fixture.write(self.repo / entry_path, document)
        fixture.write(self.repo / "shared/http/response.yaml", (
            "description: Generic response\n"
            "content:\n"
            "  application/json:\n"
            "    $ref: './formats.yaml#/OrderMedia'\n"
        ))
        fixture.write(self.repo / "shared/http/formats.yaml", (
            "OrderMedia:\n"
            "  schema:\n"
            "    $ref: '../models/order.yaml#/Order'\n"
        ))
        fixture.write(self.repo / "shared/models/order.yaml", (
            "Order:\n"
            "  type: object\n"
            "  properties:\n"
            "    previous:\n"
            "      $ref: './amount%20types.yaml#%2FData'\n"
            "    local:\n"
            "      $ref: '#/Amount'\n"
            "Amount:\n"
            "  type: boolean\n"
        ))
        amount_path = "shared/models/amount types.yaml"
        amount_document = (
            "Data:\n"
            "  type: object\n"
            "  properties:\n"
            "    order:\n"
            "      $ref: './order.yaml#/Order'\n"
            "    subtotal:\n"
            "      $ref: '#/Amount'\n"
            "Amount:\n"
            "  type: {}\n"
        )
        fixture.write(self.repo / amount_path, amount_document.format("integer"))
        fixture.git(self.repo, "add", "api", "shared")
        fixture.git(self.repo, "commit", "-qm", "Declare split response")
        old_sha = fixture.git(self.repo, "rev-parse", "HEAD")

        fixture.write(self.repo / amount_path, amount_document.format("string"))
        fixture.git(self.repo, "commit", "-qam", "Change only shared amount type")
        new_sha = fixture.git(self.repo, "rev-parse", "HEAD")
        fixture.write(self.repo / amount_path, amount_document.format("number"))
        self.assertEqual(fixture.git(self.repo, "diff", "--name-only", old_sha, new_sha), amount_path)

        old, previous, _ = self.restore("split-old", old_sha, "--path", entry_path)
        new, current, diagnostics = self.restore("split-new", new_sha, "--path", entry_path)
        self.assertNotIn("warning:", diagnostics)
        response = current["/orders/{id}"]["responses"][0]
        self.assertEqual((response["status"], response["meaning"]), ("200", "Order at the requested revision"))
        body = response["content"]["application/json"]
        self.assertEqual(body["schema_document"], "shared/http/formats.yaml")
        self.assertEqual(body["schema"], {"$ref": "../models/order.yaml#/Order"})
        references = body["references"]
        order_ref = "shared/models/order.yaml#/Order"
        local_ref = "shared/models/order.yaml#/Amount"
        amount_ref = "shared/models/amount%20types.yaml#/Amount"
        data_ref = "shared/models/amount%20types.yaml#/Data"
        self.assertEqual(set(references), {order_ref, local_ref, amount_ref, data_ref})
        self.assertEqual(references[local_ref], {"type": "boolean"})
        self.assertEqual(references[amount_ref], {"type": "string"})
        self.assertEqual(references[data_ref]["properties"]["order"], {"$ref": "./order.yaml#/Order"})
        old_body = previous["/orders/{id}"]["responses"][0]["content"]["application/json"]
        self.assertEqual(old_body["references"][amount_ref], {"type": "integer"})
        self.assertEqual(current["/health"]["responses"], [{"status": "204", "meaning": "Ready"}])
        comparison = self.cli("compare.py", old, new).stdout
        self.assertRegex(comparison, rf'{re.escape(amount_ref)}[^\n]*`"integer"` → `"string"`')

        for path in (new / "spec/api.md", new / "report.html", new / "print.html"):
            with self.subTest(path=path.name):
                output = html.unescape(path.read_text(encoding="utf-8"))
                self.assertIn(amount_ref, output)
                self.assertIn('"type": "string"', output)
                self.assertNotIn('"type": "number"', output)

    def test_split_response_keeps_unresolved_siblings_and_uses_only_tracked_dependencies(self):
        entry_path = "api/entry.json"
        missing_ref = "../shared/not-at-revision.yaml"
        document = openapi({
            "200": {"$ref": "../shared/responses.yaml#/Order"},
            "404": {"$ref": missing_ref, "description": "Unavailable"},
        }, {})
        fixture.write(self.repo / entry_path, document)
        fixture.write(self.repo / "shared/responses.yaml", (
            "Order:\n"
            "  description: Committed response\n"
            "  content:\n"
            "    application/json:\n"
            "      schema:\n"
            "        $ref: './body.yaml'\n"
        ))
        fixture.write(self.repo / "shared/body.yaml", "{type: integer} # a standalone schema\n")
        fixture.git(self.repo, "add", "api", "shared")
        fixture.git(self.repo, "commit", "-qm", "Declare the committed responses")
        revision = fixture.git(self.repo, "rev-parse", "HEAD")
        fixture.write(self.repo / "shared/not-at-revision.yaml", "description: Future response\n")
        fixture.git(self.repo, "add", "shared/not-at-revision.yaml")
        fixture.git(self.repo, "commit", "-qm", "Add dependency in a later revision")

        out, endpoints, diagnostics = self.restore("split-partial", revision, "--path", entry_path)
        ok, missing = endpoints["/orders/{id}"]["responses"]
        self.assertEqual(ok["meaning"], "Committed response")
        self.assertEqual(ok["content"]["application/json"]["references"], {
            "shared/body.yaml#": {"type": "integer"},
        })
        self.assertEqual(missing, {"status": "404", "meaning": "Unavailable", "unresolved_ref": missing_ref})
        self.assertIn(missing_ref, diagnostics)
        self.assertIn("/health", endpoints)
        chapter = (out / "spec/api.md").read_text(encoding="utf-8")
        self.assertIn(missing_ref, chapter)
        self.assertNotIn("Future response", chapter)

    def test_response_schema_dependencies_require_regular_files_and_literal_path_separators(self):
        entry_path = "api/entry.json"
        alias = "../shared/alias.yaml"
        encoded_separator = "../shared%2Fbody.json"
        blocked = {
            "text/plain": alias,
            "application/problem+json": encoded_separator,
            "application/network+json": "https://example.invalid/body.json",
            "application/absolute+json": "/shared/body.json",
            "application/outside+json": "../../shared/body.json",
        }
        document = openapi({
            "200": {"description": "Schemas", "content": {
                "application/json": {"schema": {"$ref": "../shared/body.json"}},
                **{media: {"schema": {"$ref": ref}} for media, ref in blocked.items()},
            }},
        }, {})
        fixture.write(self.repo / entry_path, document)
        fixture.write(self.repo / "shared/body.json", {"type": "integer"})
        fixture.write(self.repo / "shared/true", "type: string\n")
        (self.repo / "shared/alias.yaml").symlink_to("true")
        fixture.git(self.repo, "add", "api", "shared")
        fixture.git(self.repo, "commit", "-qm", "Declare a regular schema and unsupported references")
        revision = fixture.git(self.repo, "rev-parse", "HEAD")

        _, endpoints, diagnostics = self.restore("file-boundary", revision, "--path", entry_path)
        content = endpoints["/orders/{id}"]["responses"][0]["content"]
        self.assertEqual(content["application/json"]["references"], {"shared/body.json#": {"type": "integer"}})
        for media, ref in blocked.items():
            with self.subTest(media=media):
                self.assertEqual(content[media], {"schema": {"$ref": ref}, "unresolved": [ref]})
                self.assertIn(ref, diagnostics)

    def test_high_precision_numeric_constraints_do_not_collapse_in_comparison(self):
        responses = {"200": {"description": "Count", "content": {
            "application/json": {"schema": {"maximum": "INSERT_MAXIMUM"}},
        }}}
        template = json.dumps(openapi(responses, {}), indent=2)
        before = self.commit(template.replace('"INSERT_MAXIMUM"', "9007199254740992.125"))
        after = self.commit(template.replace('"INSERT_MAXIMUM"', "9007199254740992.126"))
        old, _, _ = self.restore("precision-before", before)
        new, endpoints, _ = self.restore("precision-after", after)
        response = endpoints["/orders/{id}"]["responses"][0]["content"]["application/json"]
        self.assertEqual(response["exact_numbers"], {"/schema/maximum": "9007199254740992.126"})
        comparison = self.cli("compare.py", old, new).stdout
        self.assertIn('`"9007199254740992.125"` → `"9007199254740992.126"`', comparison)
        self.assertIn("9007199254740992.126", (new / "report.html").read_text(encoding="utf-8"))

    def test_swagger_response_without_produces_keeps_its_schema(self):
        spec = {
            "swagger": "2.0", "info": {"title": "Shop", "version": "1"},
            "paths": {"/orders": {"get": {"summary": "List orders", "responses": {
                "200": {"description": "Orders", "schema": {"type": "array", "items": {"type": "integer"}}},
            }}}},
        }
        revision = self.commit(spec)
        out, endpoints, _ = self.restore("swagger", revision)

        response = endpoints["/orders"]["responses"][0]
        self.assertEqual(response["body"]["schema"], {"type": "array", "items": {"type": "integer"}})
        self.assertIn('"type": "integer"', (out / "spec/api.md").read_text(encoding="utf-8"))

    def test_swagger_operation_media_type_replaces_the_global_default(self):
        response = {"200": {"description": "Orders", "schema": {"type": "string"}}}
        spec = {
            "swagger": "2.0", "info": {"title": "Shop", "version": "1"}, "produces": ["application/json"],
            "paths": {
                "/orders": {"get": {"summary": "List orders", "responses": response}},
                "/export": {"get": {"summary": "Export orders", "produces": ["text/csv"], "responses": response}},
                "/raw": {"get": {"summary": "Read raw orders", "produces": [], "responses": response}},
            },
        }
        revision = self.commit(spec)
        _, endpoints, _ = self.restore("swagger-media", revision)

        for path, media in (("/orders", "application/json"), ("/export", "text/csv")):
            with self.subTest(path=path):
                self.assertEqual(endpoints[path]["responses"][0]["content"], {media: {"schema": {"type": "string"}}})
        raw = endpoints["/raw"]["responses"][0]
        self.assertNotIn("content", raw)
        self.assertEqual(raw["body"], {"schema": {"type": "string"}})
