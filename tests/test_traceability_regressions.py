"""Only evidence badges visible in the rendered document establish traceability."""
import contextlib
import io
import unittest

import fixture
import ledger


class TraceabilityRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.addCleanup(self.tmp.cleanup)
        root, sha = fixture.make_repo(self.tmp.name)
        self.out = fixture.make_out(self.tmp.name, root, sha)

    def check_rules(self, body):
        fixture.write(self.out / "spec/rules.md", "# Rules\n\n" + body
                      + "\n\nThe limit defaults to 500 [C-003?]; its currency is unknown [G-001].\n")
        with contextlib.redirect_stdout(io.StringIO()):
            ledger.render(self.out)
        return ledger.check(self.out)[0]

    def test_code_links_and_image_labels_do_not_trace_a_paragraph(self):
        for text in ("`[C-001]`", "**`[C-001]`**", "[C-001](https://example.invalid/)",
                     "![C-001](screens/example.png)", "[source](https://example.invalid/[C-001])"):
            with self.subTest(text=text):
                problems = self.check_rules(f"An order above the credit limit is refused {text}.")
                self.assertTrue(any("spec/rules.md:3: no tag" in p for p in problems), problems)
                self.assertIn("C-001: not tagged in spec/rules.md", problems)

    def test_code_fences_and_hidden_comments_do_not_cite_a_claim(self):
        for text in ("```text\n[C-001]\n```", "~~~\n[C-001]\n~~~", "<!-- [C-001] -->"):
            with self.subTest(text=text):
                problems = self.check_rules(text)
                self.assertIn("C-001: not tagged in spec/rules.md", problems)
                self.assertFalse(any("no tag" in p for p in problems), problems)

    def test_literal_tag_examples_do_not_create_unknown_or_grade_errors(self):
        problems = self.check_rules("Examples `[C-001?]` and `[C-999]` are literal text [C-001].")
        self.assertEqual(problems, [])
        page = (self.out / "report.html").read_text()
        self.assertIn("<code>[C-001?]</code>", page)
        self.assertIn("<code>[C-999]</code>", page)

    def test_replaced_document_title_does_not_cite_a_claim(self):
        fixture.write(self.out / "spec/rules.md",
                      "# Business rules [C-001]\n\n"
                      "The limit defaults to 500 [C-003?]; its currency is unknown [G-001].\n")
        with contextlib.redirect_stdout(io.StringIO()):
            ledger.render(self.out)
        self.assertIn("C-001: not tagged in spec/rules.md", ledger.check(self.out)[0])
        page = (self.out / "report.html").read_text()
        section = page.split('id="doc-rules"', 1)[1].split("</section>", 1)[0]
        self.assertNotIn('href="#C-001"', section)

    def test_plain_and_bold_tags_still_trace_paragraphs_lists_and_tables(self):
        for text in ("An order above the limit is refused [C-001].",
                     "An order above the limit is refused **[C-001]**.",
                     "- An order above the limit is refused **[C-001]**.",
                     "| Rule | Evidence |\n|---|---|\n| Refuse orders above the limit | **[C-001]** |"):
            with self.subTest(text=text):
                self.assertEqual(self.check_rules(text), [])

    def test_chapter_outline_keeps_repeated_headings_distinct_and_cites_each_passage_once(self):
        self.assertEqual(self.check_rules("## **Credit** & limits\n\nRule one [C-001].\n\n"
                                          "## Credit & limits [C-001]\n\nRule two [C-001]."), [])
        page = (self.out / "report.html").read_text()
        outline = page.split('<details class="chapter-outline">')[1].split("</details>")[0]
        for number in (1, 2):
            anchor = f"section-rules-{number}"
            self.assertIn(f'<a href="#{anchor}">Credit &amp; limits</a>', outline)
            self.assertEqual(page.count(f'id="{anchor}"'), 1)
        self.assertNotIn('href="#C-001"', outline)
        self.assertIn('href="#cite-rules-C-001-3">Business rules · Credit &amp; limits (3)</a>', page)
        self.assertNotIn("cite-rules-C-001-4", page)
        self.assertNotIn('class="chapter-outline"', (self.out / "print.html").read_text())

    def test_each_visible_citation_has_a_distinct_return_link_in_the_screen_report(self):
        self.assertEqual(self.check_rules("Literal `[C-001]` and a rule [C-001].\n\n"
                                          "| Rule | Evidence |\n|---|---|\n| Repeat | **[C-001]** |"), [])
        page = (self.out / "report.html").read_text()
        evidence = page.split('id="C-001"', 1)[1].split("</ul>", 1)[0]
        self.assertTrue(evidence.startswith(' tabindex="-1"'))
        self.assertNotIn('href="#C-001"', evidence)
        for number in (1, 2):
            anchor = f"cite-rules-C-001-{number}"
            self.assertEqual(page.count(f'id="{anchor}"'), 1)
            self.assertIn(f'<a href="#{anchor}">Business rules ({number})</a>', evidence)
        self.assertNotIn("cite-rules-C-001-3", page)
        printed = (self.out / "print.html").read_text()
        self.assertNotIn("cite-rules-C-001-", printed)
        self.assertIn('Cited in: <a href="#doc-rules">Business rules</a>', printed)


if __name__ == "__main__":
    unittest.main()
