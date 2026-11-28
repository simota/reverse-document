"""report.html: every document, diagram, open question and source on one self-contained page.

The Markdown of the documents is converted with a small converter for the subset the
documents use (headings, paragraphs, lists, tables, fenced code, quotes, inline code,
bold, links and images). Diagrams referenced as ../diagrams/<name>.svg are inlined.
Every tag becomes a link to its entry in the evidence or open-questions section,
styled by its strength. Text is escaped; the page runs no script.
"""
import html
import re

from model import UNRECORDED

TAG = re.compile(r"\[([CDG])-(\d{3,})(\?)?\]")
ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")
IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
DOC_LINK = re.compile(r"^(?:\.\./)?(?:spec/)?([\w-]+)\.md(?:#[\w-]*)?$")

CSS = """:root{--bg:#f6f7f9;--panel:#fff;--ink:#1a202c;--muted:#5b6676;--line:#dde2e8;--accent:#2b5c8a;
--stated:#2b5c8a;--unrecorded:#9a6212;--conflict:#c53030;--gap:#6b7380;--code:#eef1f5}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#14171c;--panel:#1c2027;--ink:#e6e9ee;
--muted:#a2abb8;--line:#333a45;--accent:#8fb8e3;--stated:#8fb8e3;--unrecorded:#e0a85a;--conflict:#f08a8a;--gap:#a2abb8;--code:#262b33}}
:root[data-theme="dark"]{--bg:#14171c;--panel:#1c2027;--ink:#e6e9ee;--muted:#a2abb8;--line:#333a45;--accent:#8fb8e3;
--stated:#8fb8e3;--unrecorded:#e0a85a;--conflict:#f08a8a;--gap:#a2abb8;--code:#262b33}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.75 -apple-system,BlinkMacSystemFont,"Hiragino Sans","Noto Sans CJK JP","Segoe UI",sans-serif}
header{padding:28px 32px 20px;border-bottom:1px solid var(--line);background:var(--panel)}
header h1{margin:0 0 4px;font-size:24px}header p{margin:0;color:var(--muted);font-size:13px}
.counts{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}.counts span{border:1px solid var(--line);border-radius:6px;padding:2px 10px;font-size:13px}
.layout{display:grid;grid-template-columns:240px minmax(0,1fr);max-width:1400px;margin:0 auto}
nav{position:sticky;top:0;align-self:start;max-height:100vh;overflow:auto;padding:20px 16px;font-size:14px}
nav a{display:block;color:var(--ink);text-decoration:none;padding:3px 8px;border-radius:4px}nav a:hover{background:var(--code)}
nav .sub{padding-left:20px;color:var(--muted);font-size:13px}
main{padding:12px 32px 64px;min-width:0}
section.doc{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:8px 28px 20px;margin:20px 0}
h2{font-size:21px;margin:22px 0 8px}h3{font-size:17px;margin:22px 0 6px}h4{font-size:15px;margin:18px 0 4px}
code{background:var(--code);border-radius:3px;padding:1px 5px;font-size:13px}
pre{background:var(--code);padding:12px;border-radius:6px;overflow:auto}pre code{padding:0}
.table{overflow-x:auto;margin:10px 0}table{border-collapse:collapse;font-size:14px;min-width:100%}
th,td{border:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}th{background:var(--code);white-space:nowrap}
figure{margin:14px 0;overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:6px;padding:8px}
figure svg{display:block;max-width:100%;height:auto}
figure.shot img{display:block;max-width:100%;height:auto;border:1px solid #dde2e8}figcaption{color:#5b6676;font-size:12px}
a{color:var(--accent)}a.tag{display:inline-block;font-size:11px;font-weight:700;line-height:1.5;text-decoration:none;
border:1px solid currentColor;border-radius:4px;padding:0 5px;margin:0 1px;vertical-align:1px}
a.tag.stated{color:var(--stated)}a.tag.unrecorded{color:var(--unrecorded);border-style:dashed}
a.tag.conflict{color:var(--conflict);border-width:2px}a.tag.gap{color:var(--gap);border-style:dotted}
.entry{border-top:1px solid var(--line);padding:10px 0}.entry:target{background:var(--code)}
.entry .head{font-weight:600}.entry ul{margin:4px 0;padding-left:20px;font-size:14px}.quote{color:var(--muted)}
blockquote{margin:8px 0;padding-left:12px;border-left:3px solid var(--line);color:var(--muted)}
@media screen and (max-width:860px){.layout{grid-template-columns:minmax(0,1fr)}figure svg{max-width:none}nav{position:static;max-height:none;border-bottom:1px solid var(--line)}
main{padding:8px 16px 48px}header{padding:20px 16px}section.doc{padding:4px 16px 16px}}
@media print{nav{display:none}.layout{display:block}section.doc{break-inside:auto;border:none}}"""

PRINT_CSS = """@page{size:A4;margin:18mm 16mm 20mm;
@bottom-center{content:counter(page) " / " counter(pages);font:8.5pt sans-serif;color:#5b6676}
@top-right{content:%(running)s;font:8.5pt sans-serif;color:#5b6676}
@top-left{content:%(marking)s;font:bold 8.5pt sans-serif;color:#c53030}}
@page:first{@bottom-center{content:none}@top-right{content:none}}
@page wide{size:A4 landscape;margin:14mm 14mm 16mm}
body.print{background:#fff;color:#1a202c;font-size:10pt;line-height:1.7;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.print main{padding:0;max-width:none}
.print section.doc{border:none;border-radius:0;padding:0;margin:0;break-before:page;background:none}
.print .cover{min-height:250mm;display:flex;flex-direction:column;justify-content:center;gap:4mm}
.print .cover h1{font-size:26pt;margin:0;line-height:1.3}.print .cover .subtitle{font-size:14pt;color:#5b6676;margin:0 0 10mm}
.print .cover dl{display:grid;grid-template-columns:max-content 1fr;gap:1.5mm 8mm;margin:0 0 8mm;font-size:10.5pt}
.print .cover dt{color:#5b6676}.print .cover dd{margin:0}.print .cover .about{max-width:150mm;color:#333a45}
.print .toc{break-before:page}.print .toc ol{font-size:11pt;line-height:2.1;padding-left:6mm}
.print .toc a{color:inherit;text-decoration:none}
.print .toc li{display:flex;align-items:baseline}.print .toc .leader{flex:1;border-bottom:1px dotted #a0a7b1;margin:0 2mm}
.print h2{font-size:17pt;break-after:avoid}.print h3,.print h4{break-after:avoid}
.print figure{break-inside:avoid;border:none;padding:0;margin:4mm 0;overflow:visible}
.print figure.wide{page:wide}
.print .table{overflow:visible}.print table{font-size:8.5pt;min-width:0;width:100%}
.print th{white-space:normal}.print tr,.print .entry{break-inside:avoid}
.print a{color:inherit;text-decoration:none}.print a.tag{vertical-align:0.5pt}
.print code{font-size:8.5pt;overflow-wrap:anywhere}
.print .approvals td{height:14mm}.print figure.shot img{max-height:200mm;width:auto}
.print td code{white-space:nowrap}.print td:last-child code{white-space:normal}"""
WIDE = 1250


def css_string(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"').replace("<", "\\3c ") + '"'


def esc(value):
    return html.escape(str(value), quote=True)


class Context:
    def __init__(self, claims, conflicts, gaps, svgs, documents, t, images=None):
        self.claims, self.conflicts, self.gaps = claims, conflicts, gaps
        self.svgs, self.documents, self.t = svgs, documents, t
        self.images = images or {}

    def tag(self, m):
        return self.badge(f"{m[1]}-{m[2]}", bool(m[3]))

    def badge(self, tid, unsure=False):
        if tid[0] == "C":
            entry = self.claims.get(tid, {})
            cls = "unrecorded" if unsure or entry.get("grade") in UNRECORDED else "stated"
            title = entry.get("statement", "")
        elif tid[0] == "D":
            cls, title = "conflict", self.conflicts.get(tid, {}).get("summary", "")
        else:
            cls, title = "gap", self.gaps.get(tid, {}).get("question", "")
        return f'<a class="tag {cls}" href="#{tid}" title="{esc(title)}">{tid}{"?" if unsure else ""}</a>'


def inline(text, ctx):
    out = []
    for i, part in enumerate(re.split(r"(`[^`]+`)", text)):
        if i % 2:
            out.append(f"<code>{esc(part[1:-1])}</code>")
            continue
        s = esc(part)
        s = IMAGE.sub(lambda m: figure(m[1], m[2], ctx), s)
        s = TAG.sub(ctx.tag, s)
        s = LINK.sub(lambda m: link(m[1], m[2], ctx), s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        out.append(s)
    return "".join(out)


def figure(alt, target, ctx):
    raw = html.unescape(target)
    name = raw.rsplit("/", 1)[-1]
    shot = re.sub(r"^(\.\./)?", "", raw)
    if shot in ctx.images:
        return f'<figure class="shot"><img src="{ctx.images[shot]}" alt="{alt}"><figcaption>{alt}</figcaption></figure>'
    svg = ctx.svgs.get(name)
    if svg is None:
        return alt
    m = re.search(r'width="(\d+)"', svg)
    wide = ' class="wide"' if m and int(m.group(1)) > WIDE else ""
    return f'<figure{wide}>{svg}<figcaption>{alt}</figcaption></figure>'


def link(text, target, ctx):
    raw = html.unescape(target)
    if raw.startswith(("http://", "https://")):
        return f'<a href="{esc(raw)}">{text}</a>'
    m = DOC_LINK.match(raw)
    if m and m[1] in ctx.documents:
        return f'<a href="#doc-{m[1]}">{text}</a>'
    if m and m[1] == "evidence":
        return f'<a href="#evidence">{text}</a>'
    return text


def to_html(markdown, ctx, shift=1):
    lines = markdown.splitlines()
    out, i = [], 0
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith(("```", "~~~")):
            fence, body, i = s[:3], [], i + 1
            while i < len(lines) and not lines[i].strip().startswith(fence):
                body.append(lines[i])
                i += 1
            out.append(f"<pre><code>{esc(chr(10).join(body))}</code></pre>")
            i += 1
            continue
        if not s or s.startswith("<!--"):
            i += 1
            continue
        m = HEADING.match(s)
        if m:
            level = min(6, len(m[1]) + shift)
            out.append(f"<h{level}>{inline(m[2], ctx)}</h{level}>")
            i += 1
            continue
        if s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            out.append(table(rows, ctx))
            continue
        if ITEM.match(lines[i]):
            ordered = ITEM.match(lines[i])[2][0].isdigit()
            items = []
            while i < len(lines) and (ITEM.match(lines[i]) or (lines[i].startswith("  ") and lines[i].strip() and items)):
                m = ITEM.match(lines[i])
                if m:
                    items.append(m[3])
                else:
                    items[-1] += " " + lines[i].strip()
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x, ctx)}</li>" for x in items) + f"</{tag}>")
            continue
        if s.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            out.append(f"<blockquote>{inline(' '.join(quote), ctx)}</blockquote>")
            continue
        para = []
        while i < len(lines):
            t = lines[i].strip()
            if not t or t.startswith(("#", "|", ">", "```", "~~~", "<!--")) or ITEM.match(lines[i]):
                break
            para.append(t)
            i += 1
        body = inline(" ".join(para), ctx)
        out.append(body if body.startswith("<figure>") and body.endswith("</figure>") else f"<p>{body}</p>")
    return "\n".join(out)


def cells(row):
    parts = re.split(r"(?<!\\)\|", row.strip())
    return [c.strip().replace("\\|", "|") for c in parts[1:-1]] if row.strip().endswith("|") else [c.strip() for c in parts[1:]]


def table(rows, ctx):
    head = cells(rows[0]) if len(rows) > 1 and SEPARATOR.match(rows[1]) else None
    body = rows[2:] if head else rows
    out = ['<div class="table"><table>']
    if head:
        out.append("<thead><tr>" + "".join(f"<th>{inline(c, ctx)}</th>" for c in head) + "</tr></thead>")
    out.append("<tbody>" + "".join("<tr>" + "".join(f"<td>{inline(c, ctx)}</td>" for c in cells(r)) + "</tr>"
                                   for r in body) + "</tbody></table></div>")
    return "".join(out)


def page(data, docs, svgs, t, titles, stamp, grade_order, edition="screen", issued=None, images=None, delta=None):
    """docs: [(name, markdown)] in reading order. edition "print" is the A4 client edition behind the PDF."""
    meta = data["meta"]
    claims = {c["id"]: c for c in data["claims"]}
    conflicts = {d["id"]: d for d in data["conflicts"]}
    gaps = {g["id"]: g for g in data["gaps"]}
    sources = {s["id"]: s for s in data["sources"]}
    ctx = Context(claims, conflicts, gaps, svgs, {n for n, _ in docs}, t, images)

    def cite(sid):
        s = sources.get(sid, {})
        return (f"<li><code>{esc(sid)}</code> {esc(s.get('kind'))} <code>{esc(s.get('ref'))}</code> "
                f"<span class=\"quote\">“{esc(' '.join(str(s.get('quote', '')).split()))}”</span></li>")

    counts = [f"<span>{esc(t['grade'][g])} {sum(1 for c in claims.values() if c.get('grade') == g)}</span>"
              for g in grade_order]
    counts += [f"<span>{esc(t['conflicts'])} {len(conflicts)}</span>", f"<span>{esc(t['gaps'])} {len(gaps)}</span>"]
    nav = [f'<a href="#summary">{esc(t["title"])}</a>']
    sections = []
    summary = [f'<section class="doc" id="summary"><h2>{esc(t["title"])}</h2>']
    if "context.svg" in svgs and not any("diagrams/context.svg" in markdown for _, markdown in docs):
        summary.append(f'<figure>{svgs["context.svg"]}<figcaption>{esc(t["context"])}</figcaption></figure>')
    summary.append(f"<h3>{esc(t['legend'])}</h3><ul>" + "".join(f"<li>{inline(x, ctx)}</li>" for x in t["legend_lines"])
                   + "</ul>")
    na = meta.get("not_applicable") or {}
    if na:
        summary.append(f"<h3>{esc(t['not_applicable'])}</h3><ul>"
                       + "".join(f"<li>{esc(titles.get(n, n))}: {esc(r)}</li>" for n, r in na.items()) + "</ul>")
    summary.append("</section>")
    sections.append("".join(summary))
    if delta:
        nav.append(f'<a href="#delta">{esc(t["delta"])}</a>')
        sections.append(f'<section class="doc" id="delta">{to_html(chr(10).join(delta), ctx)}</section>')
    for name, markdown in docs:
        nav.append(f'<a href="#doc-{name}">{esc(titles.get(name, name))}</a>')
        body = re.sub(r"^#\s+.*\n", "", markdown, count=1)
        sections.append(f'<section class="doc" id="doc-{name}"><h2>{esc(titles.get(name, name))}</h2>'
                        f"{to_html(body, ctx)}</section>")

    oq = [f'<section class="doc" id="open-questions"><h2>{esc(t["questions"])}</h2><h3>{esc(t["conflicts"])}</h3>']
    oq += [f'<div class="entry" id="{esc(d["id"])}"><div class="head">{ctx.badge(d["id"])} '
           f'{esc(d["summary"])}</div><ul><li>{esc(t["reading"])}: {esc(t["readings"].get(d["reading"], d["reading"]))}</li>'
           + "".join(cite(s).replace("<li>", f"<li>{esc(t['intent'])}: ", 1) for s in d.get("intent", []))
           + "".join(cite(s).replace("<li>", f"<li>{esc(t['actual'])}: ", 1) for s in d.get("actual", []))
           + "</ul></div>" for d in conflicts.values()] or [f"<p>{esc(t['none'])}</p>"]
    oq.append(f"<h3>{esc(t['gaps'])}</h3>")
    oq += [f'<div class="entry" id="{esc(g["id"])}"><div class="head">{ctx.badge(g["id"])} '
           f'{esc(g["question"])}</div><ul><li>{esc(t["why"])}: {esc(g["why"])}</li>'
           + (f"<li>{esc(t['ask'])}: {esc(g['ask'])}</li>" if g.get("ask") else "") + "</ul></div>"
           for g in gaps.values()] or [f"<p>{esc(t['none'])}</p>"]
    oq.append("</section>")
    nav.append(f'<a href="#open-questions">{esc(t["questions"])}</a>')
    sections.append("".join(oq))

    ev = [f'<section class="doc" id="evidence"><h2>{esc(t["evidence"])}</h2>']
    for name, _ in docs:
        mine = [c for c in claims.values() if c.get("doc") == name]
        if not mine:
            continue
        ev.append(f"<h3>{esc(titles.get(name, name))}</h3>")
        for c in mine:
            ev.append(f'<div class="entry" id="{esc(c["id"])}"><div class="head">'
                      f'{ctx.badge(c["id"], c.get("grade") in UNRECORDED)} {esc(t["grade"].get(c.get("grade"), c.get("grade")))}'
                      f'</div><p>{esc(c.get("statement", ""))}</p><ul>'
                      + "".join(cite(s) for s in c.get("sources", []))
                      + (f"<li>{esc(t['reasoning'])}: {esc(c['reasoning'])}</li>" if c.get("reasoning") else "")
                      + "</ul></div>")
    ev.append("</section>")
    nav.append(f'<a href="#evidence">{esc(t["evidence"])}</a>')
    sections.append("".join(ev))

    if edition == "print":
        return print_page(meta, sections[1:], nav[1:], counts, t, titles, stamp, issued)
    return (f'<!doctype html>\n<html lang="{esc(meta["lang"])}">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{esc(meta['scope'])} {esc(t['title'])}</title>\n{stamp}\n<style>{CSS}</style>\n</head>\n<body>\n"
            f"<header><h1>{esc(meta['scope'])}</h1><p>{esc(t['title'])} · {esc(t['revision'])} "
            f"<code>{esc(meta['revision'])}</code></p><div class=\"counts\">{''.join(counts)}</div></header>\n"
            f'<div class="layout"><nav aria-label="{esc(t["contents"])}">{"".join(nav)}</nav>\n<main>\n'
            + "\n".join(sections) + "\n</main></div>\n</body>\n</html>\n")


def print_page(meta, sections, nav, counts, t, titles, stamp, issued):
    doc = meta.get("document") or {}
    rows = [(t["prepared_for"], meta.get("prepared_for")), (t["prepared_by"], meta.get("prepared_by")),
            (t["version"], doc.get("version")), (t["issued"], meta.get("issued") or issued),
            (t["classification"], doc.get("classification")), (t["scope"], meta["scope"]),
            (t["revision"], meta["revision"])]
    dl = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in rows if v)
    na = meta.get("not_applicable") or {}
    cover = (f'<section class="cover"><h1>{esc(meta["scope"])}</h1><p class="subtitle">{esc(t["title"])}</p>'
             f'<dl>{dl}</dl><div class="counts">{"".join(counts)}</div><p class="about">{esc(t["about"])}</p>'
             f"<h3>{esc(t['legend'])}</h3><ul>" + "".join(f"<li>{esc(x).replace('`', '')}</li>" for x in t["legend_lines"])
             + "</ul>" + (f"<h3>{esc(t['not_applicable'])}</h3><ul>"
                          + "".join(f"<li>{esc(titles.get(n, n))}: {esc(r)}</li>" for n, r in na.items()) + "</ul>"
                          if na else "") + "</section>")
    control = ""
    if doc.get("history") or doc.get("approvals"):
        control = '<section class="toc control">'
        if doc.get("history"):
            control += (f"<h2>{esc(t['revision_history'])}</h2><div class=\"table\"><table><thead><tr>"
                        + "".join(f"<th>{esc(h)}</th>" for h in (t["col_version"], t["col_date"], t["col_author"], t["col_desc"]))
                        + "</tr></thead><tbody>"
                        + "".join(f"<tr><td>{esc(h.get('version', ''))}</td><td>{esc(h.get('date', ''))}</td>"
                                  f"<td>{esc(h.get('author', ''))}</td><td>{esc(h.get('summary', ''))}</td></tr>"
                                  for h in doc["history"]) + "</tbody></table></div>")
        if doc.get("approvals"):
            control += (f"<h2>{esc(t['approvals'])}</h2><div class=\"table\"><table class=\"approvals\"><thead><tr>"
                        f"<th>{esc(t['col_role_name'])}</th><th>{esc(t['col_sign'])}</th></tr></thead><tbody>"
                        + "".join(f"<tr><td>{esc(a.get('role', ''))}</td><td>{esc(a.get('name', ''))}</td></tr>"
                                  for a in doc["approvals"]) + "</tbody></table></div>")
        control += "</section>"
    toc = f'<section class="toc"><h2>{esc(t["contents"])}</h2><ol>' + "".join(f"<li>{a}</li>" for a in nav) + "</ol></section>"
    label = f"{meta['scope']} — {t['title']}"
    if doc.get("version"):
        label += f" {t['version']} {doc['version']}"
    running = css_string(label)
    marking = css_string(doc.get("classification") or "")
    return (f'<!doctype html>\n<html lang="{esc(meta["lang"])}" data-theme="light">\n<head>\n<meta charset="utf-8">\n'
            f"<title>{esc(meta['scope'])} {esc(t['title'])}</title>\n{stamp}\n"
            f"<style>{CSS}\n{PRINT_CSS.replace('%(running)s', running).replace('%(marking)s', marking)}</style>\n"
            f"</head>\n<body class=\"print\">\n"
            f"<main>\n{cover}\n{control}\n{toc}\n" + "\n".join(sections) + "\n</main>\n</body>\n</html>\n")
