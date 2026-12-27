import contextlib
import io
import json
import unittest
from pathlib import Path

import fixture
import ledger


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


class Ledger(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.root, self.sha = fixture.make_repo(self.tmp.name)
        self.out = fixture.make_out(self.tmp.name, self.root, self.sha)

    def tearDown(self):
        self.tmp.cleanup()

    def data(self):
        return json.loads((self.out / "ledger.json").read_text(encoding="utf-8"))

    def save(self, data):
        fixture.write(self.out / "ledger.json", data)

    def problems(self, render=True):
        if render:
            quiet(ledger.render, self.out)
        return ledger.check(self.out)[0]

    def assertMiss(self, fragment, render=True):
        found = self.problems(render)
        self.assertTrue(any(fragment in p for p in found), f"{fragment!r} not in {found}")

    def test_valid_restoration_passes(self):
        problems, counts = (quiet(ledger.render, self.out), ledger.check(self.out))[1]
        self.assertEqual(problems, [])
        self.assertEqual(counts["stated"], 1)
        self.assertEqual(counts["implemented"], 2)
        self.assertIn("[G-001]", (self.out / "spec" / "open-questions.md").read_text(encoding="utf-8"))
        self.assertIn("rejects orders over the credit limit", (self.out / "evidence.md").read_text(encoding="utf-8"))

    def test_japanese_render(self):
        data = self.data()
        data["meta"]["lang"] = "ja"
        self.save(data)
        self.assertEqual(self.problems(), [])
        self.assertIn("# 仕様書", (self.out / "index.md").read_text(encoding="utf-8"))

    def test_quote_must_be_in_the_lines(self):
        data = self.data()
        data["sources"][2]["ref"] = "src/app.js:6"
        self.save(data)
        self.assertMiss("S-003 (code src/app.js:6): quote not found")

    def test_invented_pr_quote_fails(self):
        data = self.data()
        data["sources"][0]["quote"] = "Orders over the limit go to manual review"
        self.save(data)
        self.assertMiss("quote not found in pr #12")

    def test_unharvested_pr_fails(self):
        (self.out / "evidence" / "prs" / "12.json").unlink()
        self.assertMiss("was not harvested")

    def test_missing_file_and_bad_range(self):
        data = self.data()
        data["sources"][2]["ref"] = "src/gone.js:1"
        data["sources"][3]["ref"] = "src/app.js:90"
        self.save(data)
        found = self.problems()
        self.assertTrue(any("does not exist at" in p for p in found))
        self.assertTrue(any("outside src/app.js" in p for p in found))

    def test_unreachable_commit_fails(self):
        data = self.data()
        data["sources"][4]["ref"] = "0123456789abcdef"
        self.save(data)
        self.assertMiss("is not reachable")

    def test_grade_needs_matching_source(self):
        data = self.data()
        data["claims"][1]["grade"] = "stated"
        self.save(data)
        found = self.problems()
        self.assertTrue(any("stated needs a source" in p for p in found))
        self.assertTrue(any("C-002 is stated; tag it [C-002]" in p for p in found))

    def test_pinned_needs_a_test(self):
        data = self.data()
        data["claims"][2]["grade"] = "pinned"
        self.save(data)
        self.assertMiss("pinned needs a test source")

    def test_inferred_needs_reasoning(self):
        data = self.data()
        data["claims"][2]["grade"] = "inferred"
        self.save(data)
        self.assertMiss("inferred needs at least two sources")

    def test_unrecorded_claim_needs_question_tag(self):
        fixture.write(self.out / "spec" / "rules.md",
                      fixture.SPEC["rules"].replace("[C-003?]", "[C-003]"))
        self.assertMiss("C-003 is implemented; tag it [C-003?]")

    def test_untraced_paragraph_fails(self):
        fixture.write(self.out / "spec" / "rules.md",
                      fixture.SPEC["rules"] + "\nOrders are usually shipped within two days.\n")
        self.assertMiss("spec/rules.md:11: no tag")

    def test_untraced_list_item_and_table_row_fail(self):
        fixture.write(self.out / "spec" / "interfaces.md",
                      fixture.SPEC["interfaces"] + "| `GET /orders` | none |\n\n- traced [C-002?]\n- not traced\n")
        found = self.problems()
        self.assertTrue(any("interfaces.md:6: no tag" in p for p in found), found)
        self.assertTrue(any("interfaces.md:9: no tag" in p for p in found), found)

    def test_unknown_tag_fails(self):
        fixture.write(self.out / "spec" / "rules.md", fixture.SPEC["rules"] + "\nMore [C-099].\n")
        self.assertMiss("[C-099] is not in the ledger")

    def test_claim_must_be_tagged_in_its_document(self):
        fixture.write(self.out / "spec" / "interfaces.md", fixture.SPEC["interfaces"].replace("[C-002?]", "[G-001]"))
        self.assertMiss("C-002: not tagged in spec/interfaces.md")

    def test_inventory_must_be_covered(self):
        data = self.data()
        data["claims"][2]["covers"] = []
        self.save(data)
        self.assertMiss("I-002 (config CREDIT_LIMIT")

    def without_inventory(self, **meta):
        data = self.data()
        data["inventory"] = []
        for claim in data["claims"]:
            claim["covers"] = []
        data["meta"].update(meta)
        self.save(data)

    def test_an_empty_inventory_fails_in_every_mode_while_the_scan_finds_surface(self):
        for mode in ledger.MODES:
            with self.subTest(mode=mode):
                self.without_inventory(mode=mode)
                self.assertEqual(self.problems(), [
                    "the inventory is empty, but inventory.py finds 5 item(s) "
                    f"(1 config, 1 entity, 1 event, 1 job, 1 route) at {self.sha[:12]}; "
                    "merge its fragment (reference/evidence.md)"])

    def test_an_empty_inventory_passes_where_the_scan_finds_nothing(self):
        for mode in ledger.MODES:
            with self.subTest(mode=mode):
                self.without_inventory(mode=mode, inventory_paths=["README.md", "web/"])
                self.assertEqual(self.problems(), [])

    def test_an_empty_inventory_passes_for_a_repository_without_surface(self):
        fixture.git(self.root, "rm", "-q", "-r", "src", "db")
        fixture.git(self.root, "commit", "-q", "-m", "Keep the documents")
        sha = fixture.git(self.root, "rev-parse", "HEAD")
        self.without_inventory(revision=sha, documents=["rules"])
        data = self.data()
        data["meta"]["not_applicable"]["interfaces"] = "no interface"
        data["claims"] = data["claims"][:1]
        data["sources"] = [s for s in data["sources"] if s["id"] in data["claims"][0]["sources"]]
        self.save(data)
        (self.out / "spec" / "interfaces.md").unlink()
        rules = fixture.SPEC["rules"].replace("The limit is 500 unless the operator sets another [C-003?]; its", "Its")
        fixture.write(self.out / "spec" / "rules.md", rules)
        self.assertEqual(self.problems(), [])

    def test_recorded_scan_paths_must_name_tracked_files(self):
        self.without_inventory(inventory_paths=["README.md", "./src"])
        self.assertEqual(self.problems(), [f"meta.inventory_paths: './src' matches no file at {self.sha[:12]}"])
        data = self.data()
        data["meta"]["inventory_paths"] = "README.md"
        self.save(data)
        self.assertEqual(ledger.check(self.out)[0], ["meta.inventory_paths must be an array of strings"])

    def test_a_change_may_record_the_path_it_deleted(self):
        fixture.git(self.root, "rm", "-q", "web/orders.html")
        fixture.git(self.root, "commit", "-q", "-m", "Remove the order form")
        self.without_inventory(mode="change", base_revision=self.sha, inventory_paths=["web/orders.html"],
                               revision=fixture.git(self.root, "rev-parse", "HEAD"))
        self.assertEqual(self.problems(), [])

    def test_a_system_inventory_accounts_for_every_scanned_item(self):
        data = self.data()
        data["inventory"] = [i for i in data["inventory"] if i["id"] not in ("I-003", "I-004")]
        self.save(data)
        self.assertEqual(self.problems(), [
            f"the inventory lacks {name} at {where}, which inventory.py finds; "
            "add it, then cover it or mark it out_of_scope"
            for name, where in (("entity table orders", "db/schema.sql:1"), ("job cron 0 3 * * *", "src/jobs.js:1"))])
        data["meta"]["inventory_paths"] = ["src/app.js"]
        self.save(data)
        self.assertEqual(self.problems(), [])

    def test_a_feature_or_change_inventory_may_be_partial(self):
        data = self.data()
        data["inventory"] = data["inventory"][:2]
        for mode in ("feature", "change"):
            with self.subTest(mode=mode):
                data["meta"]["mode"] = mode
                self.save(data)
                self.assertEqual(self.problems(), [])

    def test_a_reworded_or_relocated_item_still_accounts_for_the_scanned_one(self):
        data = self.data()
        route, limit, table, job, _ = data["inventory"]
        route["where"] = "src/app.js:4-7"
        limit["where"] = "deploy/limits.md:3"
        job["name"] = "nightly purge"
        table["where"] = "db/schema.sql"
        self.save(data)
        self.assertEqual(self.problems(), [])
        route["where"] = "src/orders.js:1"
        self.save(data)
        self.assertEqual(self.problems(), [])

    def test_a_neighbour_on_the_same_line_does_not_stand_for_a_removed_item(self):
        fixture.write(self.root / "src" / "keys.js", "f(process.env.KEY_A, process.env.KEY_B)\n")
        fixture.write(self.root / "src" / "admin.js", "app.post('/orders', f)\n")
        fixture.git(self.root, "add", ".")
        fixture.git(self.root, "commit", "-q", "-m", "Read two keys")
        data = self.data()
        data["meta"]["revision"] = fixture.git(self.root, "rev-parse", "HEAD")
        data["inventory"].append({"id": "I-006", "kind": "config", "name": "KEY_A", "where": "src/keys.js:1",
                                  "out_of_scope": "not requested"})
        self.save(data)
        found = self.problems()
        self.assertEqual(len(found), 2, found)
        self.assertIn("route POST /orders at src/admin.js:1", found[0])
        self.assertIn("config KEY_B at src/keys.js:1", found[1])

    def test_every_document_declared(self):
        data = self.data()
        del data["meta"]["not_applicable"]["history"]
        self.save(data)
        self.assertMiss("document 'history' must be in exactly one")

    def test_undeclared_document_fails(self):
        fixture.write(self.out / "spec" / "notes.md", "# Notes\n")
        self.assertMiss("spec/notes.md is not declared")

    def test_uncited_source_fails(self):
        data = self.data()
        data["sources"].append({"id": "S-006", "kind": "code", "ref": "src/app.js:1",
                                "quote": "require('express')"})
        self.save(data)
        self.assertMiss("S-006: no claim, conflict, screen or finding cites it")

    def test_conflict_sides_and_tag(self):
        data = self.data()
        data["conflicts"].append({"id": "D-001", "summary": "s", "intent": ["S-003"],
                                  "actual": ["S-001"], "reading": "maybe"})
        self.save(data)
        found = self.problems()
        self.assertTrue(any("intent source S-003 is a code" in p for p in found))
        self.assertTrue(any("actual source S-001 is a pr" in p for p in found))
        self.assertTrue(any("reading must be one of" in p for p in found))
        self.assertTrue(any("D-001: not tagged" in p for p in found))

    def test_a_point_is_for_the_client_or_the_team(self):
        data = self.data()
        data["gaps"][0]["audience"] = "engineers"
        self.save(data)
        self.assertMiss("G-001: audience must be one of ('client', 'team')")
        data["gaps"][0]["audience"] = "team"
        self.save(data)
        self.assertEqual(self.problems(), [])

    def test_stale_render_fails(self):
        quiet(ledger.render, self.out)
        data = self.data()
        data["claims"][0]["statement"] = "changed"
        self.save(data)
        self.assertMiss("evidence.md is stale", render=False)

    def test_merge_replaces_adds_and_removes(self):
        frag = Path(self.tmp.name) / "frag.json"
        fixture.write(frag, {"meta": {"scope": "orders"},
                             "claims": [{"id": "C-010", "doc": "rules"}, {"id": "C-001", "doc": "x"}],
                             "remove": ["C-003"]})
        quiet(ledger.merge, self.out / "ledger.json", [frag])
        data = self.data()
        self.assertEqual(data["meta"]["scope"], "orders")
        self.assertEqual([c["id"] for c in data["claims"]], ["C-001", "C-002", "C-010"])
        self.assertEqual(data["claims"][0], {"id": "C-001", "doc": "x"})

    def test_merge_rejects_unknown_keys(self):
        frag = Path(self.tmp.name) / "frag.json"
        fixture.write(frag, {"claim": []})
        with self.assertRaises(SystemExit):
            quiet(ledger.merge, self.out / "ledger.json", [frag])

    def test_blocks_skip_fences_headings_and_headers(self):
        text = "# H\n\n```mermaid\nstateDiagram\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n"
        self.assertEqual(list(ledger.blocks(text)), [(9, "| 1 | 2 |")])


if __name__ == "__main__":
    unittest.main()
