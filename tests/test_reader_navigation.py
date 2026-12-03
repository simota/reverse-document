"""Reader controls preserve the source material and every navigation destination."""
import copy
from pathlib import Path
import unittest

import fixture
import ledger
import report
from labels import TEXT, TITLES
from test_slide_reader import Elements


class ReaderNavigation(unittest.TestCase):
    def page(self, language="en", data=None, documents=None, **options):
        data = copy.deepcopy(data or fixture.ledger(Path("unused"), "a" * 40))
        data["meta"]["lang"] = language
        documents = list(fixture.SPEC.items()) if documents is None else documents
        return report.page(data, documents, {}, TEXT[language], TITLES[language], "", ledger.GRADES,
                           issued="2026-12-01", **options)

    def test_every_report_link_has_a_real_destination_in_both_languages(self):
        for language in ("en", "ja"):
            with self.subTest(language=language):
                markup = self.page(language)
                nodes = Elements(markup).nodes
                ids = {attrs["id"] for _, attrs, _ in nodes if "id" in attrs}
                links = [attrs for tag, attrs, _ in nodes if tag == "a"]
                for link in links:
                    if link["href"].startswith("#"):
                        self.assertIn(link["href"][1:], ids)
                current = [link for link in links if link.get("aria-current") == "page"]
                self.assertEqual([link["href"] for link in current], ["report.html"])
                self.assertIn("slides.html", [link["href"] for link in links])
                self.assertIn("print.html", [link["href"] for link in links])
                self.assertLess(markup.index('class="reader-help"'), markup.index("<main>"))
                self.assertIn(TEXT[language]["reader_intro"], markup)

    def test_change_report_keeps_the_changed_behaviour_as_the_start(self):
        data = fixture.ledger(Path("unused"), "a" * 40)
        data["meta"]["mode"] = "change"
        data["claims"][0].update(change="changed", before="Orders were accepted.")
        markup = self.page(data=data, delta=["# Changes"])
        links = [attrs for tag, attrs, _ in Elements(markup).nodes if tag == "a"]
        self.assertEqual(next(a["href"] for a in links if a.get("class") == "primary"), "#delta")
        self.assertIn("Orders were accepted.", markup)
        self.assertIn("An order above the credit limit is refused.", markup)

    def test_no_chapters_still_has_an_explanation_and_working_start(self):
        data = fixture.ledger(Path("unused"), "a" * 40)
        data.update(claims=[], conflicts=[], gaps=[], sources=[])
        for language in ("en", "ja"):
            markup = self.page(language, data=data, documents=[])
            self.assertIn(TEXT[language]["no_documents"], markup)
            self.assertIn('<a class="primary" href="#summary">', markup)
            self.assertIn('id="summary"', markup)
            self.assertIn(TEXT[language]["no_claims"], markup)
            self.assertIn(TEXT[language]["no_gaps"], markup)

    def test_recorded_collection_limits_are_preserved_escaped_and_printable(self):
        data = fixture.ledger(Path("unused"), "a" * 40)
        statement = 'Review threads <before 2023> were unavailable & not read.'
        data["meta"]["limitations"] = [statement]
        for language in ("en", "ja"):
            for edition in ("screen", "print"):
                with self.subTest(language=language, edition=edition):
                    markup = self.page(language, data=data, edition=edition)
                    self.assertIn(report.esc(statement), markup)
                    self.assertNotIn(statement, markup)
                    self.assertIn('id="record-limits"', markup)
                    self.assertIn(TEXT[language]["collection_limits"], markup)
        # Earlier callers can supply one limitation rather than a list.
        data["meta"]["limitations"] = statement
        self.assertEqual(report.collection_limits(data["meta"]), [statement])

    def test_missing_figure_keeps_its_caption_and_explains_recovery(self):
        for language in ("en", "ja"):
            ctx = report.Context({}, {}, {}, {}, set(), TEXT[language])
            markup = report.figure("Order &amp; result", "../screens/unavailable.png", ctx)
            self.assertIn("Order &amp; result", markup)
            self.assertIn(TEXT[language]["missing_figure"], markup)
            self.assertIn(TEXT[language]["missing_figure_help"], markup)
            self.assertNotIn("<img", markup)
            self.assertNotIn("<script", markup)


if __name__ == "__main__":
    unittest.main()
