import contextlib
import io
import json
import re
import unittest

import fixture
import ledger


class Review(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.addCleanup(self.tmp.cleanup)
        self.root, self.sha = fixture.make_repo(self.tmp.name)
        self.out = fixture.make_out(self.tmp.name, self.root, self.sha)
        self.data = fixture.with_review(fixture.ledger(self.root, self.sha))

    def render(self):
        fixture.write(self.out / "ledger.json", self.data)
        with contextlib.redirect_stdout(io.StringIO()):
            ledger.render(self.out)

    def problems(self):
        self.render()
        return ledger.check(self.out)[0]

    def assertMiss(self, fragment):
        found = self.problems()
        self.assertTrue(any(fragment in p for p in found), f"{fragment!r} not in {found}")

    def read(self, name):
        return (self.out / name).read_text(encoding="utf-8")

    def gate(self):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            return ledger.main(["check", str(self.out)]), err.getvalue()

    def test_a_complete_review_passes_and_is_rendered_in_both_forms(self):
        self.assertEqual(self.problems(), [])
        self.assertEqual(ledger.check(self.out)[1]["findings"], 1)
        for name in ("review.md", "review.html"):
            text = self.read(name)
            for part in ("An order without a total bypasses the limit", "neither validates the body",
                         "src/app.js:5", "Concurrency and idempotency", "Not reviewed"):
                self.assertIn(part, text)
        self.assertIn("[Design and implementation review](review.md)", self.read("index.md"))

    def test_the_specification_editions_do_not_carry_findings(self):
        self.render()
        for name in ("report.html", "print.html", "slides.html", "evidence.md", "spec/open-questions.md"):
            self.assertNotIn("bypasses the limit", self.read(name))

    def test_the_page_links_to_the_report_and_to_existing_anchors(self):
        self.render()
        page, report = self.read("review.html"), self.read("report.html")
        targets = set(re.findall(r'href="report\.html#([^"]+)"', page))
        self.assertEqual(targets, {"C-001", "G-001"})
        for target in targets:
            self.assertIn(f'id="{target}"', report)
        for target in re.findall(r'href="#([^"]+)"', page):
            self.assertIn(f'id="{target}"', page)

    def test_the_page_escapes_text_and_runs_no_script(self):
        self.data["findings"][0]["title"] = "<script>alert(1)</script>"
        self.data["findings"][0]["problem"] = "<img src=x onerror=alert(1)>"
        self.assertEqual(self.problems(), [])
        self.assertNotIn("<script", self.read("review.html"))
        self.assertNotIn("<img", self.read("review.html"))

    def test_japanese_labels(self):
        self.data["meta"]["lang"] = "ja"
        self.assertEqual(self.problems(), [])
        self.assertIn("# 設計・実装レビュー", self.read("review.md"))
        self.assertIn("反証の確認", self.read("review.html"))

    def test_findings_are_listed_by_severity(self):
        first = self.data["findings"][0]
        self.data["findings"] = [{**first, "id": "R-001", "severity": "low"}, {**first, "id": "R-002"}]
        self.assertEqual(self.problems(), [])
        self.assertEqual(re.findall(r"^### (R-\d+)", self.read("review.md"), re.M), ["R-002", "R-001"])

    def test_no_findings_is_valid_with_every_pass(self):
        self.data["findings"] = []
        self.assertEqual(self.problems(), [])
        self.assertIn("does not establish that the implementation has none", self.read("review.md"))

    def test_every_lens_is_applied(self):
        self.data["reviews"] = [r for r in self.data["reviews"] if r["lens"] != "concurrency"]
        self.assertMiss("no pass for the lens 'concurrency'")

    def test_every_in_scope_item_is_examined(self):
        for entry in self.data["reviews"]:
            entry["covers"] = ["I-001"]
        self.assertMiss("I-002 (config CREDIT_LIMIT): no review pass covers it")

    def test_each_broken_field_is_named(self):
        valid = self.data["findings"][0]
        for change, message in (
            ({"severity": "urgent"}, "R-001: severity must be one of"),
            ({"kind": "style"}, "R-001: kind must be one of"),
            ({"lens": "taste"}, "R-001: lens must be one of"),
            ({"confidence": None}, "R-001: confidence must be one of"),
            ({"scenario": " "}, "R-001: no scenario"),
            ({"refutation": None}, "R-001: no refutation"),
            ({"confidence": "suspected"}, "R-001: no open"),
            ({"concerns": []}, "R-001: concerns names no"),
            ({"concerns": ["C-099"]}, "R-001: concerns unknown entry C-099"),
            ({"sources": ["S-099"]}, "R-001: unknown sources"),
            ({"sources": ["S-002"]}, "R-001: needs implementation evidence"),
        ):
            with self.subTest(change=change):
                self.data["findings"] = [{**valid, **change}]
                self.assertMiss(message)

    def test_a_non_string_field_is_refused(self):
        self.data["findings"][0]["impact"] = 3
        fixture.write(self.out / "ledger.json", self.data)
        self.assertIn("findings[0].impact must be a string", ledger.check(self.out)[0])

    def test_a_finding_can_concern_a_model_element(self):
        self.data = fixture.with_model(self.data)
        for entry in self.data["reviews"]:
            entry["covers"] = ["I-001", "I-002", "I-003"]
        self.data["findings"][0]["concerns"] = ["E-001"]
        self.assertEqual(self.problems(), [])
        self.assertIn("E-001 Order <draft>", self.read("review.md"))

    def test_a_source_only_a_finding_cites_is_used(self):
        self.data["sources"].append({"id": "S-006", "kind": "code", "ref": "src/app.js:6", "quote": "res.status(201).end()"})
        self.data["findings"][0]["sources"].append("S-006")
        self.assertEqual(self.problems(), [])

    def test_a_conflict_read_as_a_bug_needs_a_finding(self):
        self.data["conflicts"] = [{"id": "D-001", "summary": "A missing total is accepted.", "intent": ["S-001"],
                                   "actual": ["S-003"], "reading": "bug"}]
        rules = self.out / "spec" / "rules.md"
        rules.write_text(rules.read_text(encoding="utf-8") + "\nA missing total is accepted [D-001].\n", encoding="utf-8")
        self.assertMiss("D-001: read as a bug, but no finding concerns it")
        self.data["findings"][0]["concerns"].append("D-001")
        self.assertEqual(self.problems(), [])

    def test_the_command_gate_requires_a_review_or_the_reason_it_was_left_out(self):
        del self.data["reviews"], self.data["findings"]
        fixture.write(self.out / "ledger.json", self.data)
        fixture.deliver(self.out)
        code, err = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("MISS the implementation review is not recorded", err)
        self.data["meta"]["review_skipped"] = "the requester asked for the specification alone"
        fixture.write(self.out / "ledger.json", self.data)
        for name in ledger.PRINTED:
            (self.out / name).unlink()
        fixture.deliver(self.out)
        self.assertEqual(self.gate(), (0, ""))

    def test_a_skipped_review_cannot_hold_findings(self):
        self.data["meta"]["review_skipped"] = "not wanted"
        self.assertMiss("meta.review_skipped is set")

    def test_an_edited_or_leaking_page_fails(self):
        self.render()
        page = self.out / "review.html"
        page.write_text(self.read("review.html").replace("</main>", f"{self.root}</main>"), encoding="utf-8")
        found = ledger.check(self.out)[0]
        self.assertIn("review.html contains the checkout path; it is meant to be shared", found)
        self.assertIn("review.html differs from the rendered content; run ledger.py render", found)

    def test_removing_the_review_removes_its_pages(self):
        self.render()
        self.data["reviews"], self.data["findings"] = [], []
        self.render()
        self.assertFalse((self.out / "review.md").exists())
        self.assertFalse((self.out / "review.html").exists())

    def test_merge_adds_a_review_to_an_older_ledger(self):
        older = fixture.ledger(self.root, self.sha)
        fixture.write(self.out / "ledger.json", older)
        fragment = self.out.parent / "review.json"
        fixture.write(fragment, {"reviews": self.data["reviews"], "findings": self.data["findings"]})
        with contextlib.redirect_stdout(io.StringIO()):
            ledger.merge(self.out / "ledger.json", [fragment])
        merged = json.loads(self.read("ledger.json"))
        self.assertEqual([f["id"] for f in merged["findings"]], ["R-001"])


if __name__ == "__main__":
    unittest.main()
