import contextlib
import io
import json
import os
import unittest

import fixture
import ledger
import pdf

FAKE_PDF = b"%PDF-1.7\n1 0 obj << /Type /Pages >>\n2 0 obj << /Type /Page >>\n3 0 obj << /Type /Page >>\n%%EOF\n"


class FakeBrowser:
    printed = []

    def __init__(self, timeout):
        self.version = "FakeChrome/1"
        self.small_slides = []

    def print_pdf(self, url):
        FakeBrowser.printed.append(url)
        return FAKE_PDF

    def close(self):
        pass


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


class Print(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.root, self.sha = fixture.make_repo(self.tmp.name)
        self.out = fixture.make_out(self.tmp.name, self.root, self.sha)
        data = fixture.with_model(json.loads((self.out / "ledger.json").read_text(encoding="utf-8")))
        data["meta"].update(prepared_for="Example Client", issued="2026-12-01")
        fixture.write(self.out / "ledger.json", data)
        quiet(ledger.render, self.out)

    def tearDown(self):
        self.tmp.cleanup()

    def test_client_edition(self):
        page = (self.out / "print.html").read_text(encoding="utf-8")
        self.assertIn('data-theme="light"', page)
        self.assertIn('<body class="print">', page)
        self.assertIn('<section class="cover">', page)
        self.assertIn("<dt>Prepared for</dt><dd>Example Client</dd>", page)
        self.assertIn("<dt>Issued</dt><dd>2026-12-01</dd>", page)
        self.assertIn("@page{size:A4", page)
        self.assertNotIn("<nav", page)
        self.assertNotIn("<script", page)
        self.assertIn('<a href="#doc-database">', page)
        self.assertIn("<h2>1. Introduction</h2>", page)
        self.assertIn('<h3 id="intro-1">1.1 Purpose of this document</h3>', page)
        self.assertIn('<li class="l3"><a href="#intro-1">1.1 Purpose of this document</a></li>', page)
        self.assertIn("<h2>Appendix A Evidence</h2>", page)
        numbered = pdf.number_contents(page, [("1.1 Purpose of this document", 4)])
        self.assertIn('1.1 Purpose of this document</a><span class="leader"></span><span class="pg">4</span>', numbered)

    def test_client_edition_introduction_lists_the_points_to_settle(self):
        page = (self.out / "print.html").read_text(encoding="utf-8")
        intro = page[page.index('id="intro"'):page.index("</section>", page.index('id="intro"'))]
        self.assertIn('<p class="share">Statements backed by recorded intent: 20% (1 of 5).</p>', intro)
        self.assertIn('<h4 id="review-sheet">1.3.2 Points to settle</h4>', intro)
        self.assertIn('<a href="#review-sheet">1.3.2 Points to settle</a>', page)
        self.assertIn('<tr class="gap"><td>1</td><td><span class="swatch gap"></span>not recorded</td>', intro)
        self.assertIn('<span class="who">the product owner</span> <span class="basis">Business rules, Database design</span>', intro)
        self.assertIn('<tr class="unrecorded"><td>2</td><td><span class="swatch unrecorded"></span>to confirm</td>', intro)
        self.assertEqual(intro[intro.index('class="settle"'):].count("<tr class="), 5)

    def test_answer_fields_are_empty_named_and_explain_how_to_keep_responses(self):
        page = (self.out / "print.html").read_text(encoding="utf-8")
        table = page[page.index('class="settle"'):]
        table = table[:table.index("</table>")]
        self.assertIn('<colgroup><col style="width:8mm"><col style="width:19mm"><col style="width:19mm">'
                      '<col style="width:auto"><col style="width:78mm"><col style="width:42mm"></colgroup>', table)
        self.assertIn("<th>Answer (to be filled in)</th>", table)
        self.assertEqual(table.count('contenteditable="plaintext-only" role="textbox" aria-multiline="true"'), 5)
        self.assertIn('aria-label="Answer (to be filled in) #1 – Which currency is the limit in?"', table)
        self.assertEqual(table.count('aria-describedby="answer-help"></div></td></tr>'), 5)
        self.assertIn('id="answer-help"', page)
        self.assertIn("Save as PDF", page)
        self.assertIn('Which currency is the limit in?<span class="why">Why it matters: the rule cannot be applied without it</span>',
                      table)
        self.assertIn(".print table.settle{table-layout:fixed;line-height:1.35}", page)

    def test_each_point_names_who_answers_from_the_ledger_or_says_the_ledger_names_nobody(self):
        page = (self.out / "print.html").read_text(encoding="utf-8")
        table = page[page.index('class="settle"'):]
        table = table[:table.index("</table>")]
        # oracle: G-001 asks "the product owner"; claims carry no one to ask, so the ledger names nobody for them
        self.assertIn('<span class="who">the product owner</span>', table)
        self.assertEqual(table.count('<span class="who none">no reviewer recorded</span>'), 4)
        self.assertIn('<td>The limit defaults to 500 and is set by CREDIT_LIMIT.</td>', table)
        self.assertIn('<span class="who none">no reviewer recorded</span> <span class="basis">S-004 src/app.js:3 · Business rules</span>',
                      table)
        self.assertIn('<th>Who answers · source</th>', table)
        self.assertIn('<p class="settle-note">Record your decision or correction in the Answer column.', page)

    def test_team_only_sheet_needs_no_answers_or_save_instructions(self):
        data = json.loads((self.out / "ledger.json").read_text())
        data["gaps"][0]["audience"] = "team"
        for claim in data["claims"]:
            claim["grade"] = "stated"
        fixture.write(self.out / "ledger.json", data)
        quiet(ledger.render, self.out)
        sheet = (self.out / "print.html").read_text().split('<div class="review-sheet">')[1].split("</table>")[0]
        self.assertIn('<p class="settle-note">No client response required</p>', sheet)
        self.assertNotIn("contenteditable", sheet)
        self.assertNotIn('id="answer-help"', sheet)

    def test_contents_line_matches_a_heading_with_markup_characters(self):
        import report
        ctx = report.Context({}, {}, {}, {}, set(), {})
        body = report.to_html("## Input & output's <limits>", ctx)
        section = f'<section class="doc" id="doc-x"><h2>Rules</h2>{body}</section>'
        _, lines = report.number_sections([section], {"appendix": "Appendix", "figure": "Figure"})
        self.assertEqual(lines[1], ("l3", "doc-x-1", "1.1 Input & output's <limits>"))
        toc = ('<section class="toc"><h2>Contents</h2><ol>'
               + "".join(f'<li class="{lvl}"><a href="#{hid}">{report.esc(text)}</a></li>' for lvl, hid, text in lines)
               + "</ol></section>")
        numbered = pdf.number_contents(toc, [("1.1 Input & output's <limits>", 6)])
        self.assertIn('<span class="pg">6</span>', numbered)

    def test_stamp_boxes_keep_their_own_bottom_rule(self):
        import report
        self.assertNotIn(".print tbody tr:last-child td", report.PRINT_CSS)
        self.assertIn(".print .table tbody tr:last-child td", report.PRINT_CSS)

    def test_wide_diagram_goes_to_a_landscape_page(self):
        import report
        ctx = report.Context({}, {}, {}, {"a.svg": '<svg width="1600">', "b.svg": '<svg width="700">'}, set(), {})
        self.assertIn('<figure class="wide">', report.figure("A", "../diagrams/a.svg", ctx))
        self.assertIn("<figure>", report.figure("B", "../diagrams/b.svg", ctx))

    def test_local_path_in_a_document_is_refused(self):
        path = self.out / "spec" / "rules.md"
        path.write_text(path.read_text(encoding="utf-8") + f"\nSee {self.root}/src [C-001].\n", encoding="utf-8")
        quiet(ledger.render, self.out)
        problems = ledger.check(self.out)[0]
        self.assertIn("print.html contains the checkout path; it is meant to be shared", problems)
        with self.assertRaises(pdf.PrintError):
            pdf.make_pdf(self.out, browser=FakeBrowser)

    def test_pdf_is_written_recorded_and_gated(self):
        target, record = pdf.make_pdf(self.out, browser=FakeBrowser)
        self.assertEqual(target.read_bytes(), FAKE_PDF)
        self.assertEqual(record["pages"], 2)
        self.assertEqual(record["browser"], "FakeChrome/1")
        self.assertTrue(FakeBrowser.printed[-1].startswith("file://") and FakeBrowser.printed[-1].endswith("print.html"))
        self.assertEqual(ledger.check(self.out)[0], [])

        path = self.out / "spec" / "rules.md"
        path.write_text(path.read_text(encoding="utf-8") + "\nAlso [C-001].\n", encoding="utf-8")
        quiet(ledger.render, self.out)
        self.assertIn("specification.pdf is stale; run pdf.py", ledger.check(self.out)[0])
        pdf.make_pdf(self.out, browser=FakeBrowser)
        self.assertEqual(ledger.check(self.out)[0], [])

    def test_pdf_refused_while_the_gate_fails(self):
        (self.out / "evidence" / "prs" / "12.json").unlink()
        with self.assertRaises(pdf.PrintError) as caught:
            pdf.make_pdf(self.out, browser=FakeBrowser)
        self.assertIn("was not harvested", str(caught.exception))
        self.assertFalse((self.out / "specification.pdf").exists())

    @unittest.skipUnless(os.environ.get("REVERSE_DOCUMENT_LIVE_CHROME") == "1", "set REVERSE_DOCUMENT_LIVE_CHROME=1")
    def test_live_chrome(self):
        target, record = pdf.make_pdf(self.out)
        self.assertTrue(target.read_bytes().startswith(b"%PDF"))
        self.assertGreaterEqual(record["pages"], 3)
        self.assertIn(b"/Outlines", target.read_bytes())
        self.assertEqual(ledger.check(self.out)[0], [])

    @unittest.skipUnless(os.environ.get("REVERSE_DOCUMENT_LIVE_CHROME") == "1", "set REVERSE_DOCUMENT_LIVE_CHROME=1")
    def test_phone_answer_expands_inside_its_own_review_row(self):
        browser = pdf.Browser(30)
        self.addCleanup(browser.close)
        browser.call("Emulation.setDeviceMetricsOverride",
                     {"width": 320, "height": 700, "deviceScaleFactor": 1, "mobile": True}, session=True)
        browser.call("Page.navigate", {"url": (self.out / "print.html").as_uri() + "#review-sheet"}, session=True)
        browser.wait_event("Page.loadEventFired")
        browser.call("Runtime.evaluate", {"expression": "document.querySelector('.answer-input').focus()"}, session=True)
        answer = "Use Japanese yen.\nConfirmed by Finance.\nApplies to all orders."
        browser.call("Input.insertText", {"text": answer}, session=True)
        result = browser.call("Runtime.evaluate", {"expression": """(() => {
            const field = document.activeElement, row = field.closest('tr');
            return [field.innerText, document.documentElement.scrollWidth,
                    field.getBoundingClientRect().bottom <= row.getBoundingClientRect().bottom];
        })()""", "returnByValue": True}, session=True)
        self.assertEqual(result["result"]["value"], [answer, 320, True])


if __name__ == "__main__":
    unittest.main()


class Slides(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        root, sha = fixture.make_repo(self.tmp.name)
        self.out = fixture.make_out(self.tmp.name, root, sha)
        data = fixture.with_more(json.loads((self.out / "ledger.json").read_text(encoding="utf-8")))
        data["meta"].update(prepared_for="Example Client")
        data["meta"]["documents"].append("overview")
        del data["meta"]["not_applicable"]["overview"]
        data["claims"].append({"id": "C-009", "doc": "overview", "statement": "The shop takes orders within a credit limit.",
                               "grade": "stated", "sources": ["S-001"]})
        fixture.write(self.out / "spec" / "overview.md", "# Overview\n\nThe shop takes orders within a credit limit [C-009].\n")
        fixture.write(self.out / "ledger.json", data)
        quiet(ledger.render, self.out)

    def tearDown(self):
        self.tmp.cleanup()

    def test_business_deck_and_answer_sheet_agree_on_document_identity_and_review_numbers(self):
        data = json.loads((self.out / "ledger.json").read_text())
        data["meta"]["title"] = "Order intake"
        data["gaps"].append(dict(id="G-002", question="Internal review?", why="Team follow-up", audience="team"))
        data["conflicts"] = [dict(id="D-001", summary="Conflicting refusal behaviour", plain="Review refused orders?",
                                  reading="bug", intent=["S-001"], actual=["S-003"])]
        fixture.write(self.out / "ledger.json", data)
        quiet(ledger.render, self.out)
        deck, spec = [(self.out / filename).read_text() for filename in ("slides.html", "print.html")]
        for page in (deck, spec):
            self.assertIn("<h1>Order intake</h1>", page)
            self.assertIn("<dt>Classification</dt><dd>Confidential</dd>", page)
            self.assertIn("<dt>Generated on</dt>", page)
            self.assertNotIn("<dt>Issued</dt>", page)
        table = spec.split('class="settle"')[1].split("</table>")[0]
        for number, (kind, question) in enumerate((("gap", "Which currency is the limit in?"),
                                                   ("conflict", "Review refused orders?")), 1):
            self.assertIn(f'<span class="no">{number}</span>{question}', deck)
            row = table.split(f'<tr class="{kind}"><td>{number}</td>')[1].split("</tr>")[0]
            self.assertIn(question, row)
        self.assertIn('<td class="reply">No client response required</td>', table)
        self.assertNotIn("Internal review?", deck)
        self.assertIn("Conflicting refusal behaviour", spec)
        report = (self.out / "report.html").read_text()
        header = report.split("<header>")[1].split("</header>")[0]
        self.assertIn("<dt>Generated on</dt>", header)
        self.assertIn('href="print.html#review-sheet"', report)
        self.assertIn("Which currency is the limit in?", header)
        review = report.split('<ol class="todo">')[1].split("</ol>")[0]
        rows = review.split("</li>")
        for number, question in enumerate(("Which currency is the limit in?", "Review refused orders?",
                                            "Internal review?"), 1):
            self.assertIn(f"#{number} · ", rows[number - 1])
            self.assertIn(question, rows[number - 1])
        self.assertIn("No client response required", rows[2])
        self.assertIn("Conflicting refusal behaviour", report.split('id="D-001"')[1])

    def test_deck_covers_screens_and_features_without_database_or_ids(self):
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        self.assertNotIn("<script", deck)
        self.assertIn("@page{size:338.67mm 190.5mm", deck)
        self.assertEqual(deck.count('<section class="slide'), 7)
        for text in ("<h1>the shop</h1>", "<dd>Example Client</dd>", "<h2>What the system is for</h2>",
                     "<li>The shop takes orders within a credit limit.</li>", 'aria-label="Context diagram"',
                     "<td>Place an order", "<h2>How the screens connect</h2>", "<h2>Order form</h2>",
                     "<td>Place order</td>", "Points to confirm", "Which currency is the limit in?"):
            self.assertIn(text, deck)
        self.assertIn('<span class="chip unrecorded">to confirm</span>', deck)
        self.assertNotRegex(deck, r"\[?[CDG]-\d{3}\??\]?")
        self.assertNotIn("er.svg", deck)
        self.assertNotIn("INTEGER", deck)
        self.assertIn('<span class="mark">Confidential</span>', deck)

    def test_points_slide_asks_for_decisions_and_leaves_statements_to_the_specification(self):
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        points = deck[deck.index("<h2>Points to confirm</h2>"):]
        self.assertIn('<div class="gap" id="point-1" tabindex="-1"><b><span class="no">1</span>Which currency is the limit in?</b>', points)
        self.assertNotIn("verdict-strip", deck)
        self.assertNotIn('<div class="unrecorded">', deck)
        self.assertNotIn("The limit defaults to 500 and is set by CREDIT_LIMIT.", deck)
        # oracle: C-002..C-005 are implemented, so four statements are read only from the code
        self.assertIn('<p class="more-note">4 statements in the specification still need confirmation of their '
                      "intended behaviour.</p>", deck[deck.index("<h2>Details</h2>"):])
        report = (self.out / "report.html").read_text(encoding="utf-8")
        statements = ["The limit defaults to 500", "The order form places an order.", "An order records its total.",
                      "POST /orders answers 422"]
        review = report[report.index('id="review"'):]
        positions = [review.index(text) for text in statements]
        self.assertEqual(positions, sorted(positions))

    def test_slides_pdf_is_written_and_gated(self):
        target, record = pdf.make_pdf(self.out, browser=FakeBrowser, target="slides.pdf")
        self.assertEqual(target.name, "slides.pdf")
        self.assertEqual(record["source"], "slides.html")
        self.assertTrue(FakeBrowser.printed[-1].endswith("slides.html"))
        self.assertEqual(ledger.check(self.out)[0], [])
        data = json.loads((self.out / "ledger.json").read_text(encoding="utf-8"))
        data["screens"][0]["purpose"] = "Place an order quickly"
        fixture.write(self.out / "ledger.json", data)
        quiet(ledger.render, self.out)
        self.assertIn("slides.pdf is stale; run pdf.py --slides", ledger.check(self.out)[0])
        pdf.make_pdf(self.out, browser=FakeBrowser)
        pdf.make_pdf(self.out, browser=FakeBrowser, target="slides.pdf")
        self.assertEqual(ledger.check(self.out)[0], [])

    @unittest.skipUnless(os.environ.get("REVERSE_DOCUMENT_LIVE_CHROME") == "1", "set REVERSE_DOCUMENT_LIVE_CHROME=1")
    def test_live_chrome_slides_and_overflow(self):
        target, record = pdf.make_pdf(self.out, target="slides.pdf")
        original = target.read_bytes()
        self.assertTrue(original.startswith(b"%PDF"))
        self.assertEqual(record["pages"], 7)
        self.assertEqual(record["small_text_slides"], [])
        self.assertEqual(ledger.check(self.out)[0], [])

        # A long, valid model value must be refused rather than silently
        # clipped. Failure must preserve the last successfully printed PDF.
        data = json.loads((self.out / "ledger.json").read_text(encoding="utf-8"))
        data["screens"][0]["purpose"] = "Long screen purpose. " * 400
        fixture.write(self.out / "ledger.json", data)
        quiet(ledger.render, self.out)
        with self.assertRaisesRegex(pdf.PrintError, r"content overflows slide\(s\)"):
            pdf.make_pdf(self.out, target="slides.pdf")
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(json.loads((self.out / "slides.pdf.json").read_text(encoding="utf-8")), record)

    def printed(self, change):
        data = json.loads((self.out / "ledger.json").read_text(encoding="utf-8"))
        change(data)
        fixture.write(self.out / "ledger.json", data)
        quiet(ledger.render, self.out)
        return pdf.make_pdf(self.out, target="slides.pdf")[1]

    @unittest.skipUnless(os.environ.get("REVERSE_DOCUMENT_LIVE_CHROME") == "1", "set REVERSE_DOCUMENT_LIVE_CHROME=1")
    def test_phone_deck_keeps_table_text_readable_and_scrolls_wide_drawings_locally(self):
        browser = pdf.Browser(30)
        self.addCleanup(browser.close)
        browser.call("Emulation.setDeviceMetricsOverride",
                     {"width": 320, "height": 700, "deviceScaleFactor": 1, "mobile": True}, session=True)
        browser.call("Page.navigate", {"url": (self.out / "slides.html").as_uri()}, session=True)
        browser.wait_event("Page.loadEventFired")
        result = browser.call("Runtime.evaluate", {"expression": """document.fonts.ready.then(() => {
            const fig = [...document.querySelectorAll('.fig')].find(el => el.scrollWidth > el.clientWidth);
            fig.scrollLeft = fig.scrollWidth;
            return {
                cellSize: parseFloat(getComputedStyle(document.querySelector('.items td')).fontSize),
                pageWidth: document.documentElement.scrollWidth,
                diagramEnd: fig.querySelector('svg').getBoundingClientRect().right,
                viewportEnd: fig.getBoundingClientRect().right
            };
        })""", "awaitPromise": True, "returnByValue": True}, session=True)
        self.assertNotIn("exceptionDetails", result)
        layout = result["result"]["value"]
        self.assertGreaterEqual(layout["cellSize"], 14)
        self.assertEqual(layout["pageWidth"], 320)
        self.assertAlmostEqual(layout["diagramEnd"], layout["viewportEnd"], delta=1)

    @unittest.skipUnless(os.environ.get("REVERSE_DOCUMENT_LIVE_CHROME") == "1", "set REVERSE_DOCUMENT_LIVE_CHROME=1")
    def test_a_long_unbroken_code_span_wraps_instead_of_running_off_the_slide(self):
        def change(data):
            data["screens"][0]["items"][0]["spec"] = "Opens `" + "utm_source=shop&utm_campaign=orders" * 4 + "`."
        self.assertEqual(self.printed(change)["pages"], 7)

    @unittest.skipUnless(os.environ.get("REVERSE_DOCUMENT_LIVE_CHROME") == "1", "set REVERSE_DOCUMENT_LIVE_CHROME=1")
    def test_a_diagram_whose_text_prints_too_small_is_named_by_its_slide(self):
        def change(data):
            screens = [{**data["screens"][0], "id": f"V-1{n:02d}", "route": f"/step/{n}", "items": [],
                        "name": f"Step {n} of a very long ordering journey through the shop"} for n in range(12)]
            data["screens"] += screens
            data["transitions"] += [{"id": f"T-1{n:02d}", "from": a["id"], "to": b["id"], "trigger": "Next",
                                     "tags": ["C-005"]} for n, (a, b) in enumerate(zip(screens, screens[1:]))]
        small = self.printed(change)["small_text_slides"]
        self.assertEqual(len(small), 1)
        self.assertLess(small[0][1], pdf.SLIDE_TEXT_PT)


class Many(unittest.TestCase):
    """A ledger with 40 statements to confirm (36 of them synthetic test data): long lists fold, page and stay counted."""

    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.root, self.sha = fixture.make_repo(self.tmp.name)
        self.out = fixture.make_out(self.tmp.name, self.root, self.sha)
        data = json.loads((self.out / "ledger.json").read_text(encoding="utf-8"))
        fixture.write(self.out / "ledger.json", fixture.with_many(data, self.out))
        quiet(ledger.render, self.out)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_ledger_passes_the_gate(self):
        self.assertEqual(ledger.check(self.out)[0], [])

    def test_report_shows_twelve_points_and_folds_the_other_twenty_nine(self):
        page = (self.out / "report.html").read_text(encoding="utf-8")
        review = page[page.index('id="review"'):page.index('id="doc-')]
        # 1 gap + 4 fixture statements + 36 synthetic = 41 points
        self.assertIn('<a href="#review">all 41 points</a>', page)
        shown, folded = review.split('<details class="more">', 1)
        self.assertEqual(shown.count("<li class="), 12)
        self.assertIn("<summary>29 more points</summary>", folded)
        self.assertIn('<ol class="todo" start="13">', folded)
        self.assertEqual(folded.count("<li class="), 29)

    def test_deck_counts_the_statements_read_from_the_code_instead_of_listing_them(self):
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        self.assertEqual(deck.count('<div class="unrecorded">'), 0)
        # 4 fixture statements + 36 synthetic
        self.assertIn("40 statements in the specification still need confirmation of their intended behaviour.", deck)
        self.assertEqual(deck.count("<h2>Points to confirm"), 1)

    def test_client_edition_tabulates_every_point(self):
        page = (self.out / "print.html").read_text(encoding="utf-8")
        table = page[page.index('class="settle"'):]
        table = table[:table.index("</table>")]
        self.assertEqual(table.count("<tr class="), 41)
        self.assertIn("<td>41</td>", table)
        self.assertEqual(table.count('<span class="who">the product owner</span>'), 1)
        self.assertEqual(table.count('<span class="who none">no reviewer recorded</span>'), 40)
        self.assertIn(".print tr,.print .entry{break-inside:avoid}", page)
