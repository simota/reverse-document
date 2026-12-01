# Brand

**Read when:** the documents should wear the documented product's brand, or a
`MISS` line names `meta.brand`.

The restored documents can carry the product's own name, colours, typeface and
logo, so a client reads them as documents about their product rather than a
tool's output. The brand is taken from the repository at the documented
revision, like every other fact, and checked the same way.

## Finding it

`ledger.py render` scans the tracked files at `meta.revision` when the ledger
has no `meta.brand` selection. It records the selected values and their source
references in `generated-manifest.json` under `detected_brand`, and embeds the
logo from its Git blob. A checkout with no matching assets uses the default
document design. Each of the following can be discovered independently.

| Kind | Where |
|---|---|
| Colours | CSS custom properties and SCSS variables named `primary`, `brand`, `accent`, `main` or `theme`; Tailwind colour entries; design-token JSON; a web manifest's `theme_color`; `<meta name="theme-color">` |
| Typeface | `--font-sans` and its kin, the `font-family` of `html`, `body` or `:root`, Tailwind's `fontFamily.sans` |
| Name | A web manifest's `name` or `short_name`, `package.json`'s `name`, the `<title>` of `index.html` |
| Logo | SVG or PNG files named `logo`, `brand` or `wordmark` under `public/`, `static/`, `assets/` and the like |

For an explicit selection, run
`python3 scripts/brand.py <checkout> --rev <sha> --out <out> --fragment <scratch>/brand.json`.
For a monorepo, add `--path <product-dir>/`. The command writes a fragment
with `meta.brand` holding the best candidate of each kind (brand over primary
over theme colour over accent; SVG over PNG) and `meta.brand_candidates` with
every one found, each with the `path:line` it came from, and copies the logo
into `<out>/brand/`. Merge the fragment, then look at the choice: a marketing
site's colour or a third-party library's variable can outrank the product's
own. Correct it with a fragment naming another candidate. A supplied
`meta.brand` is the complete selection. An empty object selects the default design.
The primary colour sets the cover and heading accents. A separate accent
colour sets the bookmark and bottom sheet on the cover illustration.

## What it changes, and what it never changes

| Changes | Never changes |
|---|---|
| The cover band, the slide cover bar, heading rules, links, kickers, the logo on the cover, the header and the slide deck, the typeface stack | The evidence colours: stated and pinned blue, implemented and inferred amber, conflict red, not recorded grey, in tags, labels, stat cards and diagram lines |
| The neutral elements of the diagrams: the system box, ER headers and keys, sequence step numbers | Anything that carries a grade |

Two safeguards are applied without asking:

- **Readable text**: a brand colour with less than 4.5:1 contrast against the
  page is darkened (or lightened in the dark theme) for text and rules only;
  fills and bars keep the exact brand colour
- **No false signals**: a red, orange or amber brand colour would read as a
  conflict or an implemented-only element in the diagrams, so the diagrams keep
  their neutral blue; the pages still wear the brand

The typeface is used only if it is installed where the page is opened or
printed; the stack falls back to the system sans. Nothing is loaded from the
network.

## What the gate checks

- For automatic discovery, the selected values and locations in the manifest
  match a fresh scan at the recorded revision.

- `meta.brand.primary`, `accent`, `font` and `name`: each `ref` is a `path:line`
  at the revision whose line contains its `quote`; colours are `#rrggbb`
- `meta.brand.logo`: `ref` exists at the revision and `path` (under `brand/`
  in the output folder) is a byte-for-byte copy of it
- The logo and the brand values are part of the digest of `report.html`,
  `print.html` and `slides.html`, so changing them makes the pages and PDFs stale
