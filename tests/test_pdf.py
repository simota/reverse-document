import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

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
        self.assertEqual(page.count('<nav'), 1)
        self.assertIn('<nav class="edition-switch"', page)
        self.assertIn('<a href="print.html" aria-current="page">', page)
        self.assertNotIn('id="report-index"', page)
        self.assertNotIn("<script", page)
        self.assertIn('<a href="#doc-database">', page)
        self.assertIn("<h2>1. Introduction</h2>", page)
        self.assertIn('<h3 id="intro-1">1.1 Purpose of this document</h3>', page)
        self.assertIn('<li class="l3"><a href="#intro-1">1.1 Purpose of this document</a></li>', page)
        self.assertIn("<h2>Appendix A Evidence</h2>", page)
        numbered = pdf.number_contents(page, [("1.1 Purpose of this document", 4)])
        self.assertIn('1.1 Purpose of this document</a><span class="leader"></span><span class="pg">4</span>', numbered)

    def test_client_edition_opens_with_scope_and_keeps_provenance_in_the_appendix(self):
        page = (self.out / "print.html").read_text(encoding="utf-8")
        intro = page.split('id="intro">', 1)[1].split("</section>", 1)[0]
        evidence = page.split('id="evidence">', 1)[1].split("</section>", 1)[0]
        self.assertIn('aria-label="Context diagram"', intro)
        self.assertNotIn('class="tally"', intro)
        self.assertIn('class="tally"', evidence)
        self.assertIn("res.status(422)", evidence)
        self.assertNotIn("contenteditable", page)
        self.assertNotIn("review-sheet", page)
        self.assertNotIn("Record your decision", page)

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

    def test_change_edition_lists_changed_behaviour_before_the_document_chapters(self):
        data = json.loads((self.out / "ledger.json").read_text())
        data["meta"]["mode"] = "change"
        data["claims"][0].update(change="changed", before="Orders above the credit limit were accepted.")
        fixture.write(self.out / "ledger.json", data)
        quiet(ledger.render, self.out)
        page = (self.out / "print.html").read_text()
        delta = page.split('<section class="doc" id="delta">', 1)[1].split("</section>", 1)[0]
        self.assertIn("Orders above the credit limit were accepted.", delta)
        self.assertIn("An order above the credit limit is refused.", delta)
        self.assertIn('href="#C-001"', delta)
        self.assertLess(page.index('id="delta">'), page.index('id="doc-rules">'))

    def test_stamp_boxes_keep_their_own_bottom_rule(self):
        import report
        self.assertNotIn(".print tbody tr:last-child td", report.PRINT_CSS)
        self.assertIn(".print .table tbody tr:last-child td", report.PRINT_CSS)

    def test_wide_diagram_goes_to_a_landscape_page(self):
        import report
        ctx = report.Context({}, {}, {}, {"a.svg": '<svg width="1600">', "b.svg": '<svg width="700">'}, set(), {})
        self.assertIn('<figure class="wide" tabindex="0" role="region" aria-label="A · Diagram">', report.figure("A", "../diagrams/a.svg", ctx))
        self.assertIn('<figure tabindex="0" role="region" aria-label="B · Diagram">', report.figure("B", "../diagrams/b.svg", ctx))

    def test_wide_diagram_warning_survives_accessible_reader_attributes(self):
        import report
        ctx = report.Context({}, {}, {}, {"wide.svg": '<svg width="1600"></svg>',
                                          "small.svg": '<svg width="700"></svg>'}, set(), {})
        markup = report.figure("Wide &amp; detailed", "diagrams/wide.svg", ctx)
        markup += report.figure("Small", "diagrams/small.svg", ctx)
        self.assertEqual(pdf.small_text(markup), ["Wide & detailed"])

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

    def test_page_references_follow_reflow_without_changing_the_html_edition(self):
        class ReflowBrowser(FakeBrowser):
            documents = []
            oscillate = False

            def print_pdf(self, url):
                page = Path(unquote(urlsplit(url).path)).read_text(encoding="utf-8")
                self.documents.append(page)
                # Adding the first reference pushes its target onto the second page.
                ref = 12 if "C-003? · p." in page else 11
                if self.oscillate and "C-003? · p. 2" in page:
                    ref = 11
                return (b"%PDF-1.7\n1 0 obj <</Type /Catalog /Pages 2 0 R /Dests 3 0 R>> endobj\n"
                        b"2 0 obj <</Type /Pages /Kids [11 0 R 12 0 R]>> endobj\n"
                        + f"3 0 obj <</C-003 [{ref} 0 R /XYZ 0 0 0]>> endobj\n".encode()
                        + b"11 0 obj <</Type /Page>> endobj\n12 0 obj <</Type /Page>> endobj\n%%EOF\n")

        source = self.out / "print.html"
        original = source.read_bytes()
        target, _ = pdf.make_pdf(self.out, browser=ReflowBrowser)
        first, second, final = ReflowBrowser.documents
        self.assertNotIn("C-003? · p.", first)
        self.assertIn("C-003? · p. 1</a>", second)
        self.assertIn("C-003? · p. 2</a>", final)
        self.assertNotIn("C-003? · p. 1", final)
        self.assertEqual(source.read_bytes(), original)
        saved = target.read_bytes()
        ReflowBrowser.oscillate = True
        with self.assertRaisesRegex(pdf.PrintError, "did not stabilize"):
            pdf.make_pdf(self.out, browser=ReflowBrowser)
        self.assertEqual(target.read_bytes(), saved)

    @unittest.skipUnless(os.environ.get("REVERSE_DOCUMENT_LIVE_CHROME") == "1", "set REVERSE_DOCUMENT_LIVE_CHROME=1")
    def test_live_chrome(self):
        target, record = pdf.make_pdf(self.out)
        self.assertTrue(target.read_bytes().startswith(b"%PDF"))
        self.assertGreaterEqual(record["pages"], 3)
        self.assertIn(b"/Outlines", target.read_bytes())
        self.assertEqual(ledger.check(self.out)[0], [])

    @unittest.skipUnless(os.environ.get("REVERSE_DOCUMENT_LIVE_CHROME") == "1", "set REVERSE_DOCUMENT_LIVE_CHROME=1")
    def test_phone_reader_can_follow_a_statement_to_its_source(self):
        browser = pdf.Browser(30)
        self.addCleanup(browser.close)
        browser.call("Emulation.setDeviceMetricsOverride",
                     {"width": 320, "height": 700, "deviceScaleFactor": 1, "mobile": True}, session=True)
        browser.call("Page.navigate", {"url": (self.out / "print.html").as_uri() + "#doc-rules"}, session=True)
        browser.wait_event("Page.loadEventFired")
        result = browser.call("Runtime.evaluate", {"expression": """(() => {
            document.querySelector('#doc-rules a[href="#C-001"]').click();
            return [location.hash, document.querySelector(':target').innerText];
        })()""", "returnByValue": True}, session=True)
        anchor, content = result["result"]["value"]
        self.assertEqual(anchor, "#C-001")
        self.assertIn("Orders above the credit limit must be refused", content)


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

    def test_client_documents_agree_on_document_identity_and_leave_out_answer_requests(self):
        data = json.loads((self.out / "ledger.json").read_text())
        data["meta"]["title"] = "Order intake"
        data["gaps"].append(dict(id="G-002", question="Internal review?", why="Team follow-up", audience="team"))
        fixture.write(self.out / "ledger.json", data)
        quiet(ledger.render, self.out)
        for filename in ("slides.html", "print.html", "report.html"):
            page = (self.out / filename).read_text()
            self.assertIn("<h1>Order intake</h1>", page)
            self.assertIn("<dt>Classification</dt><dd>Confidential</dd>", page)
            self.assertIn("<dt>Generated on</dt>", page)
            self.assertNotIn("<dt>Issued</dt>", page)
            self.assertNotIn('href="print.html#review-sheet"', page)
        deck = (self.out / "slides.html").read_text()
        self.assertNotIn("Internal review?", deck)

    def test_deck_covers_screens_and_features_without_database_or_ids(self):
        deck = (self.out / "slides.html").read_text(encoding="utf-8")
        self.assertNotIn("<script", deck)
        self.assertIn("@page{size:338.67mm 190.5mm", deck)
        self.assertEqual(deck.count('<section class="slide'), 6)
        for text in ("<h1>the shop</h1>", "<dd>Example Client</dd>", "<h2>What the system is for</h2>",
                     "<li>The shop takes orders within a credit limit.</li>", 'aria-label="Context diagram"',
                     "<td>Place an order", "<h2>How the screens connect</h2>", "<h2>Order form</h2>",
                     "<td>Place order</td>", "<h2>Business rules: Credit limit</h2>"):
            self.assertIn(text, deck)
        self.assertIn('<span class="chip unrecorded">observed in the code</span>', deck)
        self.assertNotRegex(deck, r"\[?[CDG]-\d{3}\??\]?")
        self.assertNotIn("er.svg", deck)
        self.assertNotIn("INTEGER", deck)
        self.assertIn('<span class="mark">Confidential</span>', deck)

    def test_business_rules_are_readable_without_opening_the_specification(self):
        deck = (self.out / "slides.html").read_text()
        # the rules slide is titled by the section of the rules document that holds them
        rules = deck.split("<h2>Business rules: Credit limit</h2>")[1].split("</section>")[0]
        self.assertIn("An order above the credit limit is refused.", rules)
        self.assertIn('The limit defaults to 500 and is set by CREDIT_LIMIT.'
                      '<span class="chip unrecorded">observed in the code</span>', rules)
        self.assertNotIn("Points to confirm", deck)
        self.assertNotIn("Which currency is the limit in?", deck)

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
        self.assertEqual(record["pages"], 6)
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
        self.assertEqual(self.printed(change)["pages"], 6)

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

    def test_report_keeps_every_implemented_statement_with_its_source(self):
        page = (self.out / "report.html").read_text(encoding="utf-8")
        appendix = page.split('<section class="doc" id="evidence">')[1]
        self.assertIn('<b>40</b> implemented only', page)
        for i in range(101, 137):
            self.assertIn(f'id="C-{i}"', appendix)
        self.assertNotIn('class="todo"', page)

    def test_deck_paginates_all_business_rules_with_their_evidence_qualifications(self):
        deck = (self.out / "slides.html").read_text()
        self.assertGreater(deck.count("<h2>Business rules"), 1)
        for n in range(1, 37):
            self.assertEqual(deck.count(f"Synthetic statement {n} read only from the code (test data)."), 1)
        self.assertNotIn("need confirmation", deck)

    def test_client_edition_keeps_every_statement_and_source(self):
        page = (self.out / "print.html").read_text(encoding="utf-8")
        rules = page.split('id="doc-rules">', 1)[1].split("</section>", 1)[0]
        evidence = page.split('id="evidence">', 1)[1].split("</section>", 1)[0]
        for number in range(1, 37):
            self.assertIn(f"Synthetic statement {number} read only from the code", rules)
            self.assertIn(f'id="C-{100 + number}"', evidence)
        self.assertEqual(evidence.count('class="entry"'), 41)
        self.assertNotIn("contenteditable", page)
