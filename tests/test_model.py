import contextlib
import io
import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import fixture
import ledger
import report
import schema
from gitio import Repo


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


class Model(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.root, self.sha = fixture.make_repo(self.tmp.name)
        self.out = fixture.make_out(self.tmp.name, self.root, self.sha)
        self.save(fixture.with_model(self.data()))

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

    def test_a_current_screen_cannot_point_to_its_old_ui_as_the_implementation(self):
        data = self.data()
        fixture.git(self.root, "commit", "--allow-empty", "-qm", "Advance the target")
        data["meta"].update(mode="change", base_revision=self.sha,
                            revision=fixture.git(self.root, "rev-parse", "HEAD"))
        old_ui = dict(data["sources"][-1], id="S-008", side="base")
        data["sources"].append(old_ui)
        data["screens"][0]["sources"] = [old_ui["id"]]
        self.save(data)
        self.assertMiss("cite the target UI")
        data["screens"][0]["sources"] = ["S-007"]
        claim = data["claims"][-1]
        claim.update(change="removed", before="The old form submitted orders.", sources=["S-008"])
        self.save(data)
        self.assertMiss("V-001: the tags only cite base files")

    def test_valid_model_renders_everything(self):
        self.assertEqual(self.problems(), [])
        names = sorted(p.name for p in (self.out / "diagrams").glob("*.svg"))
        self.assertEqual(names, ["context.svg", "er.svg", "screens.svg", "state-M-001.svg"])
        for path in (self.out / "diagrams").glob("*.svg"):
            ET.fromstring(path.read_text(encoding="utf-8"))
        er = (self.out / "diagrams" / "er.svg").read_text(encoding="utf-8")
        self.assertIn("Order &lt;draft&gt;", er)
        self.assertNotIn("<draft>", er)
        state = (self.out / "diagrams" / "state-M-001.svg").read_text(encoding="utf-8")
        self.assertIn('class="gap"', state)
        db = (self.out / "spec" / "database.md").read_text(encoding="utf-8")
        self.assertIn("| 2 | `total` | `INTEGER` | no |", db)
        self.assertIn("[C-004?]", db)
        self.assertIn("../diagrams/er.svg", db)
        screens = (self.out / "spec" / "screens.md").read_text(encoding="utf-8")
        self.assertIn("| Place order | action | Submits the order | [C-005?] |", screens)

    def test_report_is_one_page_with_links_and_no_script(self):
        self.assertEqual(self.problems(), [])
        page = (self.out / "report.html").read_text(encoding="utf-8")
        self.assertNotIn("<script", page)
        self.assertNotIn("http://", page.replace('xmlns="http://www.w3.org/2000/svg"', ""))
        for anchor in ('id="doc-rules"', 'id="doc-database"', 'id="doc-screens"', 'id="C-001"', 'id="G-001"'):
            self.assertIn(anchor, page)
        self.assertIn('<a class="tag unrecorded" href="#C-003"', page)
        self.assertIn('<a class="tag gap" href="#G-001"', page)
        self.assertEqual(page.count("<svg"), 4)

    def page(self):
        self.assertEqual(self.problems(), [])
        return (self.out / "report.html").read_text(encoding="utf-8")

    def test_specification_opens_with_the_document_body_and_links_to_evidence(self):
        page = self.page()
        self.assertIn('<a class="skip" href="#doc-rules">', page)
        first_chapter = page.split("<main>", 1)[1].lstrip()
        self.assertTrue(first_chapter.startswith('<section class="doc" id="doc-rules">'))
        summary = page.split('id="summary">', 1)[1].split("</section>", 1)[0]
        self.assertIn('<b>4</b> implemented only', summary)
        self.assertIn('<b>1</b> stated', summary)
        self.assertNotIn('href="print.html#review-sheet"', page)

    def test_legacy_gap_keeps_its_evidence_boundary_without_requesting_a_decision(self):
        page = self.page()
        self.assertNotIn("Which currency is the limit in?", page)
        self.assertNotIn("the product owner", page)
        gap = page.split('id="G-001" tabindex="-1"', 1)[1].split("</ul>", 1)[0]
        self.assertIn("The available sources do not establish this detail.", gap)
        self.assertIn("the rule cannot be applied without it", gap)
        self.assertIn('href="#cite-rules-G-001-1"', gap)

    def test_declarative_gap_statement_reaches_both_the_tag_and_the_entry(self):
        data = self.data()
        data["gaps"][0]["statement"] = "The currency of the limit is unspecified."
        self.save(data)
        page = self.page()
        self.assertIn('title="The currency of the limit is unspecified."', page)
        self.assertIn("The currency of the limit is unspecified.</div>", page)
        self.assertNotIn("Which currency is the limit in?", page)

    def test_report_contents_carry_grade_mix_and_open_count_and_entries_link_back(self):
        page = self.page()
        self.assertIn('<a class="docl" href="#doc-rules"><span>Business rules</span><span class="open g"', page)
        self.assertIn('<li class="cited">Cited in: <ul class="citation-links"><li><a href="#cite-rules-C-001-1">Business rules</a>', page)

    def test_report_goes_stale_when_a_document_changes(self):
        self.assertEqual(self.problems(), [])
        path = self.out / "spec" / "rules.md"
        path.write_text(path.read_text(encoding="utf-8") + "\nAlso this [C-001].\n", encoding="utf-8")
        self.assertMiss("report.html is missing or stale", render=False)

    def test_empty_specification_and_evidence_are_reachable_in_both_languages(self):
        from labels import TEXT, TITLES

        data = self.data()
        data.update(claims=[], gaps=[], conflicts=[])
        for lang in ("ja", "en"):
            data["meta"]["lang"] = lang
            t = TEXT[lang]
            page = report.page(data, [], {}, t, TITLES[lang], "", ledger.GRADES)
            self.assertIn(t["no_claims"], page)
            for target in ("report-index", "summary", "evidence"):
                self.assertIn(f'href="#{target}"', page)
                self.assertIn(f'id="{target}"', page)
            self.assertNotIn("<b>0%</b>", page)

    def test_untagged_element_fails(self):
        data = self.data()
        data["screens"][0]["items"][0]["tags"] = []
        self.save(data)
        self.assertMiss("V-001.Place order: no tags")

    def test_unknown_tag_in_model_fails(self):
        data = self.data()
        data["actors"][0]["tags"] = ["C-099"]
        self.save(data)
        self.assertMiss("A-001: tag C-099 is not in the ledger")

    def test_column_location_must_name_the_column(self):
        data = self.data()
        data["entities"][0]["columns"][1]["name"] = "amount"
        self.save(data)
        self.assertMiss("db/schema.sql:1 does not mention 'amount'")

    def test_transition_and_state_references(self):
        data = self.data()
        data["transitions"][0]["to"] = "V-009"
        data["machines"][0]["transitions"][0]["to"] = "shipped"
        self.save(data)
        found = self.problems()
        self.assertTrue(any("T-001: to 'V-009' is not a screen id" in p for p in found), found)
        self.assertTrue(any("to 'shipped' is not a state" in p for p in found), found)

    def test_declared_database_needs_entities(self):
        data = self.data()
        data["entities"] = []
        data["machines"][0]["entity"] = None
        data["claims"] = [c for c in data["claims"] if c["id"] != "C-004"]
        data["sources"] = [s for s in data["sources"] if s["id"] != "S-006"]
        self.save(data)
        self.assertMiss("document 'database' is declared but the ledger has no entities")

    def test_hand_drawn_diagram_is_refused(self):
        path = self.out / "spec" / "rules.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n```mermaid\ngraph LR\n```\n", encoding="utf-8")
        self.assertMiss("a diagram drawn by hand")

    def test_a_diagram_link_needs_no_tag_of_its_own(self):
        path = self.out / "spec" / "rules.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n![states](../diagrams/state-M-001.svg)\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])

    def test_link_to_an_undrawn_diagram_fails(self):
        path = self.out / "spec" / "rules.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n![x](../diagrams/flow.svg) [C-001]\n", encoding="utf-8")
        self.assertMiss("diagrams/flow.svg is not drawn from the model")

    def test_removed_machine_leaves_no_stale_diagram(self):
        self.assertEqual(self.problems(), [])
        data = self.data()
        data["machines"] = []
        self.save(data)
        self.assertEqual(self.problems(), [])
        self.assertFalse((self.out / "diagrams" / "state-M-001.svg").exists())

    def test_entity_covers_its_inventory_item(self):
        data = self.data()
        data["entities"][0]["name"] = "orderz"
        data["entities"][0]["ref"] = "src/app.js:4"
        self.save(data)
        self.assertMiss("I-003 (entity table orders")


class Markdown(unittest.TestCase):
    def ctx(self):
        claims = {"C-001": {"grade": "stated", "statement": "s <1>"}, "C-002": {"grade": "inferred"}}
        return report.Context(claims, {}, {"G-001": {"statement": "Unspecified."}}, {"er.svg": "<svg>ER</svg>"}, {"rules"}, {})

    def test_blocks(self):
        md = ("## Head\n\nText **bold** [C-001] and `[C-002?]` in code.\n\n- one [C-002?]\n- two\n\n"
              "| a | b |\n|---|---|\n| x \\| y | [G-001] |\n\n```\n<raw>\n```\n\n![ER](../diagrams/er.svg)\n\n"
              "See [rules](rules.md) and [out](https://example.invalid/).\n")
        html = report.to_html(md, self.ctx())
        self.assertIn("<h3>Head</h3>", html)
        self.assertIn('<a class="tag stated" href="#C-001" title="s &lt;1&gt;" aria-label="C-001: stated">C-001</a>', html)
        self.assertIn("<code>[C-002?]</code>", html)
        self.assertIn('<li>one <a class="tag unrecorded" href="#C-002"', html)
        self.assertIn("<td>x | y</td>", html)
        self.assertIn("<pre><code>&lt;raw&gt;</code></pre>", html)
        self.assertIn('<figure tabindex="0" role="region" aria-label="ER · Diagram"><svg>ER</svg><figcaption>ER</figcaption></figure>', html)
        self.assertIn('<a href="#doc-rules">rules</a>', html)
        self.assertIn('<a href="https://example.invalid/">out</a>', html)


class Schema(unittest.TestCase):
    def test_sql_and_prisma(self):
        files = {
            "db/migrations/001_init.sql": (
                "CREATE TABLE customers (\n  id SERIAL PRIMARY KEY,\n  email TEXT NOT NULL UNIQUE\n);\n"
                "CREATE TABLE invoices (\n  id SERIAL PRIMARY KEY,\n  customer_id INTEGER NOT NULL REFERENCES customers(id),\n"
                "  status TEXT DEFAULT 'draft' CHECK (status IN ('draft', 'sent')),\n  memo TEXT\n);\n"),
            "db/migrations/002_more.sql": (
                "ALTER TABLE invoices ADD COLUMN sent_at TIMESTAMP;\nALTER TABLE invoices DROP COLUMN memo;\n"
                "CREATE TABLE lines (\n  id INT,\n  invoice_id INT NOT NULL,\n  PRIMARY KEY (id),\n"
                "  FOREIGN KEY (invoice_id) REFERENCES invoices (id)\n);\n"),
            "prisma/schema.prisma": (
                "model User {\n  id    Int    @id @default(autoincrement())\n  posts Post[]\n}\n"
                "model Post {\n  id       Int     @id\n  title    String?\n  author   User    @relation(fields: [authorId], references: [id])\n"
                "  authorId Int\n}\n"),
        }
        with fixture.tmpdir() as tmp:
            root = Path(tmp) / "r"
            root.mkdir()
            fixture.git(root, "init", "-q")
            for rel, text in files.items():
                fixture.write(root / rel, text)
            fixture.git(root, "add", ".")
            fixture.git(root, "commit", "-q", "-m", "x")
            entities, relations = schema.extract(Repo(root))
        by = {e["name"]: e for e in entities}
        self.assertEqual(set(by), {"customers", "invoices", "lines", "User", "Post"})
        inv = {c["name"]: c for c in by["invoices"]["columns"]}
        self.assertEqual(list(inv), ["id", "customer_id", "status", "sent_at"])
        self.assertEqual(inv["customer_id"]["key"], "FK")
        self.assertFalse(inv["customer_id"]["nullable"])
        self.assertEqual(inv["status"]["default"], "'draft'")
        self.assertEqual(inv["status"]["constraint"], "CHECK (status IN ('draft', 'sent'))")
        self.assertEqual(inv["status"]["ref"], "db/migrations/001_init.sql:8")
        self.assertEqual(inv["sent_at"]["ref"], "db/migrations/002_more.sql:1")
        self.assertEqual(by["customers"]["columns"][1]["key"], "UK")
        lines = {c["name"]: c for c in by["lines"]["columns"]}
        self.assertEqual(lines["id"]["key"], "PK")
        post = {c["name"]: c for c in by["Post"]["columns"]}
        self.assertEqual(list(post), ["id", "title", "authorId"])
        self.assertTrue(post["title"]["nullable"])
        self.assertEqual(post["authorId"]["key"], "FK")
        ids = {e["id"]: e["name"] for e in entities}
        pairs = {(ids[r["from"]], r["via"], ids[r["to"]]) for r in relations}
        self.assertEqual(pairs, {("invoices", "customer_id", "customers"), ("lines", "invoice_id", "invoices"),
                                 ("Post", "authorId", "User")})


if __name__ == "__main__":
    unittest.main()
