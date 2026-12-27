"""Real Chrome checks of the generated readers, with optional review artifacts.

Run with REVERSE_DOCUMENT_LIVE_CHROME=1 and CHROME pointing to Chrome/Chromium.
RD_UI_ARTIFACT_DIR optionally retains viewport screenshots, observations, HTML
fixtures and printed PDFs. Order fixtures are synthetic test data. The actual
fixture is sourced from a pinned revision of this repository; its sources are
checked before generation. Neither fixture represents a customer's application.
The production readers remain script-free. CDP is only the test driver.
"""
import base64
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import unittest
import zlib

import fixture
import labels
import ledger
import pdf
from gitio import Repo
from reader_actual import BASE_REVISION, make_actual
from reader_changes import make_changes


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def synthetic_png(width, height):
    """A striped image of known dimensions; deliberately not a fake screen capture."""
    def chunk(kind, data):
        return (struct.pack("!I", len(data)) + kind + data
                + struct.pack("!I", zlib.crc32(kind + data) & 0xffffffff))
    rows = []
    for y in range(height):
        color = (56, 68, 117) if y < height // 4 else (224, 230, 241)
        rows.append(b"\0" + bytes(color) * width)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack("!2I5B", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


SCRIPT = """# Synthetic reader test data

## Order intake

The form places an order [C-005?].

- An order above the credit limit is refused [C-001].
- The configured limit defaults to 500 [C-003?].

## Two artificial images

Both striped images are synthetic layout assets, not application captures [C-005?].

![Portrait synthetic layout asset](screens/portrait.png) ![Landscape synthetic layout asset](screens/landscape.png) [C-005?]

## The image and its explanation

- The form places an order [C-005?].
- An order above the credit limit is refused [C-001].
- The configured limit defaults to 500 [C-003?].

![Synthetic portrait layout asset](screens/portrait.png) [C-005?]

## Conditions with long descriptions

| Condition when the customer submits an order | Recorded result and limitations |
| --- | --- |
| The total is above the configured customer credit limit at the time of submission | The order is refused [C-001]. |
| The operator has not configured a different limit through `CREDIT_LIMIT` | The limit defaults to 500 [C-003?]. |
| The currency in which the configured limit is expressed | The currency has not been recorded [G-001]. |

## Screen transitions

The form places an order [C-005?].

![Screen transition diagram](diagrams/screens.svg)

## The recorded rule

An order above the credit limit is refused [C-001].

## The configuration

The default is read by `const LIMIT = Number(process.env.CREDIT_LIMIT || 500)` [C-003?].

## The refusal result

The interface returns `422 over_limit` when an order is refused [C-002?].

## The remaining limitation

The currency of the limit has not been recorded [G-001].
"""


# Ignore an intentional local scroll region when assessing clipping by its
# outer slide. Its content is checked separately through keyboard scrolling.
LAYOUT = r"""(() => {
    const clipped = [];
    for (const el of document.querySelectorAll('.slide h1, .slide h2, .slide h3, .slide p, .slide li, .slide td, .slide th, .slide figcaption, .slide dt, .slide dd')) {
        if (!el.getClientRects().length || !el.textContent.trim()) continue;
        const range = document.createRange(); range.selectNodeContents(el);
        const rect = range.getBoundingClientRect();
        let localX = false, localY = false;
        for (let parent = el.parentElement; parent; parent = parent.parentElement) {
            const css = getComputedStyle(parent), box = parent.getBoundingClientRect();
            localX ||= /auto|scroll/.test(css.overflowX) && parent.scrollWidth > parent.clientWidth + 2;
            localY ||= /auto|scroll/.test(css.overflowY) && parent.scrollHeight > parent.clientHeight + 2;
            const x = !localX && /hidden|clip/.test(css.overflowX) && (rect.left < box.left - 2 || rect.right > box.right + 2);
            const y = !localY && /hidden|clip/.test(css.overflowY) && (rect.top < box.top - 2 || rect.bottom > box.bottom + 2);
            if (x || y) { clipped.push({text: el.textContent.trim().slice(0, 120), parent: parent.className, x, y}); break; }
        }
    }
    return {
        viewport: innerWidth, pageWidth: document.documentElement.scrollWidth,
        lang: document.documentElement.lang, hash: location.hash,
        brokenImages: [...document.images].filter(i => !i.complete || !i.naturalWidth).map(i => i.alt),
        scripts: document.scripts.length,
        networkResources: performance.getEntriesByType('resource').filter(r => /^https?:/.test(r.name)).map(r => r.name),
        clipped,
        images: [...document.images].map(i => ({alt: i.alt, width: i.clientWidth, height: i.clientHeight,
            naturalWidth: i.naturalWidth, naturalHeight: i.naturalHeight})),
        regions: [...document.querySelectorAll('[role="region"]')].map(e => ({label: e.getAttribute('aria-label'),
            tabIndex: e.tabIndex, width: e.clientWidth, scrollWidth: e.scrollWidth}))
    };
})()"""


@unittest.skipUnless(os.environ.get("REVERSE_DOCUMENT_LIVE_CHROME") == "1",
                     "set REVERSE_DOCUMENT_LIVE_CHROME=1")
class ReaderBrowser(unittest.TestCase):
    # For tests/run.py: each test may build the fixtures again in its own process.
    # Retained artifacts share one directory, so those runs keep one process.
    SPLIT = not os.environ.get("RD_UI_ARTIFACT_DIR")

    @classmethod
    def setUpClass(cls):
        cls.tmp = fixture.tmpdir()
        cls.addClassCleanup(cls.tmp.cleanup)
        base = Path(cls.tmp.name)
        root, sha = fixture.make_repo(base)
        cls.outputs = {}
        cls.artifacts = Path(os.environ["RD_UI_ARTIFACT_DIR"]) if os.environ.get("RD_UI_ARTIFACT_DIR") else None
        for name, lang in (("en", "en"), ("ja", "ja"), ("stress", "ja"),
                           ("script-en", "en"), ("script-ja", "ja"),
                           ("empty-en", "en"), ("empty-ja", "ja"), ("missing", "en")):
            out = fixture.make_out(base / name, root, sha)
            data = fixture.ledger(root, sha)
            data = fixture.with_many(data, out, n=72) if name == "stress" else fixture.with_more(data)
            data["meta"].update(lang=lang, title="Synthetic reader fixture" if lang == "en" else "合成テストデータ：仕様と根拠の確認",
                                scope="Synthetic test data: order intake, not a production specification",
                                prepared_for="Synthetic fixture review", issued="2026-12-01")
            if name.startswith("script"):
                data["screens"][0]["image"] = "screens/portrait.png"
                data["screens"].append({**copy.deepcopy(data["screens"][0]), "id": "V-002",
                                        "name": "Synthetic landscape image", "image": "screens/landscape.png"})
                (out / "screens").mkdir()
                (out / "screens" / "portrait.png").write_bytes(synthetic_png(240, 420))
                (out / "screens" / "landscape.png").write_bytes(synthetic_png(480, 270))
                fixture.write(out / "deck.md", SCRIPT)
            elif name.startswith("empty"):
                data = {"meta": data["meta"], "inventory": [], "sources": [], "claims": [], "conflicts": [], "gaps": []}
                data["meta"]["documents"] = ["rules"]
                data["meta"]["inventory_paths"] = ["README.md"]
                data["meta"]["not_applicable"] = {d: "Synthetic empty state" for d in ledger.DOCS if d != "rules"}
                fixture.write(out / "spec" / "rules.md", "# Empty synthetic fixture\n\n<!-- context -->\nNo statements are available in this test fixture.\n")
                (out / "spec" / "interfaces.md").unlink()
            elif name == "missing":
                data["screens"][0]["image"] = "screens/unavailable.png"
            fixture.write(out / "ledger.json", data)
            quiet(ledger.render, out)
            problems, _ = ledger.check(out)
            expected = ["V-001: image screens/unavailable.png does not exist"] if name == "missing" else []
            if problems != expected:
                raise AssertionError(f"{name}: {problems}")
            cls.outputs[name] = out
        # This is a historical source corpus, not a claim about today's HEAD.
        # Keep it stable on main pushes too, where no PR base is provided.
        reference = os.environ.get("RD_UI_ACTUAL_REVISION") or BASE_REVISION
        actual = make_actual(base / "actual" / "out", fixture.REPO, reference)
        quiet(ledger.render, actual)
        problems, _ = ledger.check(actual)
        if problems:
            raise AssertionError(f"actual repository fixture: {problems}")
        cls.outputs["actual"] = actual
        changes = make_changes(base / "change" / "out", base / "change-source")
        quiet(ledger.render, changes)
        problems, _ = ledger.check(changes)
        if problems:
            raise AssertionError(f"change fixture: {problems}")
        cls.outputs["change"] = changes
        cls.before = {}
        reference = os.environ.get("RD_UI_BASE_REVISION")
        if reference:
            recorded = Repo(fixture.REPO, reference)
            generator = base / "baseline-generator"
            for name in recorded.paths():
                if name.startswith("skills/reverse-document/scripts/") and name.endswith(".py"):
                    fixture.write(generator / name, recorded.file(name))
            command = generator / "skills/reverse-document/scripts/ledger.py"
            for name in ("en", "ja", "stress", "script-en", "script-ja", "actual"):
                out = base / "before" / name
                shutil.copytree(cls.outputs[name], out)
                validation = ("import json,sys;sys.path.insert(0,sys.argv[1]);import ledger;"
                              "problems,counts=ledger.check(sys.argv[2]);print(json.dumps(problems));"
                              "sys.exit(bool(problems))")
                # These are intermediate HTML comparison fixtures. The CLI's
                # handoff gate also requires printed PDFs, which are exercised
                # separately by the live print tests below.
                for action, args in (("render", [sys.executable, str(command), "render", str(out)]),
                                     ("check inputs and generated HTML", [sys.executable, "-c", validation,
                                                                          str(command.parent), str(out)])):
                    result = subprocess.run(args, text=True, capture_output=True, timeout=60)
                    if result.returncode:
                        raise AssertionError(f"baseline {name} {action}: {result.stdout}{result.stderr}")
                cls.before[name] = out
        if cls.artifacts:
            cls.artifacts.mkdir(parents=True, exist_ok=True)
            (cls.artifacts / "README.txt").write_text(
                "Order fixtures are synthetic test data, not production observations.\n"
                "The actual fixture is a source-checked description of this repository at a pinned revision.\n"
                "PNG files are viewport screenshots from real Chrome.\n"
                "JSON files record measured layout and the test conditions.\n"
                "The 640px case represents the effective CSS viewport of a 1280px desktop at 200%; "
                "it is not browser-toolbar zoom or a screen-reader test.\n", encoding="utf-8")
            for name, out in cls.outputs.items():
                shutil.copytree(out, cls.artifacts / "fixtures" / name, dirs_exist_ok=True)
            for name, out in cls.before.items():
                shutil.copytree(out, cls.artifacts / "before" / name, dirs_exist_ok=True)

    def setUp(self):
        self.observations = []
        self.destination = self.artifacts / self._testMethodName if self.artifacts else None
        if self.destination:
            self.destination.mkdir(parents=True, exist_ok=True)
        try:
            self.browser = pdf.Browser(30)
        except Exception as exc:
            if self.destination:
                fixture.write(self.destination / "startup-error.json", {"error": str(exc), "live_browser_started": False})
            raise
        self.addCleanup(self.browser.close)
        self.browser.call("DOM.enable", {}, session=True)
        self.browser.call("CSS.enable", {}, session=True)
        self.viewport(1440)

    def tearDown(self):
        self.capture("final")

    def evaluate(self, expression):
        result = self.browser.call("Runtime.evaluate", {"expression": expression, "returnByValue": True,
                                                        "awaitPromise": True}, session=True)
        self.assertNotIn("exceptionDetails", result, result.get("exceptionDetails"))
        return result.get("result", {}).get("value")

    def ready(self):
        self.evaluate("document.fonts.ready.then(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)))))")

    def rendered_fonts(self, selector):
        root = self.browser.call("DOM.getDocument", {}, session=True)["root"]["nodeId"]
        node = self.browser.call("DOM.querySelector", {"nodeId": root, "selector": selector}, session=True)["nodeId"]
        self.assertTrue(node, selector)
        return self.browser.call("CSS.getPlatformFontsForNode", {"nodeId": node}, session=True)["fonts"]

    def viewport(self, width, height=900):
        self.width = width
        self.browser.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height,
                           "deviceScaleFactor": 1, "mobile": width <= 500}, session=True)
        self.browser.call("Emulation.setTouchEmulationEnabled", {"enabled": width <= 500}, session=True)

    def open(self, name, filename="report.html", fragment=""):
        self.browser.events.clear()
        result = self.browser.call("Page.navigate", {"url": (self.outputs[name] / filename).as_uri() + fragment}, session=True)
        self.assertNotIn("errorText", result)
        if result.get("loaderId"):
            self.browser.wait_event("Page.loadEventFired")
        else:
            # Removing a fragment may be a same-document navigation. Reload to
            # give each scenario a fresh tab order rather than retained focus.
            self.browser.events.clear()
            self.browser.call("Page.reload", {}, session=True)
            self.browser.wait_event("Page.loadEventFired")
        self.ready()

    def capture(self, name, observations=None):
        details = {"name": name, "synthetic_test_data": self.evaluate("!location.pathname.split('/').includes('actual')"), "browser": self.browser.version,
                   "page": self.evaluate("({path:location.pathname.split('/').slice(-3).join('/'),hash:location.hash,width:innerWidth,height:innerHeight,focus:document.activeElement?.outerHTML.slice(0,300)})")}
        if observations is not None:
            details["observations"] = observations
        self.observations.append(details)
        if self.destination:
            result = self.browser.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False}, session=True)
            (self.destination / f"{name}.png").write_bytes(base64.b64decode(result["data"]))
            fixture.write(self.destination / "observations.json", self.observations)

    def click(self, selector, new_page=False):
        target = self.evaluate("""(() => {
            const el=document.querySelector(%s); if (!el) return null;
            el.scrollIntoView({block:'center',inline:'nearest'});
            const r=el.getBoundingClientRect(), x=r.left+r.width/2, y=r.top+r.height/2;
            const hit=document.elementFromPoint(x,y);
            return {x,y,visible:r.width>0&&r.height>0,hit:hit===el||el.contains(hit)};
        })()""" % json.dumps(selector))
        self.assertIsNotNone(target, selector)
        self.assertTrue(target["visible"] and target["hit"], (selector, target))
        if new_page:
            self.browser.events.clear()
        if self.width <= 500:
            self.browser.call("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [
                {"x": target["x"], "y": target["y"]}]}, session=True)
            self.browser.call("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []}, session=True)
        else:
            for kind in ("mousePressed", "mouseReleased"):
                self.browser.call("Input.dispatchMouseEvent", {"type": kind, "x": target["x"], "y": target["y"],
                                   "button": "left", "clickCount": 1}, session=True)
        if new_page:
            self.browser.wait_event("Page.loadEventFired")
        self.ready()

    def key(self, key):
        code = {"Tab": 9, "Enter": 13, "ArrowRight": 39, "ArrowLeft": 37, "Escape": 27}[key]
        for kind in ("keyDown", "keyUp"):
            params = {"type": kind, "key": key, "code": key, "windowsVirtualKeyCode": code,
                      "nativeVirtualKeyCode": code}
            if key == "Enter" and kind == "keyDown":
                params.update(text="\r", unmodifiedText="\r")
            self.browser.call("Input.dispatchKeyEvent", params, session=True)
        self.ready()

    def tab_to(self, selector, limit=70):
        for _ in range(limit):
            if self.evaluate("document.activeElement.matches(%s)" % json.dumps(selector)):
                return
            self.key("Tab")
        self.fail(f"Keyboard focus did not reach {selector}")

    def layout(self, name, no_clip=False):
        result = self.evaluate(LAYOUT)
        self.capture(name, result)
        self.assertLessEqual(result["pageWidth"], result["viewport"] + 1, result)
        self.assertEqual(result["brokenImages"], [], result)
        self.assertEqual(result["scripts"], 0)
        self.assertEqual(result["networkResources"], [])
        if no_clip:
            self.assertEqual(result["clipped"], [], result["clipped"])
        return result

    def test_keyboard_reader_reaches_a_source_and_returns_to_the_exact_citation(self):
        for language in ("en", "ja"):
            with self.subTest(language=language):
                self.viewport(390)
                self.open(language)
                self.key("Tab")
                self.assertTrue(self.evaluate("document.activeElement.matches('a.skip')"))
                self.capture(f"{language}-skip-link")
                self.key("Enter")
                self.assertTrue(self.evaluate("location.hash.startsWith('#doc-')"))
                self.open(language)
                self.tab_to('.shortcuts a[href="#report-index"]')
                self.key("Enter")
                self.assertTrue(self.evaluate("document.querySelector('#report-index').getClientRects().length>0"))
                self.capture(f"{language}-mobile-contents")
                self.tab_to('#report-index a[href="#doc-rules"]')
                self.key("Enter")
                self.assertEqual(self.evaluate("location.hash"), "#doc-rules")
                self.tab_to('#doc-rules a[href="#C-001"]')
                self.key("Enter")
                self.assertEqual(self.evaluate("location.hash"), "#C-001")
                self.assertIn("Orders above the credit limit must be refused", self.evaluate("document.querySelector(':target').innerText"))
                self.capture(f"{language}-source")
                self.tab_to('#C-001 .cited a[href="#cite-rules-C-001-1"]')
                self.key("Enter")
                self.assertEqual(self.evaluate("location.hash"), "#cite-rules-C-001-1")
                focus = self.evaluate("({id:document.activeElement.id,visible:document.activeElement.matches(':focus-visible'),top:document.activeElement.getBoundingClientRect().top,bottom:document.activeElement.getBoundingClientRect().bottom,height:innerHeight})")
                self.capture(f"{language}-returned-citation", focus)
                self.assertEqual(focus["id"], "cite-rules-C-001-1")
                self.assertTrue(focus["visible"])
                self.assertGreaterEqual(focus["top"], 0)
                self.assertLessEqual(focus["bottom"], focus["height"])
                history = self.browser.call("Page.getNavigationHistory", session=True)
                current = history["currentIndex"]
                self.browser.call("Page.navigateToHistoryEntry", {"entryId": history["entries"][current - 1]["id"]}, session=True)
                self.ready()
                self.assertEqual(self.evaluate("location.hash"), "#C-001")
                self.browser.call("Page.navigateToHistoryEntry", {"entryId": history["entries"][current]["id"]}, session=True)
                self.ready()
                self.assertEqual(self.evaluate("location.hash"), "#cite-rules-C-001-1")

    def test_edition_links_work_at_small_medium_and_large_widths(self):
        for language in ("en", "ja"):
            for width in (320, 390, 540, 541, 768, 860, 861, 1024, 1440):
                with self.subTest(language=language, width=width):
                    self.viewport(width)
                    self.open(language)
                    self.layout(f"{language}-{width}-report")
                    self.click('.edition-switch a[href="slides.html"]', new_page=True)
                    self.assertTrue(self.evaluate("location.pathname.endsWith('/slides.html')"))
                    self.layout(f"{language}-{width}-slides")
                    self.click('.edition-switch a[href="print.html"]', new_page=True)
                    self.assertTrue(self.evaluate("location.pathname.endsWith('/print.html')"))
                    self.layout(f"{language}-{width}-print")
                    self.click('.edition-switch a[href="report.html"]', new_page=True)
                    self.assertTrue(self.evaluate("location.pathname.endsWith('/report.html')"))
                    self.assertEqual(self.evaluate("document.documentElement.lang"), language)

    def test_long_evidence_reflows_and_local_regions_can_be_scrolled_by_keyboard(self):
        for width in (390, 768, 1024, 1440, 640):
            with self.subTest(width=width):
                self.viewport(width, 800 if width != 640 else 400)
                self.open("stress", fragment="#doc-rules")
                self.assertEqual(self.evaluate("document.querySelectorAll('#evidence .entry').length"), 77)
                self.layout(f"stress-{width}-rules")
                self.click('#doc-rules .chapter-outline summary')
                self.assertTrue(self.evaluate("document.querySelector('#doc-rules .chapter-outline').open"))
                self.click('#doc-rules .chapter-outline a[href*="-2"]')
                self.assertIn("Synthetic statements", self.evaluate("document.querySelector(':target').textContent"))
                self.layout(f"stress-{width}-chapter")
        self.viewport(390)
        self.open("en", fragment="#doc-database")
        region = self.evaluate("""(() => {
            const e=[...document.querySelectorAll('#doc-database figure[role="region"]')].find(e=>e.scrollWidth>e.clientWidth+2);
            if(!e)return null;e.scrollIntoView({block:'center'});e.focus();
            return {label:e.getAttribute('aria-label'),tabIndex:e.tabIndex,left:e.scrollLeft};
        })()""")
        self.assertIsNotNone(region)
        self.assertTrue(region["label"])
        self.assertEqual(region["tabIndex"], 0)
        for _ in range(8):
            self.key("ArrowRight")
        left = self.evaluate("document.activeElement.scrollLeft")
        self.capture("keyboard-diagram-scroll", {"before": region["left"], "after": left})
        self.assertGreater(left, region["left"])
        self.open("script-en", "slides.html")
        region = self.evaluate("""(() => {
            const e=[...document.querySelectorAll('.told .table[role="region"]')].find(e=>e.scrollWidth>e.clientWidth+20);
            if(!e)return null;e.scrollIntoView({block:'center'});e.focus();
            return {label:e.getAttribute('aria-label'),tabIndex:e.tabIndex,left:e.scrollLeft};
        })()""")
        self.assertIsNotNone(region)
        self.assertTrue(region["label"])
        self.assertEqual(region["tabIndex"], 0)
        for _ in range(8):
            self.key("ArrowRight")
        left = self.evaluate("document.activeElement.scrollLeft")
        self.capture("keyboard-table-scroll", {"before": region["left"], "after": left})
        self.assertGreater(left, region["left"] + 20)

    def test_scripted_slides_keep_text_and_images_at_every_reader_width(self):
        for language in ("en", "ja"):
            for width in (390, 768, 1024, 1440):
                with self.subTest(language=language, width=width):
                    self.viewport(width)
                    self.open(f"script-{language}", "slides.html")
                    self.click('#slide-1 .deck-tools a[href="#deck-contents"]')
                    self.assertEqual(self.evaluate("location.hash"), "#deck-contents")
                    self.assertEqual(self.evaluate("document.activeElement.id"), "deck-contents")
                    self.layout(f"{language}-{width}-slide-index", no_clip=True)
                    self.click('#deck-contents a[href="#slide-2"]')
                    self.assertEqual(self.evaluate("document.activeElement.id"), "slide-2")
                    result = self.layout(f"{language}-{width}-script-agenda", no_clip=True)
                    self.assertGreaterEqual(len(result["images"]), 4)
                    for img in result["images"]:
                        self.assertGreater(img["width"], 0)
                        self.assertGreater(img["height"], 0)
                        self.assertAlmostEqual(img["width"] / img["height"], img["naturalWidth"] / img["naturalHeight"], delta=.03)
                    self.click('#slide-2 .deck-tools a[href="#slide-3"]')
                    self.assertEqual(self.evaluate("location.hash"), "#slide-3")
                    self.assertEqual(self.evaluate("document.activeElement.id"), "slide-3")
                    self.layout(f"{language}-{width}-slide-next", no_clip=True)
                    self.tab_to('#slide-3 .deck-tools a[href="#slide-2"]')
                    self.key("Enter")
                    self.assertEqual(self.evaluate("location.hash"), "#slide-2")
                    self.assertEqual(self.evaluate("document.activeElement.id"), "slide-2")
                    self.layout(f"{language}-{width}-slide-previous", no_clip=True)
                    for heading, suffix in (("Two artificial images", "images"), ("Conditions with long descriptions", "table")):
                        current = self.evaluate("document.querySelector(':target').id")
                        target = self.evaluate("[...document.querySelectorAll('.slide h2')].find(e=>e.textContent===%s).closest('.deck-page').id" % json.dumps(heading))
                        self.click(f'#{current} .deck-tools a[href="#deck-contents"]')
                        self.click(f'#deck-contents a[href="#{target}"]')
                        self.assertEqual(self.evaluate("location.hash"), "#" + target)
                        self.assertEqual(self.evaluate("document.activeElement.id"), target)
                        self.layout(f"{language}-{width}-script-{suffix}", no_clip=True)
                    self.assertGreaterEqual(self.evaluate("Math.min(...[...document.querySelectorAll('.told td')].map(e=>parseFloat(getComputedStyle(e).fontSize)))"), 14)

    def test_empty_and_missing_image_states_remain_understandable(self):
        self.viewport(390)
        for language in ("en", "ja"):
            self.open(f"empty-{language}", fragment="#evidence")
            self.assertIn(labels.TEXT[language]["no_claims"], self.evaluate("document.body.innerText"))
            self.assertEqual(self.evaluate("document.querySelectorAll('#evidence .entry').length"), 0)
            self.layout(f"{language}-empty")
            self.click('.edition-switch a[href="slides.html"]', new_page=True)
            self.assertIn(labels.TEXT[language]["deck_no_behavior"], self.evaluate("document.body.innerText"))
            self.layout(f"{language}-empty-slides")
        self.open("missing", fragment="#doc-screens")
        text = self.evaluate("document.querySelector('#doc-screens').innerText")
        self.assertIn(labels.TEXT["en"]["missing_figure"], text)
        self.assertIn(labels.TEXT["en"]["missing_figure_help"], text)
        self.assertIn("Place order", text)
        self.evaluate("document.querySelector('#doc-screens .unavailable').scrollIntoView({block:'center'})")
        self.layout("missing-image")

    def test_reading_help_and_review_links_work_with_the_keyboard(self):
        self.viewport(390)
        self.open("ja")
        self.tab_to('.reader-help summary')
        self.key("Enter")
        self.assertTrue(self.evaluate("document.querySelector('.reader-help').open"))
        self.assertEqual(self.evaluate("document.querySelectorAll('.reading-key li').length"), 4)
        self.capture("ja-reading-guide")
        self.key("Enter")
        self.assertFalse(self.evaluate("document.querySelector('.reader-help').open"))
        self.key("Enter")
        self.tab_to('.reader-help a[href="#summary"]')
        self.key("Enter")
        self.assertEqual(self.evaluate("location.hash"), "#summary")
        self.layout("ja-notation")
        self.click('.reader-actions a[href="#open-questions"]')
        self.assertEqual(self.evaluate("location.hash"), "#open-questions")
        self.capture("ja-review")
        self.click('#G-001 .cited a[href="#cite-rules-G-001-1"]')
        self.assertEqual(self.evaluate("location.hash"), "#cite-rules-G-001-1")
        self.key("Enter")
        self.assertEqual(self.evaluate("location.hash"), "#G-001")
        self.capture("ja-gap-return")

    def test_change_report_opens_changes_and_preserves_the_return_on_reload(self):
        self.viewport(390)
        self.open("change")
        self.key("Tab")
        self.assertTrue(self.evaluate("document.activeElement.matches('a.skip')"))
        self.key("Enter")
        self.assertEqual(self.evaluate("location.hash"), "#delta")
        self.open("change")
        self.click('.reader-actions a.primary')
        self.assertEqual(self.evaluate("location.hash"), "#delta")
        text = self.evaluate("document.querySelector('#delta').innerText")
        self.assertIn("500", text)
        self.assertIn("1000", text)
        self.assertIn(labels.TEXT["ja"]["before"], text)
        self.assertIn(labels.TEXT["ja"]["this_version"], text)
        self.layout("ja-changes")
        self.click('#delta a.tag[href="#C-003"]')
        self.assertEqual(self.evaluate("location.hash"), "#C-003")
        self.capture("ja-change-evidence")
        self.click('#C-003 .cited a[href="#cite-delta-C-003-1"]')
        self.assertEqual(self.evaluate("location.hash"), "#cite-delta-C-003-1")
        self.browser.events.clear()
        self.browser.call("Page.reload", {}, session=True)
        self.browser.wait_event("Page.loadEventFired")
        self.ready()
        position = self.evaluate("""(() => {const e=document.querySelector(':target'),r=e.getBoundingClientRect();
            return {hash:location.hash,top:r.top,bottom:r.bottom,height:innerHeight};})()""")
        self.capture("ja-change-reloaded", position)
        self.assertEqual(position["hash"], "#cite-delta-C-003-1")
        self.assertGreaterEqual(position["top"], 0)
        self.assertLessEqual(position["bottom"], position["height"])

    def test_colors_and_reduced_motion_keep_labels_and_keyboard_focus_visible(self):
        for theme in ("light", "dark"):
            self.browser.call("Emulation.setEmulatedMedia", {"media": "screen", "features": [
                {"name": "prefers-color-scheme", "value": theme},
                {"name": "prefers-reduced-motion", "value": "reduce"}]}, session=True)
            for language in ("en", "ja"):
                self.viewport(390)
                self.open(language)
                self.assertTrue(self.evaluate(f"matchMedia('(prefers-color-scheme:{theme})').matches && matchMedia('(prefers-reduced-motion:reduce)').matches"))
                self.key("Tab")
                focus = self.evaluate("""(() => {const e=document.activeElement,r=e.getBoundingClientRect(),s=getComputedStyle(e);
                    return {visible:e.matches(':focus-visible'),top:r.top,bottom:r.bottom,width:r.width,
                    color:s.color,background:s.backgroundColor,outline:s.outlineStyle,animations:document.getAnimations().length};})()""")
                self.capture(f"{language}-{theme}-keyboard", focus)
                self.assertTrue(focus["visible"])
                self.assertGreater(focus["width"], 0)
                self.assertGreaterEqual(focus["top"], 0)
                self.assertEqual(focus["animations"], 0)
                contrast = self.evaluate(r"""(() => {
                    const rgba = text => {const c=(text.match(/[\d.]+/g)||[]).map(Number);return c.length===3?[...c,1]:c;};
                    const over = (a,b) => a.slice(0,3).map((v,i)=>v*a[3]+b[i]*(1-a[3]));
                    const light = c => c.map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;})
                        .reduce((n,v,i)=>n+v*[.2126,.7152,.0722][i],0);
                    return [...document.querySelectorAll('h1, .edition-switch a, .reader-actions a, .reader-help summary, .tag, .entry p, .entry .quote, .reading-key li')]
                        .filter(e=>e.getClientRects().length).map(e=>{
                            const css=getComputedStyle(e), colors=[];
                            for(let p=e;p;p=p.parentElement)colors.push(rgba(getComputedStyle(p).backgroundColor));
                            const background=colors.reverse().reduce((b,a)=>over(a,b),[255,255,255]);
                            const foreground=over(rgba(css.color),background), a=light(foreground), b=light(background);
                            const large=parseFloat(css.fontSize)>=24 || parseFloat(css.fontSize)>=18.66 && parseFloat(css.fontWeight)>=700;
                            return {text:e.textContent.trim().slice(0,100),ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05),
                                required:large?3:4.5,foreground,background};
                        });
                })()""")
                self.capture(f"{language}-{theme}-contrast", contrast)
                self.assertTrue(contrast)
                self.assertEqual([c for c in contrast if c["ratio"] + .01 < c["required"]], [])
                self.layout(f"{language}-{theme}")
        for filename in ("print.html", "slides.html"):
            self.open("en", filename)
            self.assertEqual(self.evaluate("document.documentElement.dataset.theme"), "light")
            self.layout(f"dark-preference-{filename.replace('.', '-')}")

    def test_printed_documents_are_gated_and_retained_for_page_review(self):
        for language in ("en", "ja"):
            for target in ("specification.pdf", "slides.pdf"):
                with self.subTest(language=language, target=target):
                    path, record = pdf.make_pdf(self.outputs[language], timeout=60, target=target)
                    self.assertTrue(path.read_bytes().startswith(b"%PDF"))
                    self.assertGreater(record["pages"], 1)
                    self.assertEqual(ledger.check(self.outputs[language])[0], [])
                    self.observations.append({"language": language, "target": target, "record": record})
                    if self.destination:
                        shutil.copy2(path, self.destination / f"{language}-{target}")
                        fixture.write(self.destination / "observations.json", self.observations)

    def test_actual_repository_specification_can_be_read_traced_and_printed(self):
        for width in (390, 1440):
            with self.subTest(width=width):
                self.viewport(width)
                self.open("actual")
                self.layout(f"actual-{width}-report")
                fonts = self.rendered_fonts('.masthead h1')
                self.capture(f"actual-{width}-fonts", fonts)
                self.assertTrue(fonts)
                if required := os.environ.get("RD_UI_JAPANESE_FONT"):
                    self.assertTrue(any(f["familyName"] == required and f["glyphCount"] > 0 for f in fonts), fonts)
                self.click('.record-limits-link a')
                self.assertEqual(self.evaluate("location.hash"), "#record-limits")
                self.assertEqual(self.evaluate("document.querySelectorAll('#record-limits li').length"), 3)
                self.layout(f"actual-{width}-limits")
                self.click('.reader-actions a.primary')
                self.assertEqual(self.evaluate("location.hash"), "#doc-overview")
                self.click('#doc-overview a.tag[href="#C-001"]')
                self.assertEqual(self.evaluate("location.hash"), "#C-001")
                self.assertTrue(self.evaluate("document.querySelector('#C-001 .quote').textContent.length>20"))
                self.capture(f"actual-{width}-source")
                self.click('#C-001 .cited a')
                self.assertTrue(self.evaluate("location.hash.startsWith('#cite-')"))
                self.capture(f"actual-{width}-returned")
                self.click('.edition-switch a[href="slides.html"]', new_page=True)
                self.layout(f"actual-{width}-slides", no_clip=True)
                self.click('.edition-switch a[href="print.html"]', new_page=True)
                self.layout(f"actual-{width}-print")
        for target in ("specification.pdf", "slides.pdf"):
            path, record = pdf.make_pdf(self.outputs["actual"], timeout=60, target=target)
            self.assertEqual(ledger.check(self.outputs["actual"])[0], [])
            self.observations.append({"synthetic_test_data": False, "target": target, "record": record})
            if self.destination:
                shutil.copy2(path, self.destination / f"actual-{target}")
                fixture.write(self.destination / "observations.json", self.observations)

    def test_visual_comparison_preserves_the_data_and_viewport(self):
        if not self.before:
            self.skipTest("set RD_UI_BASE_REVISION to retain comparison screenshots")
        cases = (("actual", "report.html", 1440, "", None),
                 ("actual", "report.html", 390, "", None),
                 ("actual", "print.html", 390, "", None),
                 ("ja", "report.html", 1440, "", None),
                 ("ja", "report.html", 390, "", None),
                 ("ja", "print.html", 390, "", None),
                 ("en", "report.html", 390, "#C-001", None),
                 ("stress", "report.html", 390, "#doc-rules", None),
                 ("script-en", "slides.html", 390, "", "Two artificial images"),
                 ("script-en", "slides.html", 390, "", "Conditions with long descriptions"))
        for name, filename, width, fragment, heading in cases:
            suffix = (heading or fragment.lstrip("#") or "start").lower().replace(" ", "-")
            for edition, outputs in (("before", self.before), ("after", self.outputs)):
                with self.subTest(edition=edition, page=name, width=width, heading=heading):
                    self.viewport(width)
                    url = (outputs[name] / filename).as_uri() + fragment
                    self.browser.events.clear()
                    self.browser.call("Page.navigate", {"url": url}, session=True)
                    self.browser.wait_event("Page.loadEventFired")
                    self.ready()
                    if heading:
                        self.evaluate("[...document.querySelectorAll('.slide h2')].find(e=>e.textContent===%s).closest('.deck-page').scrollIntoView({block:'start'})" % json.dumps(heading))
                    # Record baseline overflow instead of silently making its
                    # data smaller to get a passing reference screenshot.
                    self.capture(f"{edition}-{name}-{filename[:-5]}-{width}-{suffix}", self.evaluate(LAYOUT))


if __name__ == "__main__":
    unittest.main()
