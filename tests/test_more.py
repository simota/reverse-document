import contextlib
import io
import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import fixture
import apispec
import compare
import ledger
import pdf
import schema
import slides
from gitio import Repo

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def commit(base, files):
    root = Path(base) / "r"
    root.mkdir()
    fixture.git(root, "init", "-q")
    for rel, text in files.items():
        fixture.write(root / rel, text)
    fixture.git(root, "add", ".")
    fixture.git(root, "commit", "-q", "-m", "x")
    return Repo(root)


class More(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.root, self.sha = fixture.make_repo(self.tmp.name)
        self.out = fixture.make_out(self.tmp.name, self.root, self.sha)
        self.save(fixture.with_more(self.data()))

    def tearDown(self):
        self.tmp.cleanup()

    def data(self):
        return json.loads((self.out / "ledger.json").read_text(encoding="utf-8"))

    def save(self, data):
        fixture.write(self.out / "ledger.json", data)

    def problems(self):
        quiet(ledger.render, self.out)
        return ledger.check(self.out)[0]

    def assertMiss(self, fragment):
        found = self.problems()
        self.assertTrue(any(fragment in p for p in found), f"{fragment!r} not in {found}")

    def test_a_deck_script_tells_the_story_and_leaves_the_screens_as_an_appendix(self):
        (self.out / ledger.DECK).write_text(
            "# Deck\n\n## In one sentence\n\nThe shop refuses an order above the credit limit [C-001].\n\n"
            "- The limit is 500 [C-003?]\n- Its currency is open [G-001]\n\n"
            "## The rule\n\n| Case | Result |\n| --- | --- |\n| Above the limit | Refused [C-001] |\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        headings = re.findall(r"<h2>([^<]+)</h2>", deck)
        self.assertEqual(headings[:3], ["What this deck covers", "In one sentence", "The rule"])
        self.assertIn('<p class="lead">The shop refuses an order above the credit limit.</p>', deck)
        self.assertIn('The limit is 500<span class="chip unrecorded">observed in the code</span>', deck)
        self.assertIn('Its currency is open<span class="chip gap">not recorded</span>', deck)
        self.assertNotIn("<h2>What the system is for</h2>", deck)
        self.assertNotRegex(deck, r"\[?[CDG]-\d{3}\??\]?")
        self.assertIn('<p class="kick">Appendix</p><h2>Order form</h2>', deck)
        # the script is part of what the deck was rendered from
        (self.out / ledger.DECK).write_text("# Deck\n\n## Changed\n\nA new message [C-001].\n", encoding="utf-8")
        self.assertTrue(any("stale" in p for p in ledger.check(self.out)[0]))

    def test_a_deck_script_opens_with_its_story_and_the_meaning_of_the_marks_it_uses(self):
        (self.out / ledger.DECK).write_text(
            "# Deck\n\n## In one sentence\n\nThe shop refuses an order above the credit limit [C-001].\n\n"
            "- The limit is 500 [C-003?]\n- Its currency is open [G-001]\n\n"
            "## The rule\n\nAbove the limit an order is refused [C-001].\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        agenda = deck[deck.index("<h2>What this deck covers</h2>"):deck.index("<h2>In one sentence</h2>")]
        self.assertEqual(re.findall(r'<li data-page="(\d+)">([^<]+)</li>', agenda),
                         [("03", "In one sentence"), ("04", "The rule"),
                          ("05", "Appendix: How the screens connect, and each screen")])
        self.assertIn('<p class="kick">Appendix</p><h2>How the screens connect</h2>', deck.split('id="slide-5"')[1])
        self.assertIn("No record or test; confirmed in the code", agenda)
        self.assertIn("Not recorded, so not decided", agenda)
        self.assertNotIn("The written record and the code differ", agenda)

    def test_a_deck_script_showing_the_screen_transitions_draws_them_without_ids_and_once(self):
        data = self.data()
        data["screens"].append({"id": "V-009", "name": "Receipt", "route": None, "purpose": "Shows the order",
                                "sources": ["S-007"], "tags": ["C-005"], "covers": []})
        data["transitions"].append({"id": "T-009", "from": "V-001", "to": "V-009", "trigger": "Pay", "tags": ["C-005"]})
        self.save(data)
        (self.out / ledger.DECK).write_text("# Deck\n\n## The flow\n\nA customer orders, then pays [C-005?].\n\n"
                                            "![](diagrams/screens.svg)\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        flow = deck[deck.index("<h2>The flow</h2>"):]
        flow = flow[:flow.index("</svg>")]
        self.assertIn(">Receipt</text>", flow)
        self.assertNotIn("V-009", flow)
        self.assertNotIn("<h2>How the screens connect</h2>", deck)
        self.assertIn('<li data-page="04">Appendix: Screen</li>', deck)

    def test_a_captured_screen_stands_beside_its_facts_and_a_script_can_show_captures_side_by_side(self):
        data = self.data()
        data["screens"][0]["image"] = "screens/order.png"
        self.save(data)
        (self.out / "screens").mkdir()
        (self.out / "screens" / "order.png").write_bytes(PNG)
        (self.out / ledger.DECK).write_text(
            "# Deck\n\n## On screen\n\nA customer places an order on the form [C-005?].\n\n"
            "![1. The form](screens/order.png) ![2. The form again](screens/order.png) [C-005?]\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        self.assertRegex(deck, r'<div class="shotted"><img class="phone" src="data:image/png;base64,[^"]+" alt="Order form">'
                               r'<div><dl class="facts">')
        told = deck[deck.index("<h2>On screen</h2>"):]
        self.assertRegex(told, r'<div class="told"><div class="shots"><figure class="shot">.*?</figure>\s*'
                               r'<figure class="shot">.*?<figcaption>2. The form again<span class="chip unrecorded">[^<]+</span>'
                               r'</figcaption></figure></div>')
        self.assertNotIn("<p><figure", deck)

    def test_a_deck_script_slide_of_little_text_is_set_larger_and_a_table_slide_is_not(self):
        (self.out / ledger.DECK).write_text(
            "# Deck\n\n## Short\n\nThe shop refuses an order above the credit limit [C-001].\n\n"
            "- The limit is 500 [C-003?]\n- Its currency is open [G-001]\n\n"
            "## Long\n\nEvery point of the rule [C-001].\n\n"
            + "".join(f"- {'An order above the credit limit is refused before it is saved ' * 2}{n} [C-001]\n"
                      for n in range(5))
            + "\n## Table\n\nThe rule [C-001].\n\n| Case | Result |\n| --- | --- |\n| Above the limit | Refused [C-001] |\n",
            encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        told = re.findall(r'<div class="(told[^"]*)">', deck)
        self.assertEqual(told, ["told roomy", "told", "told"])

    def test_a_screen_lists_each_transition_whole_with_its_chip_among_its_facts(self):
        data = self.data()
        data["transitions"] += [{"id": "T-002", "from": "V-001", "to": "V-001", "trigger": "Reload", "tags": ["C-003"]},
                                {"id": "T-003", "from": "V-001", "to": "V-001", "trigger": "Back", "tags": ["C-005"]}]
        self.save(data)
        quiet(ledger.render, self.out)
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        self.assertRegex(deck, r'<dt>Goes to</dt><dd class="next"><span class="to">Reload → Order form'
                               r'<span class="chip unrecorded">[^<]+</span></span><span class="to">Back → Order form')
        self.assertNotIn("　/　", deck)

    def test_a_continued_screen_shows_only_its_remaining_items(self):
        data = self.data()
        data["screens"][0]["items"] = [{"name": f"Field {n}", "kind": "input", "spec": "Takes a value " * 6,
                                        "tags": ["C-005"]} for n in range(14)]
        self.save(data)
        quiet(ledger.render, self.out)
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        more = deck[deck.index("<h2>Order form (continued)</h2>"):]
        more = more[:more.index("</section>")]
        self.assertIn('<table class="items">', more)
        self.assertNotIn('class="facts"', more)

    def test_a_deck_script_shows_a_chip_every_row_shares_once_and_sets_a_list_beside_one_capture(self):
        data = self.data()
        data["screens"][0]["image"] = "screens/order.png"
        self.save(data)
        (self.out / "screens").mkdir()
        (self.out / "screens" / "order.png").write_bytes(PNG)
        (self.out / ledger.DECK).write_text(
            "# Deck\n\n## Limits\n\nThe limit applies to every order [C-001].\n\n"
            "| Case | Result |\n| --- | --- |\n| Small | Placed [C-003?] |\n| Large | Refused [C-003?] |\n\n"
            "## Form\n\nThe form places an order [C-005?].\n\n- One field [C-005?]\n- One button [C-005?]\n\n"
            "![The form](screens/order.png) [C-005?]\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        limits = deck[deck.index("<h2>Limits</h2>"):deck.index("<h2>Form</h2>")]
        self.assertRegex(limits, r'<th scope="col"( class="nowrap")?>Result<span class="chip unrecorded">[^<]+</span></th>')
        self.assertRegex(limits, r'<td( class="nowrap")?>Placed</td>')
        self.assertEqual(limits.count('class="chip unrecorded"'), 1)
        form = deck[deck.index("<h2>Form</h2>"):]
        self.assertRegex(form, r'<div class="told roomy"><div class="beside"><ul>.*?</ul>\s*<div class="shots">')

    def test_a_script_table_keeps_a_column_of_short_values_on_one_line(self):
        (self.out / ledger.DECK).write_text(
            "# Deck\n\n## Rules\n\nThe rules [C-001].\n\n| Rank | Rule |\n| --- | --- |\n"
            "| First | An order above the credit limit is refused before it is saved [C-001] |\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        self.assertIn('<th scope="col" class="nowrap">Rank</th><th scope="col">Rule</th>', deck)
        self.assertIn('<td class="nowrap">First</td><td>An order above', deck)

    def test_a_chip_holds_the_last_characters_of_its_statement_on_its_line(self):
        self.assertEqual(slides.glued("Submits the order", '<span class="chip">x</span>'),
                         'Submits the ord<span class="glue">er<span class="chip">x</span></span>')
        self.assertEqual(slides.glued("Opens `/a`", "<b>c</b>"), "Opens <code>/a</code><b>c</b>")
        self.assertEqual(slides.glued("Plain", ""), "Plain")

    def test_the_appendix_lists_the_screens_under_a_short_transition_diagram(self):
        (self.out / ledger.DECK).write_text("# Deck\n\n## Slide\n\nA point [C-001].\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        flow = deck[deck.index("<h2>How the screens connect</h2>"):]
        flow = flow[:flow.index("</section>")]
        self.assertRegex(flow, r'<table class="items compact screen-list">.*<td>Order form</td><td>Place an ord'
                               r'<span class="glue">er<span class="chip unrecorded">')

    def test_a_transition_diagram_too_tall_to_share_its_slide_is_drawn_alone(self):
        data = self.data()
        for n in range(2, 6):
            data["screens"].append({"id": f"V-00{n}", "name": f"Screen {n}", "route": None, "purpose": "Shows a step",
                                    "sources": ["S-007"], "tags": ["C-005"], "covers": []})
            data["transitions"].append({"id": f"T-00{n}", "from": "V-001", "to": f"V-00{n}",
                                        "trigger": f"Open {n}", "tags": ["C-005"]})
        self.save(data)
        (self.out / ledger.DECK).write_text("# Deck\n\n## Slide\n\nA point [C-001].\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        flow = deck[deck.index("<h2>How the screens connect</h2>"):]
        flow = flow[:flow.index("</section>")]
        height = re.search(r'max-height:calc\(var\(--u\)\*([\d.]+)\)', flow)[1]
        self.assertIn(f'height="{height}"', flow)
        self.assertNotIn("screen-list", flow)

    def test_a_captured_screen_sets_its_items_in_the_compact_table(self):
        data = self.data()
        data["screens"][0]["image"] = "screens/order.png"
        self.save(data)
        (self.out / "screens").mkdir()
        (self.out / "screens" / "order.png").write_bytes(PNG)
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        self.assertRegex(deck, r'<div class="shotted">.*?<table class="items compact">')

    def test_a_script_slide_carries_no_kicker_repeating_the_deck_title(self):
        (self.out / ledger.DECK).write_text("# Deck\n\n## Slide\n\nA point [C-001].\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        self.assertIn('<div class="in"><h2>Slide</h2>', deck)
        self.assertIn('<div class="in"><h2>What this deck covers</h2>', deck)
        self.assertIn('<p class="kick">Appendix</p>', deck)

    def test_a_deck_script_shows_a_capture_no_screen_carries_and_gates_a_missing_one(self):
        (self.out / ledger.DECK).write_text("# Deck\n\n## Look\n\nThe form in another look [C-005?].\n\n"
                                            "![Look B](screens/look-b.png) [C-005?]\n", encoding="utf-8")
        self.assertTrue(any("deck.md: image screens/look-b.png does not exist" in p for p in self.problems()))
        (self.out / "screens").mkdir()
        (self.out / "screens" / "look-b.png").write_bytes(PNG)
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        self.assertRegex(deck, r'<figure class="shot"><img src="data:image/png;base64,[^"]+" alt="Look B">')

    def test_a_decision_flow_is_checked_drawn_and_listed_with_the_processing_flows(self):
        data = self.data()
        data["charts"] = [{"id": "W-001", "name": "Ordering", "steps": [
            {"name": "start", "label": "Open the form", "kind": "start", "tags": ["C-005"]},
            {"name": "limit", "label": "Above the limit?", "kind": "decision", "tags": ["C-001"]},
            {"name": "refuse", "label": "Refuse", "kind": "end", "tags": ["C-001"]},
            {"name": "place", "label": "Place", "kind": "end", "tags": ["C-001"]}],
            "links": [{"from": "start", "to": "limit", "tags": ["C-005"]},
                      {"from": "limit", "to": "refuse", "label": "yes", "tags": ["C-001"]},
                      {"from": "limit", "to": "place", "label": "no", "tags": ["C-001"]}]}]
        self.save(data)
        self.assertEqual(self.problems(), [])
        svg = (self.out / "diagrams" / "chart-W-001.svg").read_text(encoding="utf-8")
        ET.fromstring(svg)
        self.assertIn('<polygon class="box"', svg)
        self.assertIn(">Above the limit?</text>", svg)
        for label, target in (("yes", "Refuse"), ("no", "Place")):
            x, y = map(float, re.search(rf'<text class="label" x="([\d.]+)" y="([\d.]+)"[^>]*>{label}</text>', svg).groups())
            left, top, h = map(float, re.search(rf'<rect class="box" x="([\d.]+)" y="([\d.]+)" width="[\d.]+" '
                                                rf'height="([\d.]+)"[^>]*/><text class="title"[^>]*>{target}</text>', svg).groups())
            self.assertLess(left - x, 60, label)
            self.assertTrue(top - 4 <= y <= top + h / 2, label)
        flows = (self.out / "spec" / "flows.md").read_text(encoding="utf-8")
        self.assertIn("## W-001 Ordering", flows)
        self.assertIn("![Ordering](../diagrams/chart-W-001.svg)", flows)
        data["charts"][0]["steps"][0]["kind"] = "loop"
        data["charts"][0]["links"].append({"from": "place", "to": "nowhere", "tags": ["C-001"]})
        self.save(data)
        found = self.problems()
        for fragment in ("W-001.start: kind must be one of", "W-001 link 4: to 'nowhere' is not a step"):
            self.assertTrue(any(fragment in p for p in found), f"{fragment!r} not in {found}")

    def test_the_agenda_fills_two_columns_evenly(self):
        (self.out / ledger.DECK).write_text("# Deck\n\n" + "".join(f"## Slide {n}\n\nA point [C-001].\n\n"
                                                                  for n in range(12)), encoding="utf-8")
        self.assertEqual(self.problems(), [])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        self.assertIn('<ol class="agenda" style="grid-template-rows:repeat(7,auto)">', deck)

    def test_a_deck_script_is_held_to_the_same_tracing_as_the_documents(self):
        (self.out / ledger.DECK).write_text("# Deck\n\n## Slide\n\nAn untraced message.\n\n- A claim [C-999]\n"
                                            "- The limit [C-003]\n- The parseOrder() call [C-001]\n", encoding="utf-8")
        found = self.problems()
        for fragment in (f"{ledger.DECK}:5: no tag", f"{ledger.DECK}: [C-999] is not in the ledger",
                         f"{ledger.DECK}: C-003 is implemented; tag it [C-003?]", "reads as code"):
            self.assertTrue(any(fragment in p for p in found), f"{fragment!r} not in {found}")

    def test_every_box_in_a_diagram_leads_to_its_evidence_in_the_report(self):
        self.save(self.data())
        quiet(ledger.render, self.out)
        page = (self.out / "report.html").read_text(encoding="utf-8")
        links = re.findall(r'<a href="#([CDG]-\d{3})"><title>([^<]*)</title><g class="(\w+)">', page)
        # context: Customer; screens: Order form; state: placed, void; er: orders
        self.assertEqual(sorted(t for t, _, _ in links), ["C-001", "C-001", "C-004", "C-005", "G-001"])
        for tid, tip, cls in links:
            self.assertIn(f'id="{tid}"', page)
        self.assertIn(("C-005", "Order form — C-005 — implemented only or inferred", "unrecorded"), links)
        self.assertIn(("G-001", "void — G-001 — not recorded", "gap"), links)
        standalone = []
        for path in (self.out / "diagrams").glob("*.svg"):
            for a in ET.fromstring(path.read_text(encoding="utf-8")).iterfind(".//{*}a"):
                standalone.append(a.get("href"))
        self.assertCountEqual(standalone, [f"../report.html#{tid}" for tid, _, _ in links])
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        for drawing in re.findall(r"<svg\b.*?</svg>", deck, re.S):
            self.assertNotIn("<a ", drawing)

    def test_every_arrowhead_and_crow_foot_takes_the_evidence_of_its_line(self):
        data = self.data()
        data["entities"].append({"id": "E-002", "name": "customers", "label": "Customer", "ref": "db/schema.sql:1",
                                 "tags": ["G-001"], "covers": [], "columns": [
                                     {"name": "id", "type": "INTEGER", "nullable": False, "key": "PK", "ref": "db/schema.sql:1"}]})
        data["relations"] = [{"id": "K-001", "from": "E-001", "to": "E-002", "kind": "many-to-one", "via": "id",
                              "label": "placed by", "tags": ["G-001"]}]
        self.save(data)
        quiet(ledger.render, self.out)
        ends = 0
        for path in sorted((self.out / "diagrams").glob("*.svg")):
            svg = path.read_text(encoding="utf-8")
            for cls, body in re.findall(r'<g class="edge (\w+)">(<path [^>]*>)</g>', svg):
                for marker in re.findall(r'marker-(?:start|end)="url\(#[\w-]+-(\w+)\)"', body):
                    ends += 1
                    self.assertEqual(marker, cls, f"{path.name}: {body}")
            self.assertNotIn('stroke-dasharray="', svg, path.name)
        # context 1, screens 1, state 2, sequence 2, er 2 (both ends of K-001)
        self.assertEqual(ends, 8)

    def test_comparison_outputs_distinguish_same_line_at_different_revisions(self):
        path = self.root / "tests/app.test.js"
        path.write_text(path.read_text().replace("rejects orders over the credit limit", "rejects excessive orders"))
        fixture.git(self.root, "commit", "-qam", "Clarify the credit limit test")
        target = fixture.git(self.root, "rev-parse", "HEAD")
        data = self.data()
        data["meta"].update(mode="change", base_revision=self.sha, revision=target)
        prior = next(s for s in data["sources"] if s["id"] == "S-002")
        prior["side"] = "base"
        data["sources"].append({**prior, "id": "S-008", "side": "target", "quote": "rejects excessive orders"})
        data["claims"][0]["sources"].append("S-008")
        for lang, base_label, target_label in (("en", "Base revision", "Target revision"),
                                             ("ja", "比較元リビジョン", "対象リビジョン")):
            with self.subTest(language=lang):
                data["meta"]["lang"] = lang
                self.save(data)
                self.assertEqual(self.problems(), [])
                old = f"{base_label} {self.sha} · tests/app.test.js:1"
                new = f"{target_label} {target} · tests/app.test.js:1"
                for name in ("spec/features.md", "evidence.md", "report.html", "print.html"):
                    content = (self.out / name).read_text()
                    self.assertIn(old, content, name)
                    self.assertIn(new, content, name)
                deck = (self.out / "slides.html").read_text()
                for label, sha in ((base_label, self.sha), (target_label, target)):
                    # the deck's cover names each version by its short commit ID
                    self.assertIn(f"<dt>{label}</dt><dd>{sha[:12]}</dd>", deck)
                    self.assertNotIn(sha, deck)
                self.assertIn(f"{target_label} {target} · web/orders.html:1", (self.out / "spec/screens.md").read_text())

    def test_everything_renders_and_passes(self):
        self.assertEqual(self.problems(), [])
        features = (self.out / "spec" / "features.md").read_text(encoding="utf-8")
        self.assertIn("| F-001 Place an order | CR |", features)
        self.assertIn("| F-001 Place an order | yes [C-001] |", features)
        self.assertIn("`tests/app.test.js:1`", features)
        api = (self.out / "spec" / "api.md").read_text(encoding="utf-8")
        self.assertIn("| `total` | body | `integer` | required |", api)
        self.assertIn("| `422` | over_limit |", api)
        self.assertIn("`order.placed`", (self.out / "spec" / "events.md").read_text(encoding="utf-8"))
        self.assertIn("`0 3 * * *`", (self.out / "spec" / "jobs.md").read_text(encoding="utf-8"))
        flows = (self.out / "spec" / "flows.md").read_text(encoding="utf-8")
        self.assertIn("../diagrams/sequence-Q-001.svg", flows)
        svg = (self.out / "diagrams" / "sequence-Q-001.svg").read_text(encoding="utf-8")
        ET.fromstring(svg)
        self.assertIn('text-anchor="middle">POST /orders</text>', svg)
        self.assertRegex(svg, r'class="numtext"[^>]*>1</text>')
        self.assertRegex(svg, r'class="numtext"[^>]*>2</text>')
        # the return step is told apart by an open arrowhead, not by a dash that means "implemented only"
        self.assertIn('<path d="M222,144 L91,144" marker-end="url(#seq001-open-unrecorded)"/>', svg)
        self.assertNotIn('stroke-dasharray="', svg)
        page = (self.out / "print.html").read_text(encoding="utf-8")
        self.assertIn("<h2>Revision history</h2>", page)
        self.assertIn("<td>Approver</td>", page)
        self.assertIn('"Confidential"', page)

    def test_long_sequence_steps_wrap_above_their_arrow_and_clear_the_next_step(self):
        data = self.data()
        flow = data["sequences"][0]
        flow["participants"].append("Ledger")
        message = "Check each line of the order before confirming payment. " * 4
        flow["steps"][0].update(to="Ledger", message=message.strip())
        self.save(data)
        quiet(ledger.render, self.out)
        root = ET.parse(self.out / "diagrams" / "sequence-Q-001.svg").getroot()
        label, reply = root.findall('.//{*}text[@class="label"]')
        lines = label.findall("{*}tspan")
        self.assertGreater(len(lines), 1)
        self.assertEqual(" ".join(line.text for line in lines), message.strip())
        last_y = float(label.get("y")) + sum(float(line.get("dy")) for line in lines)
        self.assertLess(last_y + 14, float(reply.get("y")))

    def test_model_references_are_checked(self):
        data = self.data()
        data["features"][0]["crud"] = {"E-009": "CX"}
        data["permissions"][0]["role"] = "A-009"
        data["sequences"][0]["steps"][0]["to"] = "Nobody"
        data["jobs"][0]["schedule"] = None
        data["events"][0]["direction"] = "sideways"
        self.save(data)
        found = self.problems()
        for fragment in ("crud names 'E-009'", "must be letters from CRUD", "role 'A-009' is not a person actor",
                         "to 'Nobody' is not a participant", "needs a schedule or a trigger", "direction must be one of"):
            self.assertTrue(any(fragment in p for p in found), f"{fragment!r} not in {found}")

    def test_endpoint_location_must_name_the_path(self):
        data = self.data()
        data["endpoints"][0]["ref"] = "src/app.js:1"
        self.save(data)
        self.assertMiss("N-001: src/app.js:1 does not mention '/orders'")

    def test_screen_image(self):
        data = self.data()
        data["screens"][0]["image"] = "screens/order.png"
        self.save(data)
        self.assertMiss("image screens/order.png does not exist")
        (self.out / "screens").mkdir()
        (self.out / "screens" / "order.png").write_bytes(b"not a png")
        self.assertMiss("is not a PNG or JPEG")
        (self.out / "screens" / "order.png").write_bytes(PNG)
        self.assertEqual(self.problems(), [])
        self.assertIn("../screens/order.png", (self.out / "spec" / "screens.md").read_text(encoding="utf-8"))
        self.assertIn('src="data:image/png;base64,', (self.out / "report.html").read_text(encoding="utf-8"))
        data["screens"][0]["image"] = "../secret.png"
        self.save(data)
        with self.assertRaisesRegex(ValueError, "must be a path under screens/"):
            quiet(ledger.render, self.out)
        self.assertTrue(any("must be a path under screens/" in p for p in ledger.check(self.out)[0]))

    def test_change_list(self):
        data = self.data()
        data["claims"][0].update(change="changed")
        self.save(data)
        self.assertMiss("a changed claim needs `before`")
        data["claims"][0]["before"] = "Orders over the limit went to review."
        self.save(data)
        self.assertEqual(self.problems(), [])
        index = (self.out / "index.md").read_text(encoding="utf-8")
        self.assertIn("## Changes in this version", index)
        self.assertIn("| Change | Before | This version | Evidence |", index)
        self.assertIn("| changed | Orders over the limit went to review. | An order above the credit limit is refused. |", index)
        self.assertIn('id="delta"', (self.out / "report.html").read_text(encoding="utf-8"))

    def test_code_in_prose_is_flagged(self):
        path = self.out / "spec" / "rules.md"
        text = path.read_text(encoding="utf-8")
        for sentence, word in (("Call placeOrder first [C-001].", "placeOrder"),
                               ("The customer_id links them [C-001].", "customer_id"),
                               ("It runs repo.save( on success [C-001].", "repo.save(")):
            path.write_text(text + "\n" + sentence + "\n", encoding="utf-8")
            self.assertMiss(f"{word!r} reads as code")
        path.write_text(text + "\nThe `customer_id` field and macOS and iPhone are fine [C-001].\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])

    def test_compare(self):
        quiet(ledger.render, self.out)
        newer = Path(self.tmp.name) / "newer"
        newer.mkdir()
        data = self.data()
        data["claims"][0]["statement"] = "Orders above the limit go to review."
        data["claims"][2]["grade"] = "inferred"
        data["gaps"] = []
        data["entities"][0]["columns"].append({"name": "note", "type": "TEXT", "ref": "db/schema.sql:1"})
        fixture.write(newer / "ledger.json", data)
        old, new = compare.load(self.out), compare.load(newer)
        text = compare.markdown(old, new, compare.diff(old, new))
        self.assertIn("## Statements: Added\n\n- Orders above the limit go to review.", text)
        self.assertIn("## Statements: Removed\n\n- An order above the credit limit is refused.", text)
        self.assertIn("implemented → inferred", text)
        self.assertIn("## Open points no longer found\n\n- `G-001` the rule cannot be applied without it", text)
        self.assertNotIn("Which currency is the limit in?", text)
        self.assertIn("- ~ entities `orders` `columns.note`: not recorded →", text)


class Extraction(unittest.TestCase):
    def test_openapi_yaml_graphql_and_protobuf(self):
        files = {
            "api/openapi.yaml": (
                "openapi: 3.0.0\nsecurity:\n  - bearer: []\npaths:\n  /orders/{id}:\n    parameters:\n"
                "      - $ref: '#/components/parameters/Id'\n    get:\n      summary: Read an order  # comment\n"
                "      description: |\n        Long text\n        over lines\n      responses:\n        '200':\n"
                "          description: The order\n        '404':\n          description: No such order\n"
                "    delete:\n      operationId: deleteOrder\n      security: []\n      responses:\n"
                "        '204': {description: Deleted}\n"
                "components:\n  parameters:\n    Id:\n      name: id\n      in: path\n      required: true\n"
                "      schema:\n        type: string\n"),
            "api/other.json": json.dumps({"swagger": "2.0", "paths": {"/ping": {"get": {
                "summary": "Ping", "parameters": [{"name": "q", "in": "query", "type": "string"}],
                "responses": {"200": {"description": "pong"}}}}}}, indent=2),
            "schema.graphql": "type Query {\n  order(id: ID!): Order\n  orders(first: Int = 10): [Order!]!\n}\n",
            "svc.proto": "service Orders {\n  rpc Place (PlaceRequest) returns (Order);\n  rpc Watch (WatchRequest) returns (stream Order);\n}\n",
            "package.json": '{"name": "x"}',
        }
        with fixture.tmpdir() as tmp:
            found = apispec.extract(commit(tmp, files))
        ops = {(e["method"], e["path"]): e for e in found}
        get = ops[("GET", "/orders/{id}")]
        self.assertEqual(get["summary"], "Read an order")
        self.assertEqual(get["auth"], "bearer")
        self.assertEqual(get["request"], [{"name": "id", "in": "path", "type": "string", "required": True, "description": None}])
        self.assertEqual([r["status"] for r in get["responses"]], ["200", "404"])
        self.assertEqual(get["ref"], "api/openapi.yaml:5")
        delete = ops[("DELETE", "/orders/{id}")]
        self.assertEqual(delete["summary"], "deleteOrder")
        self.assertIsNone(delete["auth"])
        self.assertEqual(delete["responses"], [{"status": "204", "meaning": "Deleted"}])
        ping = ops[("GET", "/ping")]
        self.assertEqual(ping["request"][0]["in"], "query")
        self.assertTrue(ping["ref"].startswith("api/other.json:"))
        self.assertTrue(ops[("QUERY", "order")]["request"][0]["required"])
        self.assertEqual(ops[("QUERY", "orders")]["request"][0]["type"], "Int")
        self.assertEqual(ops[("RPC", "Watch")]["responses"][0]["meaning"], "stream")
        self.assertEqual(ops[("RPC", "Place")]["ref"], "svc.proto:2")
        self.assertEqual(len(found), 7)

    def test_orm_models(self):
        files = {
            "db/schema.rb": (
                'ActiveRecord::Schema.define do\n  create_table "customers", force: :cascade do |t|\n'
                '    t.string "email", null: false\n    t.timestamps\n  end\n'
                '  create_table "orders" do |t|\n    t.references :customer, null: false\n'
                '    t.integer "total", default: 0\n  end\n  add_foreign_key "orders", "customers"\nend\n'),
            "shop/models.py": (
                "from django.db import models\n\nclass Product(models.Model):\n"
                "    name = models.CharField(max_length=40, unique=True)\n"
                "    maker = models.ForeignKey('Maker', on_delete=models.CASCADE, null=True)\n\n"
                "class Maker(models.Model):\n    title = models.TextField()\n"),
            "app/tables.py": (
                "class Line(Base):\n    __tablename__ = 'lines'\n    id = Column(Integer, primary_key=True)\n"
                "    order_id = Column(ForeignKey('orders.id'), nullable=False)\n"
                "    note: Mapped[Optional[str]] = mapped_column(String(80))\n"),
            "src/entity.ts": (
                '@Entity("payments")\nexport class Payment {\n  @PrimaryGeneratedColumn()\n  id: number;\n\n'
                '  @Column({ type: "decimal", nullable: true })\n  amount?: number;\n\n'
                '  @ManyToOne(() => Product)\n  @JoinColumn({ name: "product_id" })\n  product: Product;\n}\n'),
        }
        with fixture.tmpdir() as tmp:
            repo = commit(tmp, files)
            entities, relations = schema.extract(repo)
        by = {e["name"]: {c["name"]: c for c in e["columns"]} for e in entities}
        self.assertTrue(by["customers"]["id"]["implicit"])
        self.assertFalse(by["customers"]["email"]["nullable"])
        self.assertIn("created_at", by["customers"])
        self.assertEqual(by["orders"]["customer_id"]["field"], "customer")
        self.assertEqual(by["orders"]["total"]["default"], "0")
        self.assertEqual(by["Product"]["name"]["key"], "UK")
        self.assertEqual(by["Product"]["maker_id"]["key"], "FK")
        self.assertTrue(by["Product"]["id"]["implicit"])
        self.assertEqual(by["lines"]["id"]["key"], "PK")
        self.assertFalse(by["lines"]["order_id"]["nullable"])
        self.assertTrue(by["lines"]["note"]["nullable"])
        self.assertEqual(by["payments"]["amount"]["type"], "decimal")
        self.assertEqual(by["payments"]["product_id"]["field"], "product")
        ids = {e["id"]: e["name"] for e in entities}
        pairs = {(ids[r["from"]], r["via"], ids[r["to"]]) for r in relations}
        self.assertEqual(pairs, {("orders", "customer_id", "customers"), ("Product", "maker_id", "Maker"),
                                 ("lines", "order_id", "orders"), ("payments", "product_id", "Product")})


def tiny_pdf(titles):
    objs = {1: b"<</Type /Catalog /Pages 2 0 R /Outlines 3 0 R>>",
            2: b"<</Type /Pages /Kids [10 0 R 11 0 R 12 0 R] /Count 3>>",
            10: b"<</Type /Page /Parent 2 0 R>>", 11: b"<</Type /Page /Parent 2 0 R>>",
            12: b"<</Type /Page /Parent 2 0 R>>", 3: b"<</Type /Outlines /First 20 0 R>>"}
    for i, (title, page) in enumerate(titles):
        n = 20 + i
        raw = b"<FEFF" + title.encode("utf-16-be").hex().upper().encode() + b">"
        nxt = f" /Next {n + 1} 0 R".encode() if i + 1 < len(titles) else b""
        objs[n] = b"<</Title " + raw + f" /Dest [{page} 0 R /XYZ 0 0 0]".encode() + nxt + b">>"
    return b"%PDF-1.7\n" + b"".join(f"{n} 0 obj\n".encode() + body + b"\nendobj\n" for n, body in objs.items())


class Contents(unittest.TestCase):
    def test_outline_and_numbering(self):
        data = tiny_pdf([("概要", 11), ("Rules & more", 12)])
        self.assertEqual(pdf.outline(data), [("概要", 2), ("Rules & more", 3)])
        page = ('<section class="toc"><h2>Contents</h2><ol><li><a href="#doc-overview">概要</a></li>'
                '<li><a href="#doc-rules">Rules &amp; more</a></li><li><a href="#x">Other</a></li></ol>'
                '<div class="reading"><ul><li><a href="#doc-rules">Rules &amp; more</a></li></ul></div></section>')
        numbered = pdf.number_contents(page, pdf.outline(data))
        self.assertIn('概要</a><span class="leader"></span><span class="pg">2</span>', numbered)
        self.assertIn('Rules &amp; more</a><span class="leader"></span><span class="pg">3</span>', numbered)
        self.assertIn('<a href="#x">Other</a></li>', numbered)
        self.assertEqual(numbered.count('class="pg"'), 2)
        self.assertEqual(pdf.outline(b"%PDF-1.7\n1 0 obj\n<</Type /Catalog /Pages 2 0 R>>\nendobj\n"), [])


if __name__ == "__main__":
    unittest.main()
