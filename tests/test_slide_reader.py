"""Accessible HTML structure and offline reading controls shared by generated decks."""
from html.parser import HTMLParser
from pathlib import Path
import unittest

import fixture
import slides
from labels import TEXT


class Elements(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.nodes = []
        self.stack = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.nodes.append((tag, attrs, list(self.stack)))
        if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}:
            self.stack.append((tag, attrs))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                self.stack = self.stack[:index]
                break


class SlideReader(unittest.TestCase):
    def data(self, language="en"):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["meta"]["lang"] = language
        return data

    def deck(self, data, **kwargs):
        drawings = kwargs.pop("svgs", {})
        images = kwargs.pop("images", {})
        return slides.deck(data, drawings, images, TEXT[data["meta"]["lang"]], "", "2026-12-03", **kwargs)

    def test_editions_are_available_before_the_deck_without_becoming_slide_content(self):
        for language in ("en", "ja"):
            with self.subTest(language=language):
                nodes = Elements(self.deck(self.data(language))).nodes
                controls = [attrs for tag, attrs, parents in nodes if tag == "a"
                            and any("edition-switch" in p.get("class", "").split() for _, p in parents)]
                self.assertIn("report.html", [control["href"] for control in controls])
                self.assertIn("print.html", [control["href"] for control in controls])
                self.assertEqual(sum(control.get("aria-current") == "page" for control in controls), 1)
                for _, attrs, parents in nodes:
                    if "edition-switch" in attrs.get("class", "").split():
                        self.assertFalse(any("slide" in p.get("class", "").split() for _, p in parents))

    def test_model_tables_and_diagrams_have_named_keyboard_scroll_containers(self):
        svg = '<svg width="1400" height="300" viewBox="0 0 1400 300" role="img" aria-label="Context"><text>Customer</text></svg>'
        page = self.deck(self.data(), svgs={"context.svg": svg})
        nodes = Elements(page).nodes
        tables = [(attrs, parents) for tag, attrs, parents in nodes
                  if tag == "table" and "items" in attrs.get("class", "").split()]
        self.assertGreater(len(tables), 0)
        for _, parents in tables:
            tag, wrapper = parents[-1]
            self.assertEqual(tag, "div")
            self.assertEqual(wrapper["class"], "slide-table")
            self.assertEqual(wrapper["role"], "region")
            self.assertEqual(wrapper["tabindex"], "0")
            self.assertIn(TEXT["en"]["table_region"], wrapper["aria-label"])
        figures = [attrs for tag, attrs, _ in nodes if tag == "div" and attrs.get("class") == "fig"]
        self.assertEqual(len(figures), 1)
        self.assertEqual(figures[0]["tabindex"], "0")
        self.assertEqual(figures[0]["role"], "region")
        self.assertIn(TEXT["en"]["diagram_region"], figures[0]["aria-label"])
        self.assertNotIn("<script", page)

    def test_script_keeps_both_images_table_content_and_keyboard_access_to_its_diagram(self):
        data = self.data()
        image = "data:image/png;base64,c3ludGhldGljLXRlc3QtZGF0YQ=="
        svg = '<svg width="1400" height="300" viewBox="0 0 1400 300"><text>Order form</text></svg>'
        script = (
            "# Deck\n\n## Captures\n\nThe order form [C-005?].\n\n"
            "![Portrait illustration](screens/portrait.png) ![Wide illustration](screens/wide.png) [C-005?]\n\n"
            "## Table\n\n| Condition | Result |\n| --- | --- |\n"
            "| An order above the configured credit limit | Refused [C-001] |\n\n"
            "## Flow\n\n![The full order flow](diagrams/screens.svg)\n"
        )
        page = self.deck(data, svgs={"screens.svg": svg},
                         images={"screens/portrait.png": image, "screens/wide.png": image}, script=script)
        nodes = Elements(page).nodes
        captures = [attrs for tag, attrs, _ in nodes if tag == "img"]
        self.assertEqual([capture["alt"] for capture in captures], ["Portrait illustration", "Wide illustration"])
        self.assertIn("An order above the configured credit limit", page)
        self.assertIn("Refused", page)
        tables = [(attrs, parents) for tag, attrs, parents in nodes if tag == "table" and not attrs.get("class")]
        self.assertEqual(len(tables), 1)
        table_wrapper = tables[0][1][-1][1]
        self.assertEqual(table_wrapper["tabindex"], "0")
        self.assertEqual(table_wrapper["role"], "region")
        self.assertTrue(table_wrapper["aria-label"])
        diagrams = [attrs for tag, attrs, _ in nodes if tag == "figure" and attrs.get("class") != "shot"]
        self.assertEqual(len(diagrams), 1)
        self.assertEqual(diagrams[0]["tabindex"], "0")
        self.assertEqual(diagrams[0]["role"], "region")
        self.assertEqual(diagrams[0]["aria-label"], "The full order flow · " + TEXT["en"]["diagram_region"])
        for tag, _, parents in nodes:
            if tag in {"figure", "table", "div"}:
                self.assertFalse(any(parent == "p" for parent, _ in parents), f"{tag} nested inside a paragraph")
        self.assertNotIn("<script", page)

    def test_script_keeps_sentence_punctuation_with_its_unchanged_qualification(self):
        for language, statement, punctuation in (("en", "The currency has not been recorded", "."),
                                                  ("ja", "通貨は記録されていない", "。")):
            with self.subTest(language=language):
                script = ("# Deck\n\n## Limits\n\n| Condition | Recorded result |\n| --- | --- |\n"
                          f"| Currency | {statement} [G-001]{punctuation} |\n")
                page = self.deck(self.data(language), script=script)
                label = TEXT[language]["chip_gap"]
                self.assertIn(f'{statement}<span class="chip-ending"><span class="chip gap">'
                              f'{label}</span>{punctuation}</span></td>', page)


if __name__ == "__main__":
    unittest.main()
