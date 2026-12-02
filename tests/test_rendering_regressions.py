"""Boundary inputs that must not hang, rewrite markup or silently clip a deliverable."""
import base64
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

import fixture
import diagrams
import labels
import pdf
import report
import slides


class Elements(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.tags = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class MarkdownRegression(unittest.TestCase):
    def context(self, **kwargs):
        return report.Context(kwargs.get("claims", {}), {}, {}, kwargs.get("svgs", {}), {"rules"}, {},
                              kwargs.get("images", {}))

    def test_non_heading_hash_lines_terminate_and_keep_their_text(self):
        # Keep the timeout outside the parser, so a regression fails this test
        # rather than consuming the runner's memory until the whole CI times out.
        code = """import json, sys
sys.path.insert(0, sys.argv[1])
import report
ctx = report.Context({}, {}, {}, {}, set(), {})
print(json.dumps([report.to_html(s, ctx) for s in
                 ('#123', '####### ordinary text', '#', '#123\\n## Heading\\nbody')]))
"""
        result = subprocess.run([sys.executable, "-c", code, str(fixture.SCRIPTS)],
                                capture_output=True, text=True, check=True, timeout=3)
        self.assertEqual(json.loads(result.stdout), ["<p>#123</p>", "<p>####### ordinary text</p>", "<p>#</p>",
                                                    "<p>#123</p>\n<h3>Heading</h3>\n<p>body</p>"])

    def test_markdown_in_a_badge_tooltip_stays_literal(self):
        statement = 'See [terms](https://example.invalid/) and **quoted** [C-002], "exactly".'
        ctx = self.context(claims={"C-001": {"grade": "stated", "statement": statement}})
        rendered = report.inline("Confirmed [C-001].", ctx)
        anchors = [attrs for tag, attrs in Elements(rendered).tags if tag == "a"]
        self.assertEqual(anchors, [{"class": "tag stated", "href": "#C-001", "title": statement}])
        self.assertNotIn("<strong>", rendered)

    def test_inline_svg_text_is_not_parsed_as_markdown(self):
        svg = '<svg><text>**literal** [C-001] [label](https://example.invalid/)</text></svg>'
        ctx = self.context(svgs={"er.svg": svg})
        rendered = report.inline("![ER](../diagrams/er.svg)", ctx)
        self.assertEqual(rendered, f"<figure>{svg}<figcaption>ER</figcaption></figure>")

    def test_bold_content_still_formats_tags_but_code_stays_literal(self):
        ctx = self.context(claims={"C-001": {"grade": "stated", "statement": "ok"}})
        rendered = report.inline("**Rule [C-001]** and `[C-001] <raw>`", ctx)
        self.assertIn('<strong>Rule <a class="tag stated"', rendered)
        self.assertIn("</a></strong>", rendered)
        self.assertIn("<code>[C-001] &lt;raw&gt;</code>", rendered)

    def test_link_labels_keep_bold_and_code_formatting(self):
        ctx = self.context()
        rendered = report.inline('[**Important rule**](rules.md) and [`a < b` with **care**](https://example.invalid/)', ctx)
        self.assertEqual(rendered, '<a href="#doc-rules"><strong>Important rule</strong></a> and '
                         '<a href="https://example.invalid/"><code>a &lt; b</code> with <strong>care</strong></a>')

    def test_link_label_formatting_never_creates_nested_anchors_or_figures(self):
        ctx = self.context(claims={"C-001": {"grade": "stated", "statement": "ok"}},
                           svgs={"er.svg": "<svg></svg>"})
        label = report.inline('**[C-001]** [other](rules.md) ![diagram](../diagrams/er.svg) `<raw>`', ctx, label=True)
        self.assertEqual([tag for tag, attrs in Elements(label).tags], ["strong", "code"])
        rendered = report.link(label, "rules.md", ctx)
        self.assertEqual([attrs for tag, attrs in Elements(rendered).tags if tag == "a"], [{"href": "#doc-rules"}])

    def test_image_attributes_are_escaped_and_figures_are_block_elements(self):
        src = 'data:image/png;base64,abc" onerror="unexpected'
        ctx = self.context(images={"screens/a.png": src})
        rendered = report.to_html('![A "quoted" screen](../screens/a.png)', ctx)
        self.assertTrue(rendered.startswith('<figure class="shot">'))
        self.assertNotIn("<p>", rendered)
        images = [attrs for tag, attrs in Elements(rendered).tags if tag == "img"]
        self.assertEqual(images, [{"src": src, "alt": 'A "quoted" screen'}])

    def test_css_strings_escape_newlines_and_html_delimiters(self):
        rendered = report.css_string('a\nb\r</style>"')
        self.assertNotIn("\n", rendered)
        self.assertNotIn("\r", rendered)
        self.assertNotIn("<", rendered)
        self.assertIn("\\a ", rendered)


class SlideRegression(unittest.TestCase):
    def test_a_backed_feature_notes_missing_evidence_and_keeps_its_public_label(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        feature = data["features"][0]
        feature.update(label="Ordering", tags=["C-001", "G-001"])
        page = self.deck(data)
        row = page.split('<table class="items features">')[1].split("</table>")[0]
        self.assertIn('<span class="lbl">Ordering</span>', row)
        self.assertIn('<span class="chip gap">not recorded</span>', row)
        self.assertNotIn("href=", row)
        self.assertNotIn(feature["id"], row)

    def test_technical_only_scope_shows_its_behavior_and_distinguishes_inference(self):
        data = fixture.ledger(Path("unused"), "a" * 40)
        data["claims"] = [dict(data["claims"][1], grade="inferred")]
        deck = self.deck(data)
        self.assertIn("<h2>Interfaces</h2>", deck)
        self.assertIn('POST /orders answers 422 over_limit when refused.<span class="chip unrecorded">inferred</span>', deck)
        self.assertNotIn("observed in the code", deck)

    def test_contents_and_adjacent_links_follow_the_actual_paginated_deck(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["screens"][0]["items"] *= 32
        page = self.deck(data)
        parts = page.split('<div class="deck-page"')
        index = [attrs["href"] for tag, attrs in Elements(parts[0]).tags if tag == "a"]
        count = len(parts) - 1
        self.assertEqual(index, [f"#slide-{i}" for i in range(1, count + 1)])
        for i, part in enumerate(parts[1:], 1):
            self.assertTrue(part.startswith(f' id="slide-{i}" tabindex="-1">'))
            links = [attrs["href"] for tag, attrs in Elements(part).tags if tag == "a"]
            adjacent = [f"#slide-{j}" for j in (i - 1, i + 1) if 1 <= j <= count]
            handoff = ["report.html#evidence"] if i == count else []
            self.assertEqual(links, ["#deck-contents", *adjacent, *handoff])

    def test_closing_has_the_same_evidence_destination_with_or_without_gaps(self):
        data = fixture.ledger(Path("unused"), "a" * 40)
        for gaps in (list(data["gaps"]), [], [dict(id="G-008", audience="team", question="Internal?")]):
            data["gaps"] = gaps
            page = self.deck(data)
            self.assertIn('href="report.html#evidence"', page)
            self.assertNotIn("review-sheet", page)

    def test_overview_claims_are_paginated_without_omitting_any(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        statements = [f"Purpose statement {n}." for n in range(8)]
        data["claims"] += [{"id": f"C-{100 + n}", "doc": "overview", "grade": "stated", "statement": value}
                           for n, value in enumerate(statements)]
        svg = '<svg><text>Context marker</text></svg>'
        rendered = slides.deck(data, {"context.svg": svg}, {}, labels.TEXT["en"], "", "2026-11-28")
        purpose = [part for part in rendered.split('<section class="slide ') if '<h2>What the system is for' in part]
        # oracle: a one-line statement is 42 + 32 high against a 480 budget, so six fit a slide and eight take two,
        # shared out evenly
        self.assertEqual([part.count("<li>") for part in purpose], [4, 4])
        for statement in statements:
            self.assertEqual(rendered.count(statement), 1)
        self.assertEqual(rendered.count("Context marker"), 1)
        self.assertTrue(all("Context marker" not in part for part in purpose))

    def test_a_tall_context_diagram_keeps_its_own_slide_after_the_purpose(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["claims"] += [{"id": "C-100", "doc": "overview", "grade": "stated", "statement": "Shop marker."}]
        tall = '<svg width="1000" height="600"><text>Context marker</text></svg>'
        rendered = slides.deck(data, {"context.svg": tall}, {}, labels.TEXT["en"], "", "2026-11-28")
        purpose = [part for part in rendered.split('<section class="slide ') if '<h2>What the system is for' in part]
        self.assertNotIn("Context marker", purpose[0])
        self.assertIn("<h2>Context", rendered)

    def test_the_cover_names_the_system_without_calling_it_restored(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        cover = self.deck(data).split('<section class="slide ')[1]
        self.assertNotIn(labels.TEXT["en"]["title"], cover)
        self.assertNotIn("Restored", self.deck(data))

    def test_a_row_without_a_label_is_not_given_room_for_one(self):
        item = {"name": "Button", "kind": "action", "spec": "あ" * 25}
        self.assertEqual(slides.item_height(item), 18 + 22.5)
        self.assertEqual(slides.item_height(item, "要確認"), 18 + 22.5 * 2)

    def test_a_short_purpose_shares_its_slide_with_the_context_diagram(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["claims"] += [{"id": "C-100", "doc": "overview", "grade": "stated", "statement": "Shop marker."}]
        rendered = slides.deck(data, {"context.svg": "<svg><text>Context marker</text></svg>"}, {},
                               labels.TEXT["en"], "", "2026-11-28")
        purpose = [part for part in rendered.split('<section class="slide ') if '<h2>What the system is for' in part]
        self.assertEqual(len(purpose), 1)
        self.assertIn("Context marker", purpose[0])
        self.assertNotIn("<h2>Context", rendered)

    def test_a_conflict_qualifies_a_feature_without_presenting_a_review_task(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["conflicts"] = [dict(id="D-001", summary="Limit marker differs.", reading="bug")]
        data["features"][0]["tags"].append("D-001")
        rendered = self.deck(data)
        self.assertIn('Place an order<span class="chip conflict">differs from intent</span>', rendered)
        self.assertNotIn("#point-", rendered)
        self.assertNotIn("Limit marker differs.", rendered)

    def test_small_screens_share_a_slide_and_a_large_one_keeps_its_own(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["screens"] += [{"id": f"V-00{n}", "name": f"Entry {n}", "route": f"/entry/{n}", "purpose": "Leads to the form.",
                             "items": [{"name": "Banner", "kind": "action", "spec": "Opens the form."}], "tags": []}
                            for n in (2, 3)]
        data["screens"].append({"id": "V-004", "name": "Long list", "route": "/list", "purpose": "Lists orders.", "tags": [],
                                "items": [{"name": f"Column {n}", "kind": "display", "spec": "Long rule text. " * 12}
                                          for n in range(8)]})
        rendered = self.deck(data)
        self.assertIn("<h2>Order form and 2 more</h2>", rendered)
        for name in ("Order form", "Entry 2", "Entry 3"):
            self.assertEqual(rendered.count(f'<section class="panel"><h3>{name}</h3>'), 1)
        self.assertIn("<h2>Long list</h2>", rendered)
        self.assertNotIn('<h3>Long list</h3>', rendered)

    def test_a_split_shares_entries_out_instead_of_leaving_one_alone(self):
        # oracle: 106 * 3 + 138 = 456 fits 480 and a fifth does not, so two slides; 3 + 2 is the even split
        self.assertEqual([len(page) for page in slides.fill([106, 106, 106, 138, 106], lambda h: h, 480)], [3, 2])
        self.assertEqual(slides.fill([], lambda h: h, 480), [[]])
        self.assertEqual(slides.fill([600, 10], lambda h: h, 480), [[600], [10]])

    def test_features_are_rows_of_one_table_with_their_screens(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["features"] += [{**data["features"][0], "id": f"F-1{n}", "name": f"Feature {n}"} for n in range(5)]
        rendered = self.deck(data)
        self.assertEqual(rendered.count('<table class="items features">'), 1)
        feature_table = rendered.split('<table class="items features">')[1].split("</table>")[0]
        self.assertEqual(feature_table.count("<tr><td>"), len(data["features"]))
        for feature in data["features"]:
            self.assertNotIn(feature["id"], feature_table)
        self.assertNotIn('class="card"', rendered)

    def test_the_flow_drawings_replace_the_whole_diagram_and_never_grow_past_their_size(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        flow = ['<svg width="800" height="400"><text>Flow one</text></svg>',
                '<svg width="500" height="200"><text>Flow two</text></svg>']
        rendered = slides.deck(data, {"screens.svg": "<svg><text>Whole flow</text></svg>"}, {}, labels.TEXT["en"], "",
                               "2026-11-28", flow=flow)
        self.assertNotIn("Whole flow", rendered)
        self.assertIn("<h2>How the screens connect (continued)</h2>", rendered)
        self.assertIn('max-width:calc(var(--u)*500);max-height:calc(var(--u)*200)', rendered)

    def test_code_spans_in_business_rules_show_as_code_and_the_route_stays_apart(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["claims"][0]["statement"] = "The order form uses `/contact`."
        page = self.deck(data)
        self.assertIn("The order form uses <code>/contact</code>.", page)
        self.assertIn('<code class="route">', page)


    def deck(self, data):
        return slides.deck(data, {}, {}, labels.TEXT["en"], "", "2026-11-28")

    def test_change_mode_distinguishes_previous_behavior_and_never_presents_removed_purpose_as_current(self):
        data = fixture.ledger(Path("unused"), "a" * 40)
        data["meta"]["mode"] = "change"
        for c, change in zip(data["claims"], ("removed", "changed", "added")):
            c.update(doc="overview", change=change, statement=f"Result of {change}")
            if change != "added":
                c["before"] = f"Original {change}"
        page = self.deck(data)
        self.assertIn("<h2>Changes in this version</h2>", page)
        for c in data["claims"]:
            cid = c["id"]
            self.assertEqual(page.count(c["statement"]), 1)
            self.assertIn(f'<b class="delta-kind">{c["change"]}</b>', page)
            self.assertIn(f'href="report.html#{cid}" id="source-{cid}" aria-labelledby="source-{cid} change-{cid}"', page)
            current = f'<dt>This version</dt><dd><span id="change-{cid}">{c["statement"]}</span>'
            self.assertIn(current, page)
            if "before" in c:
                prior = f'<dt>Before</dt><dd>{c["before"]}</dd>'
                self.assertLess(page.index(prior), page.index(current))
        self.assertNotIn("<h2>What the system is for</h2>", page)

    def test_gap_and_conflict_questions_are_absent_for_both_audiences(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["gaps"][0]["plain"] = "Which currency do customers pay in?"
        data["gaps"].append(dict(id="G-002", question="Internal review?", audience="team"))
        data["conflicts"] = [dict(id="D-001", summary="Uncertain cause.", reading="bug", plain="Is that intended?")]
        page = self.deck(data)
        for point in data["gaps"] + data["conflicts"]:
            for field in ("question", "summary", "plain"):
                if field in point:
                    self.assertNotIn(point[field], page)
        self.assertNotIn("Points to confirm", page)
        self.assertNotIn("Likely defects", page)

    def test_team_classification_does_not_hide_uncertainty_about_a_presented_feature(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["conflicts"] = [dict(id="D-001", summary="Dev stub trims late.", reading="bug", audience="team")]
        data["features"][0]["tags"].append("D-001")
        page = self.deck(data)
        self.assertIn('Place an order<span class="chip conflict">differs from intent</span>', page)
        self.assertNotIn("Dev stub", page)

    def test_the_title_replaces_the_scope_on_every_slide(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        data["meta"]["scope"] = "orders (abc1234 vs develop def5678) diff"
        data["meta"]["title"] = "Ordering"
        rendered = self.deck(data)
        self.assertNotIn("abc1234", rendered)
        self.assertIn("<h1>Ordering</h1>", rendered)
        self.assertIn("<title>Ordering Summary</title>", rendered)
        self.assertEqual(rendered.count("<span>Ordering — Summary</span>"), rendered.count("<footer>"))

    def test_long_screen_items_continue_on_the_next_slide_without_omitting_any(self):
        data = fixture.with_more(fixture.ledger(Path("unused"), "a" * 40))
        screen = data["screens"][0]
        screen["items"] = [{"name": f"Field {n}", "kind": "input", "spec": f"Rule {n}. " + "Long rule text. " * 20}
                           for n in range(6)]
        rendered = self.deck(data)
        self.assertGreater(rendered.count(f"<h2>{screen['name']} (continued)</h2>"), 0)
        for n in range(6):
            self.assertEqual(rendered.count(f"<td>Field {n}</td>"), 1)

    def test_jargon_names_system_words_and_response_codes_but_not_amounts_or_urls(self):
        page = ("<p>The backend API rejects it with 400 and the 201 応答 waits on a キュー; the マニフェスト lacks it. "
                "A URL, 400 円, 254 文字 and 2000 件 are plain. 与信限度額は500でした。 The default was 500.</p>")
        self.assertEqual(pdf.jargon(page), ["201", "400", "API", "backend", "キュー", "マニフェスト"])

    def test_jargon_names_code_settings_and_files_but_not_routes_or_box_subtitles(self):
        page = ("<p>The check in OrderForm.tsx misses <code>limit</code>; CREDIT_LIMIT is unset and createdAt is late.</p>"
                '<code class="route">/orders/new_item</code><svg><style>.sub{fill:red}</style>'
                '<text class="sub">/orders/snake_case</text><text class="legend">Stated</text>'
                '<text class="label">Relays the IP in X-Forwarded-For</text><text class="title">ALB</text></svg>')
        self.assertEqual(pdf.jargon(page), ["ALB", "CREDIT_LIMIT", "OrderForm.tsx", "X-Forwarded-For", "createdAt", "limit"])


class DiagramRegression(unittest.TestCase):
    def test_model_ids_cannot_create_svg_elements_or_attributes(self):
        unsafe_id = 'M-001\"><script>unexpected</script><marker id="'
        model = {"id": unsafe_id, "name": "States", "states": [{"name": "ready"}],
                 "transitions": [{"from": "ready", "to": "ready", "event": "again"}]}
        rendered = diagrams.machine(model, lambda tags: "stated", labels.TEXT["en"], "")
        ET.fromstring(rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;script&gt;", rendered)

    def screen_geometry(self, wordy=""):
        """Boxes and labels of a screen diagram with two separate flows and returns between neighbouring screens."""
        screens = [{"id": i, "name": name, "route": "/" + i.lower()} for i, name in
                   (("A", "Form"), ("B", "Confirm"), ("C", "Done"), ("X", "Inbox list"), ("Y", "Inbox detail"),
                    ("Z", "Inbox settings"))]
        moves = [(None, "A", "Open directly" + wordy), ("A", "B", "Check"), ("B", "A", "Fix"), ("B", "C", "Send"),
                 (None, "X", "Open the menu" + wordy), ("X", "Y", "Click a row" + wordy), ("Y", "X", "Close" + wordy),
                 ("X", "Z", "Settings" + wordy), ("Z", "X", "Back to the list" + wordy)]
        svg = diagrams.screens(screens, [{"from": f, "to": to, "trigger": why} for f, to, why in moves],
                               lambda tags: "stated", labels.TEXT["en"], "")
        boxes, words = {}, []

        def walk(node, dx, dy):
            if node.tag.endswith("g") and node.get("transform", "").startswith("translate("):
                tx, ty = node.get("transform")[10:-1].split(",")
                dx, dy = dx + float(tx), dy + float(ty)
            rect = next((c for c in node if c.tag.endswith("rect") and c.get("class") == "box"), None)
            if rect is not None:
                title = next(c.text for c in node if c.get("class") == "title")
                boxes[title] = (float(rect.get("x")) + dx, float(rect.get("y")) + dy,
                                float(rect.get("width")), float(rect.get("height")))
            if node.tag.endswith("text") and node.get("class") == "label":
                lines = [t.text for t in node if t.tag.endswith("tspan")] or [node.text]
                w = max(diagrams.width(line, 12.5) for line in lines) + 8
                words.append((float(node.get("x")) + dx - w / 2, float(node.get("y")) + dy - 13, w,
                              17 + diagrams.LINE_H * (len(lines) - 1)))
            for child in node:
                walk(child, dx, dy)
        walk(ET.fromstring(svg), 0, 0)
        return boxes, words

    def test_a_box_many_lines_meet_grows_and_each_label_sits_by_its_own_source(self):
        screens = [{"id": "L", "name": "Landing", "route": "/lp"}] + [
            {"id": f"S{n}", "name": f"Source {n}", "route": f"/s{n}"} for n in range(6)]
        svg = diagrams.screens(screens, [{"from": f"S{n}", "to": "L", "trigger": f"Banner {n}"} for n in range(6)],
                               lambda tags: "stated", labels.TEXT["en"], "")
        root = ET.fromstring(svg)
        boxes = {g.find("{*}text").text: g.find("{*}rect") for g in root.iter("{http://www.w3.org/2000/svg}g")
                 if g.find("{*}rect") is not None and g.find("{*}rect").get("class") == "box"}
        self.assertGreaterEqual(float(boxes["Landing"].get("height")), diagrams.PORT_GAP * 7)
        words = {t.text: float(t.get("x")) for t in root.iter("{http://www.w3.org/2000/svg}text") if t.get("class") == "label"}
        landing = float(boxes["Landing"].get("x"))
        for n in range(6):
            source = boxes[f"Source {n}"]
            self.assertLess(words[f"Banner {n}"] - float(source.get("x")) - float(source.get("width")),
                            landing - words[f"Banner {n}"])

    def test_a_tall_stack_of_flows_splits_into_drawings_with_their_own_markers(self):
        screens = [{"id": f"{g}{n}", "name": f"Screen {g}{n}", "route": f"/{g}{n}"} for g in "AB" for n in range(6)]
        moves = [{"from": f"{g}{n}", "to": f"{g}0", "trigger": "Open"} for g in "AB" for n in range(1, 6)]
        whole = diagrams.screens(screens, moves, lambda tags: "stated", labels.TEXT["en"], "")
        pages = diagrams.screens(screens, moves, lambda tags: "stated", labels.TEXT["en"], "", box=(1136, 480))
        self.assertEqual(len(pages), 2)
        for n, page in enumerate(pages):
            ET.fromstring(page)
            self.assertIn(f'id="scr{n}-arrow-stated"', page)
            self.assertNotIn('url(#scr-', page)
        self.assertEqual(sum(page.count('class="box"') for page in pages), whole.count('class="box"'))
        one = diagrams.screens(screens[:6], moves[:5], lambda tags: "stated", labels.TEXT["en"], "", box=(1136, 480))
        self.assertEqual(len(one), 1)

    def test_the_legend_names_only_the_line_kinds_drawn(self):
        t = labels.TEXT["en"]
        svg = diagrams.screens([{"id": "A", "name": "Form", "route": "/a"}, {"id": "B", "name": "Done", "route": "/b"}],
                               [{"from": "A", "to": "B", "trigger": "Send", "tags": []}],
                               lambda tags: "conflict" if tags is None else "stated", t, "")
        legend = svg[svg.index('<g class="legend"'):]
        self.assertIn(t["legend_stated"], legend)
        self.assertIn(t["legend_conflict"], legend)
        self.assertNotIn(t["legend_unrecorded"], legend)
        self.assertNotIn(t["legend_gap"], legend)

    def test_separate_flows_get_separate_bands(self):
        boxes, _ = self.screen_geometry()
        first = max(boxes[n][1] + boxes[n][3] for n in ("Form", "Confirm", "Done"))
        self.assertGreater(min(boxes[n][1] for n in ("Inbox list", "Inbox detail", "Inbox settings")), first)

    def test_labels_clear_every_box_and_each_other(self):
        self.assert_labels_clear(*self.screen_geometry())

    def test_labels_longer_than_the_column_gap_clear_every_box_and_stay_in_the_drawing(self):
        boxes, words = self.screen_geometry(" from the header of the page that lists every inquiry")
        self.assert_labels_clear(boxes, words)
        self.assertGreaterEqual(min(word[0] for word in words), 0)

    def test_a_long_label_wraps_so_the_drawing_stays_narrow(self):
        boxes, words = self.screen_geometry(" from the header of the page that lists every inquiry")
        self.assertLessEqual(max(word[2] for word in words), diagrams.FLOW_LABEL + 8)
        self.assertGreater(max(word[3] for word in words), 17)

    def test_wrapping_keeps_words_and_opens_a_line_with_its_bracket(self):
        self.assertEqual(diagrams.wrap("管理画面サイドメニュー「海洋葬の申込」をクリック", 180),
                         ["管理画面サイドメニュー", "「海洋葬の申込」を", "クリック"])

    def assert_labels_clear(self, boxes, words):
        def overlaps(a, b):
            return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]
        self.assertEqual(len(words), 9)
        for n, word in enumerate(words):
            for box in boxes.values():
                self.assertFalse(overlaps(word, box), (word, box))
            for other in words[n + 1:]:
                self.assertFalse(overlaps(word, other), (word, other))


class PDFRegression(unittest.TestCase):
    def browser(self, overflow):
        browser = pdf.Browser.__new__(pdf.Browser)
        browser.events = []
        browser.wait_event = mock.Mock()

        def call(method, params=None, session=False):
            if method == "Runtime.evaluate" and params.get("returnByValue"):
                return {"result": {"value": {"overflow": overflow, "small": []}}}
            if method == "Page.printToPDF":
                return {"data": base64.b64encode(b"%PDF-test").decode()}
            return {}
        browser.call = mock.Mock(side_effect=call)
        return browser

    def test_overflowing_slide_is_refused_before_pdf_printing(self):
        browser = self.browser([2, 4])
        with self.assertRaisesRegex(pdf.PrintError, r"overflows slide\(s\) 2, 4"):
            browser.print_pdf("file:///slides.html")
        self.assertFalse(any(call.args[0] == "Page.printToPDF" for call in browser.call.call_args_list))

    def test_printing_uses_print_media_and_allows_a_fitting_page(self):
        browser = self.browser([])
        self.assertEqual(browser.print_pdf("file:///print.html"), b"%PDF-test")
        self.assertEqual(browser.call.call_args_list[0],
                         mock.call("Emulation.setEmulatedMedia", {"media": "print"}, session=True))

    def test_browser_start_failure_closes_pipes_and_removes_its_profile(self):
        with fixture.tmpdir() as tmp:
            profile = Path(tmp) / "profile"
            profile.mkdir()
            opened = []
            real_pipe = os.pipe

            def pipe():
                pair = real_pipe()
                opened.extend(pair)
                return pair

            with mock.patch.object(pdf, "find_chrome", return_value="/missing/chrome"), \
                    mock.patch.object(pdf.tempfile, "mkdtemp", return_value=str(profile)), \
                    mock.patch.object(pdf.os, "pipe", side_effect=pipe), \
                    mock.patch.object(pdf.subprocess, "Popen", side_effect=OSError("cannot execute")):
                with self.assertRaisesRegex(pdf.PrintError, "cannot start the browser"):
                    pdf.Browser(1)
            self.assertFalse(profile.exists())
            for fd in opened:
                with self.assertRaises(OSError):
                    os.fstat(fd)
