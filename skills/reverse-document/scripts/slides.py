"""slides.html: a 16:9 summary deck for the client, from the same ledger.

It covers what a client reviews in a meeting: the purpose, the context, what the
system does, how the screens connect, each screen's items and where it leads, and
the points to confirm. Database design, APIs, jobs and the evidence trail stay in
the specification. Nothing is written by hand: every line comes from a claim or
a model element, and an element whose record is weaker than stated carries a
short label (to confirm, differs from intent, not recorded) instead of a tag id.
Text is escaped; the page runs no script and loads nothing from the network.
"""
import html
import re

from model import status
from report import CSS as BASE_CSS, brand_css, brand_name, logo_html, share

PER_SCREEN = 10
PER_PURPOSE_SLIDE = 3
PER_FEATURE_SLIDE = 9
PER_POINT_SLIDE = 5

SLIDE_CSS = """@page{size:338.67mm 190.5mm;margin:0}
body.deck{background:#e9ebef;margin:0;padding:24px 0}
.slide{container-type:inline-size;width:min(1280px,calc(100vw - 32px));aspect-ratio:16/9;margin:0 auto 24px;background:#fff;
color:#16191f;position:relative;overflow:hidden;box-shadow:0 2px 12px rgba(16,24,40,.12);border-radius:10px}
.slide .in{--u:calc(100cqw / 1280);position:absolute;inset:0;padding:calc(var(--u)*64) calc(var(--u)*72) calc(var(--u)*72);
display:flex;flex-direction:column;font-size:calc(var(--u)*20);line-height:1.6}
.slide h2{font-size:calc(var(--u)*34);line-height:1.3;margin:0 0 calc(var(--u)*6);letter-spacing:.01em}
.slide .kick{color:var(--accent);font-weight:700;font-size:calc(var(--u)*15);letter-spacing:.1em;margin:0 0 calc(var(--u)*10)}
.slide .lead{color:#3d4451;margin:0 0 calc(var(--u)*24);font-size:calc(var(--u)*19)}
.slide .body{flex:1;min-height:0;display:flex;flex-direction:column}
.slide footer{position:absolute;left:calc(var(--u)*72);right:calc(var(--u)*72);bottom:calc(var(--u)*26);display:flex;gap:calc(var(--u)*16);
font-size:calc(var(--u)*12);color:#5f6775;border-top:1px solid #e3e6eb;padding-top:calc(var(--u)*10)}
.slide footer .mark{color:#b42318;font-weight:700}.slide footer .pg{margin-left:auto;font-variant-numeric:tabular-nums}
.slide.cover .in{background:linear-gradient(90deg,var(--brand) 0 calc(var(--u)*14),transparent 0);justify-content:flex-end;padding-bottom:calc(var(--u)*96)}
.slide.cover .brandmark{position:absolute;top:calc(var(--u)*64);left:calc(var(--u)*72);max-height:calc(var(--u)*56);max-width:calc(var(--u)*320)}
.slide.cover .brandmark.wordmark{font-size:calc(var(--u)*26);font-weight:800;color:var(--brand)}
.slide.cover h1{font-size:calc(var(--u)*56);line-height:1.2;margin:0 0 calc(var(--u)*12)}
.slide.cover .sub{font-size:calc(var(--u)*24);color:#3d4451;margin:0 0 calc(var(--u)*40)}
.slide.cover dl{display:grid;grid-template-columns:max-content 1fr;gap:calc(var(--u)*6) calc(var(--u)*28);margin:0;font-size:calc(var(--u)*17)}
.slide.cover dt{color:#5f6775}.slide.cover dd{margin:0;font-weight:600}
.points{list-style:none;padding:0;margin:0 0 calc(var(--u)*12);display:grid;gap:calc(var(--u)*14)}
.points li{max-width:none;padding:calc(var(--u)*14) calc(var(--u)*20);background:#f6f7f9;border-radius:calc(var(--u)*10);border-left:calc(var(--u)*5) solid var(--brand)}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:calc(var(--u)*16)}
.card{border:1px solid #e3e6eb;border-radius:calc(var(--u)*12);padding:calc(var(--u)*16) calc(var(--u)*20);background:#fff}
.card h3{border:none;padding:0;margin:0 0 calc(var(--u)*6);font-size:calc(var(--u)*20)}
.card .lbl{color:var(--accent);font-size:calc(var(--u)*13);font-weight:700;letter-spacing:.06em}
.card p{margin:0;font-size:calc(var(--u)*15);color:#3d4451}
.chip{display:inline-block;font-size:calc(var(--u)*12);font-weight:700;border-radius:999px;padding:0 calc(var(--u)*10);
margin-left:calc(var(--u)*8);vertical-align:calc(var(--u)*2);line-height:1.7;white-space:nowrap}
.chip.unrecorded{color:#8a4b00;background:#fff4e0}.chip.conflict{color:#b42318;background:#fdecea}.chip.gap{color:#4b5563;background:#f1f2f4}
.fig{flex:1;min-height:0;display:flex;align-items:center;justify-content:center}
.fig svg{width:100%;height:100%}
.split{display:grid;grid-template-columns:1fr 1.35fr;gap:calc(var(--u)*32);flex:1;min-height:0}
.split .shot{max-width:100%;max-height:calc(var(--u)*380);border:1px solid #e3e6eb;border-radius:calc(var(--u)*8)}
.facts{display:grid;grid-template-columns:max-content 1fr;gap:calc(var(--u)*6) calc(var(--u)*18);margin:0 0 calc(var(--u)*18);font-size:calc(var(--u)*16)}
.facts dt{color:#5f6775}.facts dd{margin:0}.facts code{font-size:calc(var(--u)*15)}
.items{width:100%;border-collapse:collapse;font-size:calc(var(--u)*15);line-height:1.5}
.items th{background:#f1f3f6;color:#3d4451;font-size:calc(var(--u)*12.5);text-align:left;padding:calc(var(--u)*8) calc(var(--u)*12)}
.items td{padding:calc(var(--u)*8) calc(var(--u)*12);border-bottom:1px solid #e3e6eb;vertical-align:top}
.items td:first-child{font-weight:600;white-space:nowrap}
.kind{display:inline-block;font-size:calc(var(--u)*12);color:#3d4451;background:#f1f3f6;border-radius:calc(var(--u)*4);padding:0 calc(var(--u)*8)}
.next{margin-top:calc(var(--u)*16);font-size:calc(var(--u)*15);color:#3d4451}.next b{color:#16191f}
.stats{display:flex;gap:calc(var(--u)*14)}
.stats .stat{font-size:calc(var(--u)*14);padding:calc(var(--u)*10) calc(var(--u)*16);min-width:0;border-radius:calc(var(--u)*10)}
.stats .stat b{font-size:calc(var(--u)*24)}
.legend-note{margin-top:auto;font-size:calc(var(--u)*13);color:#5f6775}
.qa{display:grid;gap:calc(var(--u)*12)}
.qa div{border:1px solid #e3e6eb;border-radius:calc(var(--u)*10);padding:calc(var(--u)*12) calc(var(--u)*18)}
.qa b{display:block;font-size:calc(var(--u)*17)}.qa span{font-size:calc(var(--u)*14);color:#5f6775}
.qa .conflict{border-left:calc(var(--u)*5) solid #b42318}.qa .gap{border-left:calc(var(--u)*5) dotted #6b7280}.qa .unrecorded{border-left:calc(var(--u)*5) dashed #a15c00}
.verdict-strip{display:grid;grid-template-columns:auto 1fr;gap:calc(var(--u)*6) calc(var(--u)*20);align-items:center;margin:0 0 calc(var(--u)*18)}
.verdict-strip b{grid-row:span 2;font-size:calc(var(--u)*44);line-height:1;font-weight:800;font-variant-numeric:tabular-nums}
.verdict-strip .bar{height:calc(var(--u)*14)}.verdict-strip span{font-size:calc(var(--u)*15);color:#3d4451}
.more-note{font-size:calc(var(--u)*14);color:#5f6775;margin:calc(var(--u)*10) 0 0}
@media print{body.deck{background:#fff;padding:0}.slide{width:100vw;margin:0;box-shadow:none;border-radius:0;break-after:page}}"""


def esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def chunks(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)] or [[]]


def chip(cls, t):
    if cls in ("unrecorded", "conflict", "gap"):
        return f'<span class="chip {cls}">{esc(t["chip_" + cls])}</span>'
    return ""


def deck(data, svgs, images, t, titles, stamp, issued, pal=None, logo=None, order=()):
    """order: the documents in reading order, so points to confirm follow the report."""
    # the deck shows no ids and has no evidence section: a box in a diagram drops its link and its tag tooltip
    svgs = {name: re.sub(r'<a href="#[\w-]+"><title>[^<]*</title>|</a>', "", svg) for name, svg in svgs.items()}
    meta = data["meta"]
    doc = meta.get("document") or {}
    claims = {c["id"]: c for c in data["claims"]}

    def mark(tags):
        return chip(status(tags, claims), t)

    def claim_chip(c):
        return chip("unrecorded" if c.get("grade") in ("implemented", "inferred") else "stated", t)

    slides = []

    def slide(body, title=None, kicker=None, lead=None, cls=""):
        head = (f'<p class="kick">{esc(kicker)}</p>' if kicker else "") + (f"<h2>{esc(title)}</h2>" if title else "")
        head += f'<p class="lead">{esc(lead)}</p>' if lead else ""
        slides.append((cls, head + f'<div class="body">{body}</div>'))

    rows = [(t["prepared_for"], meta.get("prepared_for")), (t["prepared_by"], meta.get("prepared_by")),
            (t["version"], doc.get("version")), (t["issued"], meta.get("issued") or issued)]
    slides.append(("cover", logo_html(logo, brand_name(meta), "brandmark") + f'<p class="kick">{esc(t["title"])}</p><h1>{esc(meta["scope"])}</h1>'
                            f'<p class="sub">{esc(t["deck"])}</p><dl>'
                            + "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in rows if v) + "</dl>"))

    purpose = [c for c in data["claims"] if c.get("doc") == "overview"]
    if purpose:
        counts = (f'<div class="stats"><span class="stat stated"><b>{sum(1 for c in claims.values() if c.get("grade") in ("stated", "pinned"))}</b>{esc(t["legend_stated"])}</span>'
                  f'<span class="stat unrecorded"><b>{sum(1 for c in claims.values() if c.get("grade") in ("implemented", "inferred"))}</b>{esc(t["legend_unrecorded"])}</span>'
                  f'<span class="stat conflict"><b>{len(data["conflicts"])}</b>{esc(t["legend_conflict"])}</span>'
                  f'<span class="stat gap"><b>{len(data["gaps"])}</b>{esc(t["legend_gap"])}</span></div>')
        picture = f'<div class="fig">{svgs["context.svg"]}</div>' if "context.svg" in svgs else '<div class="fig"></div>'
        groups = chunks(purpose, PER_PURPOSE_SLIDE)
        for n, group in enumerate(groups):
            slide('<ul class="points">' + "".join(f"<li>{esc(c['statement'])}{claim_chip(c)}</li>" for c in group)
                  + "</ul>" + (picture if len(groups) == 1 else "")
                  + f'<p class="kick">{esc(t["status_line"])}</p>' + counts,
                  t["purpose"] + (f" ({t['continued']})" if n else ""), meta["scope"])
        if len(groups) > 1 and "context.svg" in svgs:
            slide(picture, t["context"], meta["scope"])
    elif "context.svg" in svgs:
        slide(f'<div class="fig">{svgs["context.svg"]}</div>', t["context"], meta["scope"])

    screens = {v["id"]: v for v in data.get("screens", [])}
    features = data.get("features", [])
    for n, group in enumerate(chunks(features, PER_FEATURE_SLIDE)):
        if not group:
            break
        cards = []
        for f in group:
            names = ", ".join(screens[s]["name"] for s in f.get("screens") or [] if s in screens)
            cards.append(f'<div class="card"><span class="lbl">{esc(f.get("label") or f["id"])}</span>'
                         f'<h3>{esc(f["name"])}{mark(f.get("tags"))}</h3>'
                         + (f"<p>{esc(t['screens_of'])}: {esc(names)}</p>" if names else "")
                         + (f"<p>{esc(f['description'])}</p>" if f.get("description") else "") + "</div>")
        slide('<div class="grid">' + "".join(cards) + "</div>",
              t["features_slide"] + (f" ({t['continued']})" if n else ""), t["col_feature"])

    if "screens.svg" in svgs:
        slide(f'<div class="fig">{svgs["screens.svg"]}</div>', t["flow_slide"], t["col_screen"])

    transitions = [tr for tr in data.get("transitions", []) if tr.get("to") in screens]
    for v in data.get("screens", []):
        outgoing = [tr for tr in transitions if tr.get("from") == v["id"]]
        nxt = ("<p class=\"next\"><b>" + esc(t["goes_to"]) + "</b>　"
               + "　/　".join(f"{esc(tr['trigger'])} → {esc(screens[tr['to']]['name'])}{mark(tr.get('tags'))}" for tr in outgoing)
               + "</p>") if outgoing else ""
        for n, items in enumerate(chunks(v.get("items", []), PER_SCREEN)):
            facts = (f'<dl class="facts"><dt>{esc(t["col_route"])}</dt><dd><code>{esc(v.get("route") or "—")}</code></dd>'
                     f'<dt>{esc(t["col_purpose"])}</dt><dd>{esc(v.get("purpose"))}{mark(v.get("tags"))}</dd></dl>')
            shot = images.get(v.get("image") or "")
            left = facts + (f'<img class="shot" src="{esc(shot)}" alt="{esc(v["name"])}">' if shot else "") + (nxt if not n else "")
            table = ""
            if items:
                table = (f'<table class="items"><thead><tr><th>{esc(t["col_item"])}</th><th>{esc(t["col_item_kind"])}</th>'
                         f'<th>{esc(t["col_spec"])}</th></tr></thead><tbody>'
                         + "".join(f'<tr><td>{esc(i["name"])}</td><td><span class="kind">{esc(t["item_kinds"].get(i.get("kind"), i.get("kind")))}</span></td>'
                                   f'<td>{esc(i.get("spec"))}{mark(i.get("tags"))}</td></tr>' for i in items)
                         + "</tbody></table>")
            slide(f'<div class="split"><div>{left}</div><div>{table}</div></div>',
                  v["name"] + (f" ({t['continued']})" if n else ""), f'{t["screen_slide"]} {v["id"]}')

    points = ([("conflict", d["summary"], t["readings"].get(d.get("reading"), "")) for d in data["conflicts"]]
              + [("gap", g["question"], g.get("ask") and f'{t["ask"]}: {g["ask"]}') for g in data["gaps"]])
    order = {name: i for i, name in enumerate(order)}
    unsure = sorted((c for c in data["claims"] if c.get("grade") in ("implemented", "inferred")),
                    key=lambda c: order.get(c.get("doc"), len(order)))
    shown = unsure[:PER_POINT_SLIDE * 2]
    points += [("unrecorded", c["statement"], titles.get(c.get("doc"), c.get("doc"))) for c in shown]
    backed, total, pct = share(claims)
    strip = (f'<div class="verdict-strip"><b>{pct}%</b><div class="bar" role="img" aria-label="{pct}%">'
             + "".join(f'<i class="g-{g}" style="flex:{k}"></i>' for g in ("stated", "pinned", "implemented", "inferred")
                       for k in [sum(1 for c in claims.values() if c.get("grade") == g)] if k)
             + f'</div><span>{esc(t["deck_share"].format(pct=pct))}</span></div>') if total else ""
    more = (f'<p class="more-note">{esc(t["deck_more"].format(n=len(unsure) - len(shown)))}</p>'
            if len(unsure) > len(shown) else "")
    groups = chunks(points, PER_POINT_SLIDE)
    for n, group in enumerate(groups):
        if not group:
            break
        slide((strip if not n else "") + '<div class="qa">' + "".join(
            f'<div class="{cls}"><b>{esc(text)}</b><span>{esc(t["chip_" + cls])}{" · " + esc(note) if note else ""}</span></div>'
            for cls, text, note in group) + "</div>" + (more if n == len(groups) - 1 else ""),
            t["open_slide"] + (f" ({t['continued']})" if n else ""))

    slide(f'<p class="lead">{esc(t["closing_text"])}</p><p class="legend-note">{esc(t["chip_legend"])}</p>',
          t["closing"], meta["scope"])

    total = len(slides)
    marking = esc(doc.get("classification") or "")
    footer = f'<span>{esc(meta["scope"])} — {esc(t["deck"])}</span>' + (f'<span class="mark">{marking}</span>' if marking else "")
    body = "".join(f'<section class="slide {cls}"><div class="in">{inner}'
                   f'{"" if cls == "cover" else f"<footer>{footer}<span class=pg>{i} / {total}</span></footer>"}</div></section>\n'
                   for i, (cls, inner) in enumerate(slides, 1))
    return (f'<!doctype html>\n<html lang="{esc(meta["lang"])}" data-theme="light">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{esc(meta['scope'])} {esc(t['deck'])}</title>\n{stamp}\n<style>{BASE_CSS}\n{SLIDE_CSS}{brand_css(pal)}</style>\n</head>\n"
            f'<body class="deck">\n{body}</body>\n</html>\n')
