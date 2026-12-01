#!/usr/bin/env python3
"""Find the documented repository's brand, so the restored documents can wear it.

    brand.py <checkout> --out <out> [--rev REV] [--path PREFIX]... [--fragment FILE.json]

Scans the tracked files at REV for the product's name, its primary and accent
colours, its typeface and its logo: CSS custom properties and SCSS variables
named primary, brand, accent or theme; Tailwind colour and fontFamily entries;
design-token JSON; web manifests (name, theme_color); <meta name="theme-color">;
package.json's name; and image files named logo, brand or wordmark. Writes a
ledger fragment whose `meta.brand` holds the best candidate of each kind and
`meta.brand_candidates` all of them, each with the path:line it came from, and
copies the chosen logo into <out>/brand/. Review the choice and correct it with a
fragment: the brand is evidence like any other source, never a guess.

Colours, the logo and the name dress the documents: cover, headings, links,
the slide deck and the neutral boxes of the diagrams. The evidence colours
(stated, implemented, conflict, gap) never change. A brand colour too light to
read as text is darkened for text only, and one close to the conflict or
implemented colours is kept out of the diagrams (reference/brand.md).
"""
import argparse
import colorsys
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gitio import GitError, Repo  # noqa: E402
from inventory import SKIP_DIR, TEST_PATH  # noqa: E402
import output  # noqa: E402

HEX = r"#(?:[0-9a-fA-F]{3}){1,2}\b"
ROLE = r"(primary|brand|accent|main|theme)"
COLOR_RULES = [
    re.compile(r"--(?:color-)?(?P<role>" + ROLE[1:-1] + r")(?:-color)?(?:-(?:500|600|default))?\s*:\s*(?P<value>" + HEX + ")", re.I),
    re.compile(r"\$(?:color-)?(?P<role>" + ROLE[1:-1] + r")(?:-color)?\s*:\s*(?P<value>" + HEX + ")", re.I),
    re.compile(r"\b(?P<role>" + ROLE[1:-1] + r")['\"]?\s*:\s*\{?\s*(?:(?:DEFAULT|['\"]?value['\"]?)\s*:\s*)?['\"](?P<value>" + HEX + ")['\"]", re.I),
    re.compile(r"\"(?P<role>theme_color)\"\s*:\s*\"(?P<value>" + HEX + ")\"", re.I),
    re.compile(r"<meta\s+name=[\"'](?P<role>theme-color)[\"']\s+content=[\"'](?P<value>" + HEX + ")", re.I),
]
FONT_RULES = [
    re.compile(r"--font-(?:sans|body|base|family)\s*:\s*(?P<value>[^;}\n]+)", re.I),
    re.compile(r"(?:^|[{;\s])(?:html|body|:root)\s*\{[^}]*?font-family\s*:\s*(?P<value>[^;}\n]+)", re.I),
    re.compile(r"\bsans\s*:\s*\[\s*(?P<value>['\"][^\]]+)\]", re.I),
]
JSON_MEMBER = re.compile(r'\s*[{,]\s*("(?:[^"\\]|\\.)*")\s*:\s*')
HTML_TITLE = re.compile(r"<title>(?P<value>[^<]+)</title>", re.I)
LOGO = re.compile(r"(?:^|/)(?:public|static|assets|images|img|src/assets|app)/(?:[\w-]+/)*[\w.-]*(?:logo|brand|wordmark)[\w.-]*\.(svg|png)$", re.I)
STYLE_EXT = {".css", ".scss", ".sass", ".less", ".pcss"}
CONFIG = re.compile(r"(?:^|/)(tailwind\.config\.(js|cjs|mjs|ts)|(?:design-)?tokens?[\w.-]*\.json|manifest\.json|site\.webmanifest|manifest\.webmanifest|package\.json|index\.html|theme\.(js|ts))$")
ROLE_RANK = {"brand": 0, "primary": 1, "theme_color": 2, "theme-color": 2, "main": 3, "theme": 3, "accent": 4}


def line_of(text, offset):
    return text.count("\n", 0, offset) + 1


def product_names(path, text):
    if Path(path).name == "index.html":
        entries = [(m["value"], m["value"], m.start("value")) for m in HTML_TITLE.finditer(text)]
    elif Path(path).name in ("manifest.json", "site.webmanifest", "manifest.webmanifest", "package.json"):
        names = {}
        decoder = json.JSONDecoder()
        pos = 0
        try:
            while member := JSON_MEMBER.match(text, pos):
                value, pos = decoder.raw_decode(text, member.end())
                key = json.loads(member[1])
                if key in ("name", "short_name") and isinstance(value, str):
                    names[key] = (value, text[member.end() + 1:pos - 1], member.end())
        except ValueError:
            return
        if not text.lstrip().startswith("{") or text[pos:].strip() != "}":
            return
        keys = ("name",) if Path(path).name == "package.json" else ("name", "short_name")
        entries = [names[key] for key in keys if key in names]
    else:
        return
    for value, quote, offset in entries:
        if value.strip():
            yield {"value": value.strip(), "ref": f"{path}:{line_of(text, offset)}",
                   "quote": quote.strip(), "from": path}


def scan(repo, prefixes=()):
    paths = [p for p in repo.paths() if not SKIP_DIR.search(p) and not TEST_PATH.search(p)
             and (not prefixes or p.startswith(tuple(prefixes)))]
    readable = [p for p in paths if Path(p).suffix in STYLE_EXT or CONFIG.search(p)]
    colors, fonts, names = [], [], []
    for path, text in repo.read_many(sorted(readable)):
        for pattern in COLOR_RULES:
            for m in pattern.finditer(text):
                colors.append({"role": m.group("role").lower(), "value": normal_hex(m.group("value")),
                               "ref": f"{path}:{line_of(text, m.start('value'))}", "quote": m.group("value")})
        for pattern in FONT_RULES:
            for m in pattern.finditer(text):
                value = m.group("value").strip().rstrip(",")
                if "var(" in value:
                    continue
                fonts.append({"value": value, "ref": f"{path}:{line_of(text, m.start('value'))}",
                              "quote": value.split(",")[0].strip()})
        names.extend(product_names(path, text))
    logos = [{"path": p} for p in paths if LOGO.search(p)]
    logos.sort(key=lambda x: (not x["path"].endswith(".svg"), "logo" not in x["path"].lower(), len(x["path"])))
    colors.sort(key=lambda c: ROLE_RANK.get(c["role"], 9))
    names.sort(key=lambda n: (0 if "manifest" in n["from"] else 1 if "package.json" in n["from"] else 2))
    return {"colors": colors, "fonts": fonts, "names": names, "logos": logos}


def normal_hex(value):
    value = value.lower()
    if len(value) == 4:
        value = "#" + "".join(c * 2 for c in value[1:])
    return value


def choose(found):
    brand = {}
    primary = next((c for c in found["colors"] if c["role"] != "accent"), None) or (found["colors"] or [None])[0]
    if primary:
        brand["primary"] = {k: primary[k] for k in ("value", "ref", "quote")}
    accent = next((c for c in found["colors"] if c["role"] == "accent" and c["value"] != brand.get("primary", {}).get("value")), None)
    if accent:
        brand["accent"] = {k: accent[k] for k in ("value", "ref", "quote")}
    if found["fonts"]:
        brand["font"] = {k: found["fonts"][0][k] for k in ("value", "ref", "quote")}
    if found["names"]:
        brand["name"] = {k: found["names"][0][k] for k in ("value", "ref", "quote")}
    if found["logos"]:
        brand["logo"] = {"ref": found["logos"][0]["path"]}
    return brand


def copy_logo(repo, brand, out):
    logo = brand.get("logo")
    if not logo:
        return
    out = output.directory(out, repo.root)
    data = repo.blob(logo["ref"])
    if data is None:
        del brand["logo"]
        return
    target = output.file(out / "brand" / output.filename(Path(logo["ref"]).name))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    logo["path"] = f"brand/{target.name}"


# Colour arithmetic, shared with the renderers.

def rgb(hex_value):
    h = normal_hex(hex_value).lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def to_hex(c):
    return "#" + "".join(f"{round(max(0, min(1, x)) * 255):02x}" for x in c)


def luminance(hex_value):
    def lin(x):
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(x) for x in rgb(hex_value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a, b, t):
    """t of a, the rest b."""
    return to_hex(tuple(x * t + y * (1 - t) for x, y in zip(rgb(a), rgb(b))))


def readable(color, background, target=4.5):
    """The colour, darkened or lightened just enough to read as text on the background."""
    toward = "#000000" if luminance(background) > 0.4 else "#ffffff"
    for step in range(0, 101, 2):
        candidate = mix(toward, color, step / 100)
        if contrast(candidate, background) >= target:
            return candidate
    return toward


def hue(hex_value):
    r, g, b = rgb(hex_value)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return h * 360, s, l


def clashes(hex_value):
    """True when the colour could be mistaken for the conflict (red) or implemented (amber) colours."""
    h, s, l = hue(hex_value)
    return s > 0.35 and (h < 50 or h > 335)


def palette(brand):
    """Tokens for the renderers from meta.brand, or {} without one."""
    brand = brand or {}
    font = (brand.get("font") or {}).get("value")
    secondary = (brand.get("accent") or {}).get("value")
    primary = (brand.get("primary") or {}).get("value") or secondary
    for colour in (primary, secondary):
        if colour is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
            raise ValueError("brand colours must use #rrggbb")
    if not primary:
        return {"font": font} if font else {}
    return {
        "accent": primary,
        "secondary": secondary or primary,
        "accent_text": readable(primary, "#ffffff"),
        "accent_soft": mix(primary, "#ffffff", 0.08),
        "accent_dark": readable(primary, "#191c21"),
        "accent_dark_soft": mix(primary, "#191c21", 0.22),
        "on_accent": "#ffffff" if contrast("#ffffff", primary) >= contrast("#16191f", primary) else "#16191f",
        "diagram": not clashes(primary),
        "font": font,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo")
    parser.add_argument("--out", required=True, help="the output folder; the logo is copied to <out>/brand/")
    parser.add_argument("--rev", default="HEAD")
    parser.add_argument("--path", action="append", default=[])
    parser.add_argument("--fragment", help="write the fragment here instead of stdout")
    args = parser.parse_args(argv)
    try:
        repo = Repo(args.repo, args.rev)
        out = output.directory(args.out, repo.root)
        fragment = output.file(args.fragment, repo.root) if args.fragment else None
        found = scan(repo, args.path)
        brand = choose(found)
        copy_logo(repo, brand, out)
        text = json.dumps({"meta": {"brand": brand, "brand_candidates": found}}, ensure_ascii=False, indent=2) + "\n"
        if fragment:
            fragment.write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
    except (GitError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    summary = ", ".join(f"{k} {v.get('value', v.get('path', v.get('ref')))}" for k, v in brand.items()) or "no brand found"
    print(f"{summary} ({len(found['colors'])} colours, {len(found['fonts'])} fonts, {len(found['logos'])} logos "
          f"at {repo.revision[:12]})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
