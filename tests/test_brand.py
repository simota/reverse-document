import contextlib
import io
import json
import unittest
from pathlib import Path

import fixture  # noqa: I001 - puts the scripts on the path first
import brand
import ledger
from gitio import Repo

LOGO = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" fill="#0f8a6c"/></svg>\n'


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*args, **kwargs)


class Extraction(unittest.TestCase):
    def test_sources_of_a_brand(self):
        files = {
            "app/styles/main.scss": "$brand: #1A73E8;\nbody { color: black; }\n",
            "src/theme.css": ":root {\n  --color-accent: #ff6600;\n  --font-sans: 'Inter', sans-serif;\n}\n",
            "tailwind.config.js": "module.exports = { theme: { extend: { colors: { primary: { DEFAULT: '#123456' } } } } }\n",
            "public/manifest.json": '{"name": "Acme Books", "theme_color": "#abcdef"}\n',
            "public/img/logo.png": "png",
            "design/tokens.json": '{\n  "color": {\n    "brand": { "value": "#0a0b0c" },\n    "main": "#0d0e0f"\n  }\n}\n',
            "index.html": '<html><head><meta name="theme-color" content="#102030"><title>Acme</title></head></html>\n',
            "public/logo-mark.svg": LOGO,
        }
        with fixture.tmpdir() as tmp:
            root = Path(tmp) / "r"
            root.mkdir()
            fixture.git(root, "init", "-q")
            for rel, text in files.items():
                fixture.write(root / rel, text)
            fixture.git(root, "add", ".")
            fixture.git(root, "commit", "-q", "-m", "x")
            repo = Repo(root)
            found = brand.scan(repo)
            chosen = brand.choose(found)
            out = Path(tmp) / "out"
            brand.copy_logo(repo, chosen, out)
            copied = (out / "brand" / "logo-mark.svg").read_text()
        self.assertEqual(chosen["primary"], {"value": "#1a73e8", "ref": "app/styles/main.scss:1", "quote": "#1A73E8"})
        self.assertEqual(chosen["accent"]["value"], "#ff6600")
        self.assertEqual(chosen["font"]["quote"], "'Inter'")
        self.assertEqual(chosen["name"]["value"], "Acme Books")
        self.assertEqual(chosen["logo"], {"ref": "public/logo-mark.svg", "path": "brand/logo-mark.svg"})
        self.assertEqual(copied, LOGO)
        roles = {(c["role"], c["value"]) for c in found["colors"]}
        self.assertTrue({("primary", "#123456"), ("theme_color", "#abcdef"), ("theme-color", "#102030"),
                         ("brand", "#0a0b0c"), ("main", "#0d0e0f")} <= roles, roles)

    def test_palette_keeps_text_readable_and_evidence_distinct(self):
        yellow = brand.palette({"primary": {"value": "#f2c200"}})
        self.assertEqual(yellow["accent"], "#f2c200")
        self.assertGreaterEqual(brand.contrast(yellow["accent_text"], "#ffffff"), 4.5)
        self.assertGreaterEqual(brand.contrast(yellow["accent_dark"], "#191c21"), 4.5)
        self.assertTrue(yellow["diagram"] is False)
        self.assertTrue(brand.palette({"primary": {"value": "#d0021b"}})["diagram"] is False)
        self.assertTrue(brand.palette({"primary": {"value": "#0f8a6c"}})["diagram"])
        self.assertEqual(brand.palette(None), {})


class Applied(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.root, sha = fixture.make_repo(self.tmp.name)
        fixture.write(self.root / "public" / "logo.svg", LOGO)
        fixture.write(self.root / "public" / "style.css", ":root {\n  --brand: #0f8a6c;\n}\n")
        fixture.git(self.root, "add", ".")
        fixture.git(self.root, "commit", "-q", "-m", "brand")
        self.out = fixture.make_out(self.tmp.name, self.root, sha)
        sha = fixture.git(self.root, "rev-parse", "HEAD")
        data = fixture.with_more(json.loads((self.out / "ledger.json").read_text(encoding="utf-8")))
        data["meta"]["revision"] = sha
        found = brand.scan(Repo(self.root, sha))
        chosen = brand.choose(found)
        brand.copy_logo(Repo(self.root, sha), chosen, self.out)
        data["meta"]["brand"] = chosen
        fixture.write(self.out / "ledger.json", data)

    def tearDown(self):
        self.tmp.cleanup()

    def problems(self):
        quiet(ledger.render, self.out)
        return ledger.check(self.out)[0]

    def test_pages_and_diagrams_wear_the_brand(self):
        self.assertEqual(self.problems(), [])
        for page in ("report.html", "print.html", "slides.html"):
            text = (self.out / page).read_text(encoding="utf-8")
            self.assertIn("--brand:#0f8a6c", text, page)
            self.assertIn('src="data:image/svg+xml;base64,', text, page)
            self.assertIn("--stated:#2f5bd3", text, page)
        svg = (self.out / "diagrams" / "context.svg").read_text(encoding="utf-8")
        self.assertIn(brand.readable("#0f8a6c", "#ffffff"), svg)

    def test_a_red_brand_stays_out_of_the_diagrams_and_the_next_render_resets(self):
        data = json.loads((self.out / "ledger.json").read_text(encoding="utf-8"))
        data["meta"]["brand"]["primary"]["value"] = "#d0021b"
        fixture.write(self.out / "ledger.json", data)
        quiet(ledger.render, self.out)
        svg = (self.out / "diagrams" / "context.svg").read_text(encoding="utf-8")
        self.assertIn("#2f5bd3", svg)
        self.assertNotIn(brand.readable("#d0021b", "#ffffff"), svg)

    def test_brand_is_checked_like_evidence(self):
        data = json.loads((self.out / "ledger.json").read_text(encoding="utf-8"))
        data["meta"]["brand"]["primary"]["ref"] = "public/style.css:1"
        fixture.write(self.out / "ledger.json", data)
        self.assertIn("meta.brand.primary: public/style.css:1 does not mention '#0f8a6c'", self.problems())
        data["meta"]["brand"]["primary"]["ref"] = "public/style.css:2"
        fixture.write(self.out / "ledger.json", data)
        (self.out / "brand" / "logo.svg").write_text("<svg/>")
        self.assertIn("meta.brand.logo: brand/logo.svg differs from public/logo.svg at the revision", self.problems())


if __name__ == "__main__":
    unittest.main()
