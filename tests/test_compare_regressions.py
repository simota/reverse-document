"""Specification changes must survive stable names and renumbered ledger ids."""
import contextlib
import copy
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import fixture
import compare
import ledger


def example():
    return fixture.with_more(fixture.ledger(Path("/unused"), "a" * 40))


def renumber(value, identifiers):
    if isinstance(value, dict):
        return {identifiers.get(k, k): renumber(v, identifiers) for k, v in value.items()}
    if isinstance(value, list):
        return [renumber(v, identifiers) for v in value]
    return identifiers.get(value, value) if isinstance(value, str) else value


class ModelChanges(unittest.TestCase):
    def setUp(self):
        self.old = example()
        self.new = copy.deepcopy(self.old)

    def changes(self, array):
        changes = [entry for entry in compare.diff(self.old, self.new)["elements"] if entry[1] == array]
        self.assertTrue(changes, f"{array} change was omitted")
        return {path: (before, after) for sign, _, _, detail in changes if sign == "~"
                for path, before, after in detail}

    def test_existing_column_type_nullability_default_and_constraint(self):
        before = self.old["entities"][0]["columns"][1]
        after = self.new["entities"][0]["columns"][1]
        before.update(default="0", constraint="total >= 0")
        after.update(type="TEXT", nullable=True, default="unknown", constraint="length(total) > 0")
        changed = self.changes("entities")
        self.assertEqual(changed["columns.total.type"], ("INTEGER", "TEXT"))
        self.assertEqual(changed["columns.total.nullable"], (False, True))
        self.assertEqual(changed["columns.total.default"], ("0", "unknown"))
        self.assertIn("columns.total.constraint", changed)

    def test_api_auth_request_and_response_meaning(self):
        self.old["endpoints"][0]["auth"] = "bearer"
        operation = self.new["endpoints"][0]
        operation["auth"] = None
        operation["request"][0]["required"] = False
        operation["responses"][0]["meaning"] = "review_needed"
        changed = self.changes("endpoints")
        self.assertEqual(changed["auth"], ("bearer", None))
        self.assertIn('request.["body", "total"].required', changed)
        self.assertEqual(changed["responses.422.meaning"], ("over_limit", "review_needed"))

    def test_numeric_response_statuses_can_be_compared(self):
        self.old["endpoints"][0]["responses"][0]["status"] = 422
        self.new = copy.deepcopy(self.old)
        self.new["endpoints"][0]["responses"][0]["meaning"] = "review_needed"
        self.assertIn("responses.422.meaning", self.changes("endpoints"))

    def test_column_addition_and_removal_are_visible(self):
        self.new["entities"][0]["columns"].pop(0)
        self.new["entities"][0]["columns"].append({"name": "note", "type": "TEXT"})
        changed = self.changes("entities")
        self.assertIs(changed["columns.id"][1], compare.MISSING)
        self.assertIs(changed["columns.note"][0], compare.MISSING)

    def test_attributes_across_all_model_collections(self):
        edits = {
            "actors": ("interaction", "cancels orders"),
            "screens": ("purpose", "Review an order"),
            "features": ("description", "Send orders for review"),
            "jobs": ("schedule", "0 4 * * *"),
            "events": ("description", "An order passed review"),
            "machines": ("entity", None),
            "permissions": ("access", "deny"),
            "transitions": ("condition", "authenticated"),
        }
        for array, (field, value) in edits.items():
            with self.subTest(array=array):
                self.new = copy.deepcopy(self.old)
                self.new[array][0][field] = value
                self.assertIn(field, self.changes(array))

    def test_relations_cardinality_and_endpoint(self):
        self.old["entities"].append({"id": "E-002", "name": "customers", "columns": []})
        self.old["relations"] = [{"id": "K-001", "from": "E-001", "to": "E-002",
                                  "via": "customer_id", "kind": "many-to-one"}]
        self.new = copy.deepcopy(self.old)
        self.new["relations"][0]["kind"] = "one-to-one"
        self.assertEqual(self.changes("relations")["kind"], ("many-to-one", "one-to-one"))
        self.new["relations"][0]["to"] = "E-001"
        signs = [sign for sign, array, _, _ in compare.diff(self.old, self.new)["elements"] if array == "relations"]
        self.assertEqual(signs, ["+", "-"])

    def test_relation_without_a_via_column_is_supported(self):
        self.old["relations"] = [{"id": "K-001", "from": "E-001", "to": "E-001", "kind": "one-to-many"}]
        self.new = copy.deepcopy(self.old)
        self.new["relations"][0]["label"] = "contains"
        self.assertIn("label", self.changes("relations"))

    def test_sequence_step_order_is_significant(self):
        self.new["sequences"][0]["steps"].reverse()
        self.assertIn("steps[1].message", self.changes("sequences"))

    def test_screen_items_state_transitions_and_event_payload(self):
        self.new["screens"][0]["items"][0]["spec"] = "Requests approval"
        self.new["machines"][0]["transitions"][1]["tags"] = ["C-001"]
        self.old["events"][0]["payload"] = [{"name": "total", "type": "integer"}]
        self.new["events"][0]["payload"] = [{"name": "total", "type": "string"}]
        self.assertIn("items.Place order.spec", self.changes("screens"))
        self.assertTrue(any("tags" in field for field in self.changes("machines")))
        self.assertIn("payload.total.type", self.changes("events"))

    def test_state_names_are_not_mistaken_for_model_references(self):
        machine = {"name": "Named states", "transitions": [{"from": "A-001", "to": "ready", "event": "start"}]}
        value = compare.semantic(machine, "machines", {"A-001": 'actors["Customer"]'})
        self.assertEqual(next(iter(value["transitions"].values()))["from"], "A-001")

    def test_new_and_removed_permission_and_transition_are_not_omitted(self):
        self.new["permissions"] = []
        self.new["transitions"].append({"id": "T-002", "from": "V-001", "to": "V-001", "trigger": "reload"})
        elements = compare.diff(self.old, self.new)["elements"]
        self.assertTrue(any(sign == "-" and array == "permissions" for sign, array, _, _ in elements))
        self.assertTrue(any(sign == "+" and array == "transitions" for sign, array, _, _ in elements))

    def test_ids_source_locations_and_unordered_collections_do_not_create_changes(self):
        identifiers = {entry["id"]: entry["id"].split("-")[0] + "-" + str(700 + i)
                       for array in ("claims", "conflicts", "gaps", *compare.MODEL)
                       for i, entry in enumerate(self.old.get(array, []))}
        self.new = renumber(self.old, identifiers)
        for array in compare.MODEL:
            self.new.get(array, []).reverse()
        self.new["entities"][0]["ref"] = "db/new.sql:100"
        self.new["entities"][0]["columns"].reverse()
        self.new["screens"][0]["image"] = "screens/new-capture.png"
        self.new["sequences"][0]["steps"][0]["kind"] = "call"
        self.new["actors"][0]["direction"] = "in"
        self.new["features"][0]["crud"] = {identifiers["E-001"]: "RC"}
        self.assertEqual(compare.diff(self.old, self.new)["elements"], [])

    def test_optional_null_collections_match_omitted_and_empty_values(self):
        cases = (
            (("entities", 0, "columns", 0), "tags", []),
            (("features", 0), "crud", {}),
            (("features", 0), "screens", []),
            (("features", 0), "endpoints", []),
            (("features", 0), "sequences", []),
            (("endpoints", 0), "request", []),
            (("endpoints", 0), "responses", []),
            (("events", 0), "payload", []),
        )
        for path, field, empty in cases:
            with self.subTest(path=path, field=field):
                before = example()
                entry = before
                for part in path:
                    entry = entry[part]
                entry.pop(field, None)
                for value in (None, empty):
                    after = copy.deepcopy(before)
                    entry = after
                    for part in path:
                        entry = entry[part]
                    entry[field] = value
                    self.assertEqual(compare.diff(before, after)["elements"], [])
                    self.assertEqual(compare.diff(after, after)["elements"], [])

    def test_null_actor_direction_uses_the_kind_default(self):
        for kind, default, different in (("person", "in", "out"), ("external", "out", "in")):
            with self.subTest(kind=kind):
                self.old["actors"][0]["kind"] = kind
                for value in (None, default):
                    self.new = copy.deepcopy(self.old)
                    self.new["actors"][0]["direction"] = value
                    self.assertEqual(compare.diff(self.old, self.new)["elements"], [])
                self.new["actors"][0]["direction"] = different
                self.assertEqual(self.changes("actors")["direction"], (default, different))

    def test_optional_scalar_defaults_match_but_real_changes_remain_visible(self):
        cases = (
            (("entities", 0, "columns", 0), "nullable", (None, False)),
            (("entities", 0, "columns", 0), "implicit", (None, False)),
            (("endpoints", 0, "request", 0), "required", (None, False)),
            (("endpoints", 0), "auth", (None, "")),
            (("machines", 0), "entity", (None,)),
            (("machines", 0, "states", 0), "label", (None, "", "placed")),
            (("transitions", 0), "from", (None,)),
            (("transitions", 0), "condition", (None, "")),
        )
        for path, field, defaults in cases:
            with self.subTest(path=path, field=field):
                before = example()
                entry = before
                for part in path:
                    entry = entry[part]
                entry.pop(field, None)
                for value in defaults:
                    after = copy.deepcopy(before)
                    entry = after
                    for part in path:
                        entry = entry[part]
                    entry[field] = value
                    self.assertEqual(compare.diff(before, after)["elements"], [])

    def test_null_sequence_kind_is_not_reinterpreted_as_the_call_default(self):
        self.new["sequences"][0]["steps"][0]["kind"] = None
        self.assertEqual(self.changes("sequences")["steps[1].kind"], ("call", None))

    def test_same_event_name_for_publish_and_consume_is_distinct(self):
        self.old["events"].append({**self.old["events"][0], "id": "B-002", "direction": "consume"})
        self.new = copy.deepcopy(self.old)
        self.new["events"][1]["description"] = "Updates the projection"
        self.assertIn("description", self.changes("events"))

    def test_ambiguous_natural_keys_fail_instead_of_dropping_entries(self):
        self.new["jobs"].append({**self.new["jobs"][0], "id": "J-002", "schedule": "0 5 * * *"})
        with self.assertRaisesRegex(ValueError, "jobs: ambiguous natural key"):
            compare.diff(self.old, self.new)

    def test_duplicate_columns_are_not_silently_dropped(self):
        self.new["entities"][0]["columns"].append({"name": "total", "type": "TEXT"})
        with self.assertRaisesRegex(ValueError, "entities.columns: ambiguous natural key"):
            compare.diff(self.old, self.new)

    def test_missing_and_null_defaults_are_distinct_and_nested_default_keys_survive(self):
        self.new["entities"][0]["columns"][1]["default"] = None
        self.assertIs(self.changes("entities")["columns.total.default"][0], compare.MISSING)
        self.old["entities"][0]["columns"][1]["default"] = {"id": 1, "ref": "a"}
        self.new["entities"][0]["columns"][1]["default"] = {"id": 2, "ref": "b"}
        changed = self.changes("entities")
        self.assertEqual(changed["columns.total.default.id"], (1, 2))
        self.assertEqual(changed["columns.total.default.ref"], ("a", "b"))

    def test_boolean_and_numeric_values_do_not_compare_equal(self):
        self.old["entities"][0]["columns"][1]["default"] = False
        self.new["entities"][0]["columns"][1]["default"] = 0
        self.assertIn("columns.total.default", self.changes("entities"))

    def test_no_inferred_resolution_in_either_language(self):
        self.old["conflicts"] = [{"id": "D-001", "summary": "Intent differs from implementation"}]
        self.new["gaps"] = []
        for language, heading in (("en", "Open points no longer found"), ("ja", "見つからなくなった未解決点")):
            with self.subTest(language=language):
                self.new["meta"]["lang"] = language
                text = compare.markdown(self.old, self.new, compare.diff(self.old, self.new))
                self.assertIn(heading, text)
                self.assertIn(compare.TEXT[language]["absence_note"], text)
                self.assertNotIn("Open points answered", text)
                self.assertNotIn("答えが出た", text)

    def test_conflict_reading_and_question_owner_changes_are_reported(self):
        self.old["conflicts"] = [{"id": "D-001", "summary": "Intent differs", "reading": "unknown"}]
        self.new = copy.deepcopy(self.old)
        self.new["conflicts"][0]["reading"] = "bug"
        self.new["gaps"][0]["ask"] = "billing owner"
        result = compare.diff(self.old, self.new)
        self.assertEqual({array for array, _, _ in result["details"]}, {"conflicts", "gaps"})
        text = compare.markdown(self.old, self.new, result)
        self.assertIn('`reading`: `"unknown"` → `"bug"`', text)
        self.assertIn('`ask`: `"the product owner"` → `"billing owner"`', text)

    def test_output_preserves_values_and_quotes_source_markdown(self):
        self.old["entities"][0]["columns"][1]["default"] = "two  spaces"
        self.new["entities"][0]["columns"][1]["default"] = "one space"
        self.new["claims"][0]["statement"] = "<script>alert(1)</script>\n# heading [x](https://example.invalid)"
        text = compare.markdown(self.old, self.new, compare.diff(self.old, self.new))
        self.assertIn('"two  spaces"', text)
        self.assertIn("- &lt;script&gt;alert(1)&lt;/script&gt;", text)
        self.assertNotIn("- <script>", text)
        self.assertNotIn("\n# heading", text)
        self.assertIn("\\[x\\]", text)
        self.assertEqual(compare.code("a`b"), "`` a`b ``")


class CompareCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.old = self.root / "old"
        self.new = self.root / "new"
        for folder in (self.old, self.new):
            folder.mkdir()
            (folder / "ledger.json").write_text(json.dumps(example()), encoding="utf-8")

    def run_cli(self, *extra):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = compare.main([str(self.old), str(self.new), *map(str, extra)])
        return result, stdout.getvalue(), stderr.getvalue()

    def test_stdout_and_file_output(self):
        result, stdout, stderr = self.run_cli()
        self.assertEqual((result, stderr), (0, ""))
        self.assertIn("No changes.", stdout)
        target = self.root / "difference.md"
        self.assertEqual(self.run_cli("--out", target), (0, "", ""))
        self.assertEqual(target.read_text(encoding="utf-8"), stdout)

    def test_invalid_inputs_return_a_concise_error(self):
        for content in (b"{", b"\xff", b"[]", b'{"meta":{}}',
                        b'{"meta":{"revision":"abc","lang":[]}}',
                        b'{"meta":{"revision":"abc"},"entities":{}}'):
            with self.subTest(content=content):
                (self.new / "ledger.json").write_bytes(content)
                result, stdout, stderr = self.run_cli()
                self.assertEqual((result, stdout), (2, ""))
                self.assertTrue(stderr.startswith("error: "), stderr)
                self.assertNotIn("Traceback", stderr)

    def test_cannot_overwrite_input_directly_through_symlink_or_hardlink(self):
        source = self.new / "ledger.json"
        original = source.read_bytes()
        symlink, hardlink = self.root / "link.md", self.root / "hardlink.md"
        symlink.symlink_to(source)
        os.link(source, hardlink)
        for target in (source, symlink, hardlink):
            with self.subTest(target=target):
                result, stdout, stderr = self.run_cli("--out", target)
                self.assertEqual((result, stdout), (2, ""))
                self.assertIn("must not overwrite", stderr)
                self.assertEqual(source.read_bytes(), original)

    def test_bad_child_collection_is_checked_even_on_an_added_entity(self):
        data = example()
        data["entities"].append({"id": "E-002", "name": "broken", "columns": "not a list"})
        (self.new / "ledger.json").write_text(json.dumps(data), encoding="utf-8")
        result, stdout, stderr = self.run_cli()
        self.assertEqual((result, stdout), (2, ""))
        self.assertIn("entities.columns must be an array", stderr)

    def test_output_failure_is_reported_without_traceback(self):
        result, stdout, stderr = self.run_cli("--out", self.root / "missing" / "difference.md")
        self.assertEqual((result, stdout), (2, ""))
        self.assertTrue(stderr.startswith("error: "))
        self.assertNotIn("Traceback", stderr)


class ValidNullRestorations(unittest.TestCase):
    def test_gate_valid_null_values_remain_comparable(self):
        with fixture.tmpdir() as base:
            root, sha = fixture.make_repo(base)
            out = fixture.make_out(base, root, sha)
            original = fixture.with_more(fixture.ledger(root, sha))
            cases = (
                (("entities", 0, "columns", 0), "tags"),
                (("features", 0), "crud"),
                (("features", 0), "sequences"),
                (("endpoints", 0), "request"),
                (("endpoints", 0), "responses"),
                (("events", 0), "payload"),
                (("actors", 0), "direction"),
            )
            for path, field in cases:
                with self.subTest(path=path, field=field):
                    data = copy.deepcopy(original)
                    entry = data
                    for part in path:
                        entry = entry[part]
                    entry[field] = None
                    fixture.write(out / "ledger.json", data)
                    with contextlib.redirect_stdout(io.StringIO()):
                        ledger.render(out)
                    self.assertEqual(ledger.check(out)[0], [])
                    self.assertEqual(compare.diff(data, data)["elements"], [])


if __name__ == "__main__":
    unittest.main()
