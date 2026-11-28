"""Regression inputs for extraction mistakes that can survive source-location checks."""
import contextlib
import io
import json
import sqlite3
import unittest

import fixture  # Adds the scripts directory even when this module runs alone.
import apispec
import ledger
import schema


class Files:
    def __init__(self, files):
        self.files = files

    def paths(self):
        return list(self.files)

    def read_many(self, paths):
        for path in paths:
            yield path, self.files[path]


def api_spec(operation=None):
    return {"openapi": "3.0.0", "info": {"title": "Example", "version": "1"},
            "paths": {"/health": {"get": operation or {"responses": {"200": {"description": "OK"}}}}}}


class ApiExtraction(unittest.TestCase):
    def test_json_formatting_does_not_change_discovery(self):
        for indent in (None, 2):
            for name in ("openapi.json", "openapi.yaml"):
                with self.subTest(indent=indent, name=name):
                    found = apispec.extract(Files({name: json.dumps(api_spec(), indent=indent)}))
                    self.assertEqual([(e["method"], e["path"]) for e in found], [("GET", "/health")])
                    self.assertEqual(found[0]["responses"], [{"status": "200", "meaning": "OK"}])

    def test_unrelated_json_does_not_become_an_api(self):
        self.assertEqual(apispec.extract(Files({"package.json": '{"description":"openapi: example"}'})), [])

    def test_references_and_operation_parameter_override(self):
        spec = api_spec({"parameters": [{"name": "limit", "in": "query", "schema": {"type": "integer"},
                                          "description": "Operation override"}],
                         "requestBody": {"$ref": "#/components/requestBodies/Input"},
                         "responses": {"200": {"$ref": "#/components/responses/Success"}}})
        spec["paths"]["/health"]["parameters"] = [
            {"name": "limit", "in": "query", "schema": {"type": "string"}},
            {"$ref": "#/components/parameters/tenant~1id~0v1"}]
        spec["components"] = {
            "parameters": {"tenant/id~v1": {"$ref": "#/components/parameters/Actual"},
                           "Actual": {"name": "tenant", "in": "header", "required": True,
                                      "schema": {"$ref": "#/components/schemas/Text"}}},
            "schemas": {"Text": {"type": "string"},
                        "Input": {"type": "object", "required": ["name"],
                                  "properties": {"name": {"$ref": "#/components/schemas/Text"}}}},
            "requestBodies": {"Input": {"content": {"application/json": {
                "schema": {"$ref": "#/components/schemas/Input"}}}}},
            "responses": {"Success": {"description": "Accepted"}}}
        endpoint = apispec.extract(Files({"api.json": json.dumps(spec)}))[0]
        params = {(p["in"], p["name"]): p for p in endpoint["request"]}
        self.assertEqual(len(endpoint["request"]), 3)
        self.assertEqual(params[("query", "limit")]["type"], "integer")
        self.assertEqual(params[("query", "limit")]["description"], "Operation override")
        self.assertTrue(params[("header", "tenant")]["required"])
        self.assertEqual(params[("body", "name")]["type"], "string")
        self.assertTrue(params[("body", "name")]["required"])
        self.assertEqual(endpoint["responses"], [{"status": "200", "meaning": "Accepted"}])

    def test_invalid_references_warn_and_do_not_publish_partial_operations(self):
        cases = [("#/components/parameters/Missing", {}, "unresolved reference"),
                 ("other.yaml#/P", {}, "only local"),
                 ("#/components/parameters/A", {"A": {"$ref": "#/components/parameters/B"},
                                               "B": {"$ref": "#/components/parameters/A"}}, "cyclic"),
                 ("#/components/parameters/A", {"A": "not an object"}, "does not name an object")]
        for ref, parameters, message in cases:
            with self.subTest(ref=ref, message=message):
                broken = api_spec()
                broken["paths"]["/broken"] = {"get": {"parameters": [{"$ref": ref}]}}
                broken["components"] = {"parameters": parameters}
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    found = apispec.extract(Files({"broken.json": json.dumps(broken),
                                                  "good.json": json.dumps(api_spec())}))
                self.assertEqual(len(found), 1)
                self.assertTrue(found[0]["ref"].startswith("good.json:"))
                self.assertIn(message, stderr.getvalue())
                self.assertIn("enter its endpoints by hand", stderr.getvalue())

    def test_security_keeps_and_or_scopes_and_anonymous_access(self):
        spec = api_spec()
        spec["security"] = [{"key": [], "oauth": ["read:orders"]}, {"bearer": []}, {}]
        spec["paths"]["/health"]["post"] = {"security": [], "responses": {"204": {"description": "Done"}}}
        endpoints = apispec.extract(Files({"api.json": json.dumps(spec)}))
        self.assertEqual(endpoints[0]["auth"], "(key AND oauth (read:orders)) OR bearer OR anonymous")
        self.assertIsNone(endpoints[1]["auth"])

    def test_unsupported_yaml_is_explicit(self):
        for token in ("&shared", "*shared", "!custom"):
            with self.subTest(token=token):
                text = f"openapi: 3.0.0\npaths: {token}\n  /health:\n    get:\n      responses: {{}}\n"
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    found = apispec.extract(Files({"api.yaml": text}))
                self.assertEqual(found, [])
                self.assertIn("anchors, aliases and tags", stderr.getvalue())

    def test_yaml_flow_values_preserve_quoted_commas_and_nested_security(self):
        found = apispec.extract(Files({"api.yaml": (
            "openapi: 3.0.0\nsecurity: [{key: [], oauth: ['read:a', 'write:b']}]\n"
            "paths:\n  /health:\n    get:\n      responses:\n"
            "        '200': {description: \"Accepted, with warnings\"}\n")}))
        self.assertEqual(found[0]["responses"], [{"status": "200", "meaning": "Accepted, with warnings"}])
        self.assertEqual(found[0]["auth"], "key AND oauth (read:a, write:b)")

    def test_yaml_plain_scalar_apostrophes_do_not_start_quotes(self):
        for description in ("User's resource", "An 'embedded' phrase", 'An "embedded" phrase',
                            "key:'value", 'key:"value', "https://example.invalid/a:'b"):
            with self.subTest(description=description):
                found = apispec.extract(Files({"api.yaml": (
                    "openapi: 3.0.0\npaths:\n  /health:\n    get:\n      responses:\n"
                    f"        '200': {{description: {description}}} # response comment\n")}))
                self.assertEqual(found[0]["responses"], [{"status": "200", "meaning": description}])

    def test_yaml_compact_quoted_mapping_keeps_its_quoted_value(self):
        found = apispec.extract(Files({"api.yaml": (
            "openapi: 3.0.0\npaths:\n  /health:\n    get:\n      responses:\n"
            "        '200': {\"description\":\"A comma, and # literal\"} # comment\n")}))
        self.assertEqual(found[0]["responses"], [{"status": "200", "meaning": "A comma, and # literal"}])

    def test_ref_is_a_valid_property_name(self):
        schema_object = {"type": "object", "required": ["$ref"], "properties": {
            "$ref": {"type": "string", "description": "A literal user field"},
            "other": {"$ref": "#/components/schemas/Value"}}}
        for use_reference in (False, True):
            with self.subTest(use_reference=use_reference):
                body = {"$ref": "#/components/schemas/Input"} if use_reference else schema_object
                spec = api_spec({"requestBody": {"content": {"application/json": {"schema": body}}}})
                spec["components"] = {"schemas": {"Input": schema_object, "Value": {"type": "integer"}}}
                found = apispec.extract(Files({"api.json": json.dumps(spec)}))
                params = {item["name"]: item for item in found[0]["request"]}
                self.assertEqual(params["$ref"]["type"], "string")
                self.assertTrue(params["$ref"]["required"])
                self.assertEqual(params["other"]["type"], "integer")

    def test_boolean_parameter_schemas_keep_other_operations(self):
        for value in (False, True):
            for referenced in (False, True):
                with self.subTest(value=value, referenced=referenced):
                    parameter_schema = {"$ref": "#/components/schemas/Alias"} if referenced else value
                    spec = api_spec()
                    spec["openapi"] = "3.1.0"
                    spec["components"] = {"schemas": {"Value": value, "Alias": {"$ref": "#/components/schemas/Value"}}}
                    spec["paths"]["/foo"] = {"get": {"parameters": [
                        {"name": "q", "in": "query", "schema": parameter_schema},
                        {"name": "flag", "in": "query", "schema": {"type": "boolean"}}],
                        "responses": {"200": {"description": "OK", "content": {
                            "application/json": {"schema": parameter_schema}}}}}}
                    endpoints = apispec.extract(Files({"api.json": json.dumps(spec, indent=2)}))
                    by_path = {endpoint["path"]: endpoint for endpoint in endpoints}
                    self.assertEqual(set(by_path), {"/health", "/foo"})
                    params = {p["name"]: p for p in by_path["/foo"]["request"]}
                    self.assertIn("JSON Schema true" if value else "JSON Schema false", params["q"]["type"])
                    self.assertIn("any value" if value else "no valid value", params["q"]["type"])
                    self.assertEqual(params["flag"]["type"], "boolean")
                    self.assertEqual(by_path["/foo"]["responses"], [{"status": "200", "meaning": "OK"}])

    def test_boolean_body_and_property_schemas_keep_meaning(self):
        for value in (False, True):
            for referenced in (False, True):
                with self.subTest(value=value, referenced=referenced):
                    value_schema = {"$ref": "#/components/schemas/Value"} if referenced else value
                    spec = api_spec()
                    spec["openapi"] = "3.1.0"
                    spec["components"] = {"schemas": {"Value": value}}
                    for path, body in (("/body", value_schema), ("/object", {"type": "object",
                                       "required": ["field"], "properties": {"field": value_schema}})):
                        spec["paths"][path] = {"post": {"requestBody": {"required": True,
                            "content": {"application/json": {"schema": body}}}}}
                    endpoints = {e["path"]: e for e in apispec.extract(Files({"api.json": json.dumps(spec)}))}
                    self.assertEqual(set(endpoints), {"/health", "/body", "/object"})
                    for path, name in (("/body", "$"), ("/object", "field")):
                        row = endpoints[path]["request"][0]
                        self.assertEqual((row["name"], row["in"], row["required"]), (name, "body", True))
                        self.assertIn("any value" if value else "no valid value", row["type"])

    def test_boolean_items_preserve_constraints_without_recursing_through_objects(self):
        spec = api_spec()
        spec["openapi"] = "3.1.0"
        spec["components"] = {"schemas": {
            "NoItems": False, "Recursive": {"type": "array", "items": {"$ref": "#/components/schemas/Recursive"}}}}
        spec["paths"]["/arrays"] = {"post": {
            "parameters": [{"name": "values", "in": "query", "schema": {"type": "array", "items": True}},
                           {"name": "recursive", "in": "query", "schema": {"$ref": "#/components/schemas/Recursive"}}],
            "requestBody": {"content": {"application/json": {"schema": {
                "type": "array", "prefixItems": [{"type": "string"}],
                "items": {"$ref": "#/components/schemas/NoItems"}}}}}}}
        spec["paths"]["/properties"] = {"post": {"requestBody": {"content": {"application/json": {
            "schema": {"type": "object", "properties": {"values": {"type": "array", "items": False}}}}}}}}
        endpoints = {e["path"]: e for e in apispec.extract(Files({"api.json": json.dumps(spec)}))}
        self.assertEqual(set(endpoints), {"/health", "/arrays", "/properties"})
        rows = {p["name"]: p for p in endpoints["/arrays"]["request"]}
        self.assertIn("items: JSON Schema true", rows["values"]["type"])
        self.assertIn("items: JSON Schema false", rows["$"]["type"])
        self.assertNotIn("empty array", rows["$"]["type"])
        self.assertEqual(rows["recursive"]["type"], "array")
        self.assertIn("items: JSON Schema false", endpoints["/properties"]["request"][0]["type"])

    def test_boolean_support_is_limited_to_schema_objects(self):
        ref = {"$ref": "#/components/schemas/False"}
        cases = [{"parameters": [False]}, {"parameters": [ref]}, {"requestBody": False},
                 {"requestBody": ref}, {"responses": {"200": False}}, {"responses": {"200": ref}},
                 {"parameters": [{"name": "q", "in": "query", "schema": 1}]},
                 {"parameters": [{"name": "q", "in": "query", "schema": "false"}]}]
        for operation in cases:
            with self.subTest(operation=operation):
                spec = api_spec(operation)
                spec["openapi"] = "3.1.0"
                spec["components"] = {"schemas": {"False": False}}
                errors = io.StringIO()
                with contextlib.redirect_stderr(errors):
                    self.assertEqual(apispec.extract(Files({"api.json": json.dumps(spec)})), [])
                self.assertIn("could not extract", errors.getvalue())

    def test_boolean_body_root_renders_and_passes_the_gate(self):
        spec = api_spec({"requestBody": {"required": True, "content": {"application/json": {"schema": False}}}})
        spec["openapi"] = "3.1.0"
        endpoint = apispec.extract(Files({"api.json": json.dumps(spec)}))[0]
        with fixture.tmpdir() as tmp:
            root, sha = fixture.make_repo(tmp)
            out = fixture.make_out(tmp, root, sha)
            data = fixture.with_more(json.loads((out / "ledger.json").read_text(encoding="utf-8")))
            data["endpoints"][0]["request"] = endpoint["request"]
            fixture.write(out / "ledger.json", data)
            with contextlib.redirect_stdout(io.StringIO()):
                ledger.render(out)
            self.assertEqual(ledger.check(out)[0], [])
            rendered = (out / "spec" / "api.md").read_text(encoding="utf-8")
            self.assertIn("| `$` | body | `JSON Schema false (no valid value)` | required | Entire request body |", rendered)


class SchemaExtraction(unittest.TestCase):
    def extract(self, files):
        entities, relations = schema.extract(Files(files))
        by_name = {e["name"]: {c["name"]: c for c in e["columns"]} for e in entities}
        names = {e["id"]: e["name"] for e in entities}
        links = {(names[r["from"]], r["via"], names[r["to"]]): r for r in relations}
        return by_name, links

    def test_alter_constraints_are_not_columns_and_unique_fk_is_one_to_one(self):
        columns, links = self.extract({"schema.sql": (
            "CREATE TABLE users (id INT PRIMARY KEY);\n"
            "CREATE TABLE profiles (id INT PRIMARY KEY, user_id INT);\n"
            "ALTER TABLE profiles ADD CONSTRAINT fk_user FOREIGN KEY (user_id) REFERENCES users(id);\n"
            "ALTER TABLE profiles ADD CONSTRAINT uq_user UNIQUE (user_id),\n"
            "  ADD COLUMN memo TEXT DEFAULT 'a,b)', ADD COLUMN active BOOLEAN;\n")})
        self.assertEqual(set(columns["profiles"]), {"id", "user_id", "memo", "active"})
        self.assertEqual(columns["profiles"]["user_id"]["key"], "FK,UK")
        self.assertEqual(links[("profiles", "user_id", "users")]["kind"], "one-to-one")
        self.assertEqual(columns["profiles"]["memo"]["default"], "'a,b)'")
        self.assertEqual(columns["profiles"]["memo"]["ref"], "schema.sql:5")

    def test_final_drop_column_can_end_at_eof(self):
        for ending in ("", "\n", ";", " -- final comment", " /* trailing ; comment */\n"):
            with self.subTest(ending=ending):
                ddl = ("CREATE TABLE users (id INT, obsolete TEXT);\n"
                       "ALTER TABLE users DROP COLUMN obsolete" + ending)
                with sqlite3.connect(":memory:") as database:
                    database.executescript(ddl)
                    expected = {row[1] for row in database.execute("PRAGMA table_info(users)")}
                columns, _ = self.extract({"schema.sql": ddl})
                self.assertEqual(expected, {"id"})
                self.assertEqual(set(columns["users"]), expected)

    def test_final_add_column_preserves_a_semicolon_in_its_literal(self):
        for ending in ("", "\n", ";", " /* final ; comment */\n"):
            with self.subTest(ending=ending):
                ddl = ("CREATE TABLE users (id INT);\n"
                       "ALTER TABLE users ADD COLUMN note TEXT DEFAULT 'a;b'" + ending)
                with sqlite3.connect(":memory:") as database:
                    database.executescript(ddl)
                    expected = {row[1]: row[4] for row in database.execute("PRAGMA table_info(users)")}
                columns, _ = self.extract({"schema.sql": ddl})
                self.assertEqual(set(columns["users"]), set(expected))
                self.assertEqual(columns["users"]["note"]["default"], expected["note"])
                self.assertEqual(columns["users"]["note"]["ref"], "schema.sql:2")

    def test_composite_constraints_do_not_make_each_column_unique(self):
        columns, links = self.extract({"schema.sql": (
            "CREATE TABLE users (id INT PRIMARY KEY);\n"
            "CREATE TABLE memberships (PRIMARY KEY (user_id, org_id),\n"
            "  user_id INT REFERENCES users(id), org_id INT,\n"
            "  CONSTRAINT membership_unique UNIQUE (user_id, org_id));\n")})
        self.assertEqual(columns["memberships"]["user_id"]["key"], "FK,PK")
        self.assertNotIn("UK", columns["memberships"]["org_id"]["key"])
        self.assertIn("UNIQUE (user_id, org_id)", columns["memberships"]["user_id"]["constraint"])
        self.assertFalse(columns["memberships"]["org_id"]["nullable"])
        self.assertEqual(links[("memberships", "user_id", "users")]["kind"], "many-to-one")

    def test_composite_foreign_key_is_not_reduced_to_its_first_column(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            columns, links = self.extract({"schema.sql": (
                "CREATE TABLE parent (a INT, b INT, PRIMARY KEY (a, b));\n"
                "CREATE TABLE child (a INT, b INT, FOREIGN KEY (a, b) REFERENCES parent(a, b));\n")})
        self.assertEqual(links, {})
        self.assertEqual(columns["child"]["a"]["key"], "FK")
        self.assertEqual(columns["child"]["b"]["key"], "FK")
        self.assertIn("composite foreign key", stderr.getvalue())

    def test_comments_literals_and_parentheses_do_not_create_schema(self):
        columns, _ = self.extract({"schema.sql": (
            "-- CREATE TABLE line_comment (id INT);\n"
            "/* CREATE TABLE block_comment (id INT); */\n"
            "SELECT 'CREATE TABLE literal (id INT);';\n"
            "SELECT $$CREATE TABLE dollar_literal (id INT);$$;\n"
            "CREATE TABLE notes (\n"
            "  body TEXT DEFAULT 'PRIMARY KEY -- )',\n"
            "  title TEXT DEFAULT 'it''s, okay)',\n"
            "  id INT PRIMARY KEY /* trailing ) comment */\n"
            ");\n")})
        self.assertEqual(set(columns), {"notes"})
        self.assertEqual(set(columns["notes"]), {"body", "title", "id"})
        self.assertEqual(columns["notes"]["body"]["key"], "")
        self.assertTrue(columns["notes"]["body"]["nullable"])
        self.assertEqual(columns["notes"]["title"]["ref"], "schema.sql:7")

    def test_unsupported_alter_warns_without_fabricating_a_column(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            columns, _ = self.extract({"schema.sql": (
                "CREATE TABLE a (id INT);\n"
                "ALTER TABLE a ADD PARTITION p1;\n"
                "ALTER TABLE a DROP CONSTRAINT unknown_constraint;\n")})
        self.assertEqual(set(columns["a"]), {"id"})
        self.assertIn("unsupported ADD", stderr.getvalue())
        self.assertIn("unsupported ALTER", stderr.getvalue())

    def test_multiline_add_preserves_location_and_default_whitespace(self):
        columns, links = self.extract({"schema.sql": (
            "CREATE TABLE users (id INT PRIMARY KEY);\n"
            "CREATE TABLE profiles (id INT PRIMARY KEY);\n"
            "ALTER TABLE profiles ADD COLUMN\n  user_id INT DEFAULT 0;\n"
            "ALTER TABLE profiles ADD COLUMN\n  memo TEXT DEFAULT 'two  spaces';\n"
            "ALTER TABLE profiles ADD CONSTRAINT \"fk-user\" FOREIGN KEY (\n"
            "  user_id) REFERENCES users(id);\n")})
        self.assertEqual(columns["profiles"]["user_id"]["ref"], "schema.sql:4")
        self.assertEqual(columns["profiles"]["memo"]["ref"], "schema.sql:6")
        self.assertEqual(columns["profiles"]["memo"]["default"], "'two  spaces'")
        self.assertEqual(links[("profiles", "user_id", "users")]["ref"], "schema.sql:8")

    def test_constraint_keywords_allow_sql_whitespace(self):
        for whitespace in ("  ", "\t", "\n", " /* comment */ "):
            with self.subTest(whitespace=whitespace):
                columns, _ = self.extract({"schema.sql": (
                    f"CREATE TABLE t (id INT PRIMARY{whitespace}KEY, name TEXT NOT{whitespace}NULL, "
                    "description TEXT DEFAULT 'PRIMARY  KEY NOT NULL');")})
                self.assertEqual(columns["t"]["id"]["key"], "PK")
                self.assertFalse(columns["t"]["id"]["nullable"])
                self.assertFalse(columns["t"]["name"]["nullable"])
                self.assertEqual(columns["t"]["description"]["key"], "")
                self.assertTrue(columns["t"]["description"]["nullable"])

    def test_standard_sql_backslashes_are_literal(self):
        ddl = r"CREATE TABLE t (path TEXT DEFAULT 'C:\', id INT PRIMARY KEY);"
        with sqlite3.connect(":memory:") as connection:
            connection.execute(ddl)
            expected = [row[1] for row in connection.execute("PRAGMA table_info(t)")]
        columns, _ = self.extract({"schema.sql": ddl})
        self.assertEqual(list(columns["t"]), expected)
        self.assertEqual(columns["t"]["path"]["default"], "'C:\\'")
        self.assertEqual(columns["t"]["id"]["key"], "PK")

    def test_explicit_sql_escape_strings_keep_escaped_quotes_and_backslashes(self):
        ddl = (r"CREATE TABLE t (path TEXT DEFAULT E'C:\\', "
               r"title TEXT DEFAULT E'it\'s okay, (yes)', id INT PRIMARY KEY);")
        columns, _ = self.extract({"schema.sql": ddl})
        self.assertEqual(set(columns["t"]), {"path", "title", "id"})
        self.assertEqual(columns["t"]["path"]["default"], r"E'C:\\'")
        self.assertEqual(columns["t"]["title"]["default"], r"E'it\'s okay, (yes)'")

    def test_django_one_to_one_primary_key_does_not_get_an_extra_id(self):
        columns, links = self.extract({"models.py": (
            "from django.db import models\n"
            "class User(models.Model):\n    name = models.CharField(max_length=80)\n"
            "class Profile(models.Model):\n"
            "    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key = True)\n"
            "class Note(models.Model):\n"
            "    user = models.ForeignKey(User, on_delete=models.CASCADE, null = True)\n")})
        self.assertEqual(set(columns["Profile"]), {"user_id"})
        self.assertEqual(set(columns["Profile"]["user_id"]["key"].split(",")), {"FK", "UK", "PK"})
        self.assertEqual(links[("Profile", "user_id", "User")]["kind"], "one-to-one")
        self.assertEqual(links[("Note", "user_id", "User")]["kind"], "many-to-one")
        self.assertTrue(columns["Note"]["user_id"]["nullable"])

    def test_typeorm_one_to_one_only_has_a_column_on_the_owning_side(self):
        columns, links = self.extract({"entities.ts": (
            "@Entity()\nexport class User {\n"
            "  @PrimaryGeneratedColumn()\n  id: number;\n"
            "  @OneToOne(() => Profile)\n  profile: Profile;\n}\n"
            "@Entity()\nexport class Profile {\n"
            "  @PrimaryGeneratedColumn()\n  id: number;\n"
            "  @OneToOne(() => User)\n  @JoinColumn()\n  user: User;\n}\n")})
        self.assertNotIn("profileId", columns["User"])
        self.assertIn("userId", columns["Profile"])
        self.assertEqual(links[("Profile", "userId", "User")]["kind"], "one-to-one")
        self.assertEqual(len(links), 1)

    def test_typeorm_join_column_order_does_not_change_ownership(self):
        for decorators in (("@JoinColumn({ name: 'owner_id' })", "@OneToOne(() => User)"),
                           ("@OneToOne(() => User)", "@JoinColumn({ name: 'owner_id' })")):
            for separator in ("\n", " // comment\n", " /* comment */\n",
                              " /* multiline\n  @OneToOne(() => Wrong) */\n"):
                with self.subTest(decorators=decorators, separator=separator):
                    columns, links = self.extract({"entities.ts": (
                        "@Entity()\nexport class User {\n  @PrimaryGeneratedColumn()\n  id: number;\n}\n"
                        "@Entity()\nexport class Profile {\n  @PrimaryGeneratedColumn()\n  id: number;\n"
                        + separator.join("  " + d for d in decorators) + separator + "  user: User;\n"
                        "  @OneToOne(() => User)\n  inverse: User;\n}\n")})
                    self.assertEqual(set(columns["Profile"]), {"id", "owner_id"})
                    self.assertEqual(columns["Profile"]["owner_id"]["field"], "user")
                    self.assertEqual(links[("Profile", "owner_id", "User")]["kind"], "one-to-one")
                    self.assertEqual(len(links), 1)

    def test_sqlalchemy_explicit_nullable_overrides_annotation(self):
        columns, links = self.extract({"models.py": (
            "class User(Base):\n    __tablename__ = 'users'\n"
            "    id = Column(Integer, primary_key = True)\n"
            "class Profile(Base):\n    __tablename__ = 'profiles'\n"
            "    id = Column(Integer, primary_key=True)\n"
            "    user_id = Column(ForeignKey('users.id'), unique = True, nullable = False)\n"
            "    note: Mapped[str] = mapped_column(String(50), nullable = True)\n"
            "    required: Mapped[Optional[str]] = mapped_column(String(50), nullable = False)\n")})
        self.assertTrue(columns["profiles"]["note"]["nullable"])
        self.assertFalse(columns["profiles"]["required"]["nullable"])
        self.assertFalse(columns["users"]["id"]["nullable"])
        self.assertEqual(links[("profiles", "user_id", "users")]["kind"], "one-to-one")

    def test_prisma_single_and_compound_unique_keep_different_cardinalities(self):
        columns, links = self.extract({"schema.prisma": (
            "model User {\n  id Int @id\n}\n"
            "model Profile {\n  id Int @id\n  userId Int @unique\n"
            "  user User @relation(fields: [userId], references: [id])\n}\n"
            "model Membership {\n  userId Int\n  orgId Int\n"
            "  user User @relation(fields: [userId], references: [id])\n"
            "  @@id([userId, orgId])\n  @@unique([userId, orgId])\n}\n")})
        self.assertEqual(links[("Profile", "userId", "User")]["kind"], "one-to-one")
        self.assertEqual(links[("Membership", "userId", "User")]["kind"], "many-to-one")
        self.assertNotIn("UK", columns["Membership"]["userId"]["key"])

    def test_prisma_compound_foreign_key_requires_manual_relation(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            columns, links = self.extract({"schema.prisma": (
                "model Parent {\n  a Int\n  b Int\n  @@id([a, b])\n}\n"
                "model Child {\n  id Int @id\n  a Int\n  b Int\n"
                "  parent Parent @relation(fields: [a, b], references: [a, b])\n}\n")})
        self.assertEqual(links, {})
        self.assertEqual(columns["Child"]["a"]["key"], "FK")
        self.assertEqual(columns["Child"]["b"]["key"], "FK")
        self.assertIn("composite foreign key", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
