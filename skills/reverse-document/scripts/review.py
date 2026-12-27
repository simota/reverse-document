"""The implementation review: review.md and review.html, from the findings and review passes in the ledger.

  reviews   L-NNN  one lens applied to part of the surface: what was examined and what came of it
  findings  R-NNN  one design or implementation defect, with the scenario that shows it

The format and the lenses are in reference/review.md.
"""
import report
from generated import table
from labels import revision_rows, source_ref

LENSES = ("correctness", "consistency", "state", "data", "concurrency", "failure", "access", "interface", "structure",
          "operation")
KINDS = ("design", "implementation")
SEVERITIES = ("high", "medium", "low")
CONFIDENCES = ("confirmed", "suspected")
REVIEW_TEXT = ("lens", "examined")
FINDING_TEXT = ("title", "kind", "lens", "severity", "confidence", "problem", "scenario", "impact", "refutation",
                "proposal", "open")
FINDING_REQUIRED = ("title", "problem", "scenario", "impact", "refutation", "proposal")
DETAILS = ("problem", "scenario", "impact", "refutation", "open", "proposal")
FILES = ("review.md", "review.html")

CSS = """
.review-note{max-width:none;color:var(--ink-2)}
.finding h3{margin:0 0 8px}
.finding dl{display:grid;grid-template-columns:9em minmax(0,1fr);gap:8px 16px;margin:14px 0 0}
.finding dt{font-size:13px;font-weight:700;color:var(--ink-2)}.finding dd{margin:0;max-width:46em}
.finding dd ul{border:0;margin:0;padding:0 0 0 18px}
.sev{display:inline-block;border-radius:4px;padding:0 8px;font-size:12px;font-weight:700;border:1px solid currentColor;white-space:nowrap}
.sev.high{color:var(--conflict);background:var(--conflict-bg)}
.sev.medium{color:var(--unrecorded);background:var(--unrecorded-bg)}
.sev.low{color:var(--gap);background:var(--gap-bg)}
.stat.high{--c:var(--conflict)}.stat.medium{--c:var(--unrecorded)}.stat.low{--c:var(--gap)}
@media (max-width:650px){.finding dl{grid-template-columns:minmax(0,1fr);gap:2px}.finding dd{margin-bottom:10px}}
@media print{.finding{break-inside:avoid}}
"""


def recorded(data):
    return bool(data.get("reviews") or data.get("findings"))


def paths(data):
    return list(FILES) if recorded(data) else []


def missing(data):
    """Problems of a finished restoration that neither holds a review nor says why it has none."""
    if recorded(data) or str(data.get("meta", {}).get("review_skipped") or "").strip():
        return []
    return ["the implementation review is not recorded; do the REVIEW phase (reference/review.md), "
            "or give the reason in meta.review_skipped"]


def named(entry):
    for field in ("statement", "summary", "question", "label", "name"):
        if entry.get(field):
            return " ".join(str(entry[field]).split())
    return ""


def subjects(data):
    """Every ledger entry a finding can concern: claims, conflicts, gaps and model elements, by id."""
    skipped = {"meta", "inventory", "sources", "reviews", "findings"}
    return {e["id"]: e for key, entries in data.items() if key not in skipped for e in entries}


def check(data, sources, implementation_kinds):
    """Problems with the recorded review, and the source ids its findings cite."""
    problems, used = [], set()
    if not recorded(data):
        return problems, used
    if data["meta"].get("review_skipped"):
        problems.append("meta.review_skipped is set, but the ledger holds a review; remove one")
    reviews, findings = data.get("reviews", []), data.get("findings", [])
    inventory = {i["id"]: i for i in data.get("inventory", [])}

    def one_of(entry, field, allowed):
        if entry.get(field) not in allowed:
            problems.append(f"{entry['id']}: {field} must be one of {allowed}")

    def text(entry, field, why=""):
        if not str(entry.get(field) or "").strip():
            problems.append(f"{entry['id']}: no {field}{why}")

    examined = set()
    for entry in reviews:
        one_of(entry, "lens", LENSES)
        text(entry, "examined")
        for iid in entry.get("covers") or []:
            if iid not in inventory:
                problems.append(f"{entry['id']}: covers unknown inventory item {iid}")
            examined.add(iid)
    applied = {r.get("lens") for r in reviews}
    problems += [f"the review has no pass for the lens {lens!r}; apply it, or record in examined why it finds nothing "
                 "to apply to" for lens in LENSES if lens not in applied]
    problems += [f"{iid} ({i.get('kind')} {i.get('name')}): no review pass covers it"
                 for iid, i in inventory.items() if i.get("out_of_scope") is None and iid not in examined]

    known, raised = subjects(data), set()
    for finding in findings:
        fid = finding["id"]
        for field, allowed in (("kind", KINDS), ("lens", LENSES), ("severity", SEVERITIES),
                               ("confidence", CONFIDENCES)):
            one_of(finding, field, allowed)
        for field in FINDING_REQUIRED:
            text(finding, field)
        if finding.get("confidence") == "suspected":
            text(finding, "open", "; a suspected finding says what would settle it")
        refs = finding.get("sources") or []
        used.update(refs)
        unknown = [s for s in refs if s not in sources]
        if unknown:
            problems.append(f"{fid}: unknown sources {unknown}")
        if not any(s in sources and sources[s].get("kind") in implementation_kinds
                   and sources[s].get("side") != "base" for s in refs):
            problems.append(f"{fid}: needs implementation evidence at the target revision")
        concerns = finding.get("concerns") or []
        raised.update(concerns)
        if not concerns:
            problems.append(f"{fid}: concerns names no claim, conflict, gap or model element")
        problems += [f"{fid}: concerns unknown entry {c}" for c in concerns if c not in known]
    problems += [f"{d['id']}: read as a bug, but no finding concerns it" for d in data.get("conflicts", [])
                 if d.get("reading") == "bug" and d["id"] not in raised]
    return problems, used


def ordered(findings):
    rank = {s: n for n, s in enumerate(SEVERITIES)}
    certain = {c: n for n, c in enumerate(CONFIDENCES)}
    return sorted(findings, key=lambda f: (rank.get(f.get("severity"), len(rank)),
                                           certain.get(f.get("confidence"), len(certain)), f["id"]))


def label(t, group, value):
    return t[group].get(value, value or "—")


def classification(finding, t):
    return [label(t, "severities", finding.get("severity")), label(t, "finding_kinds", finding.get("kind")),
            label(t, "lenses", finding.get("lens")), label(t, "confidences", finding.get("confidence"))]


def lens_rows(data, t):
    """[lens, what was examined, inventory items covered, findings] for each lens."""
    rows = []
    for lens in LENSES:
        passes = [r for r in data.get("reviews", []) if r.get("lens") == lens]
        rows.append([t["lenses"][lens], " ".join(" ".join(str(r.get("examined") or "").split()) for r in passes),
                     len({i for r in passes for i in r.get("covers") or []}),
                     ", ".join(f["id"] for f in ordered(data.get("findings", [])) if f.get("lens") == lens)])
    return rows


def excluded(data):
    return [i for i in data.get("inventory", []) if i.get("out_of_scope") is not None]


def flat(value):
    return " ".join(str(value or "").split())


def markdown(data, t, stamp):
    meta, findings = data["meta"], ordered(data.get("findings", []))
    sources, known = {s["id"]: s for s in data["sources"]}, subjects(data)
    out = [f"# {t['review_title']}", "", stamp, f"<!-- {t['generated']} -->", "", t["review_about"], "",
           f"- {t['scope']}: {flat(meta['scope'])}", *(f"- {name}: `{sha}`" for name, sha in revision_rows(meta, t)),
           "", f"## {t['finding_list']}", ""]
    if findings:
        out += table(["ID", t["finding_title"], t["severity"], t["col_kind_of"], t["lens"], t["confidence"]],
                     [[f["id"], flat(f.get("title")), *classification(f, t)] for f in findings])
    else:
        out.append(t["no_findings"])
    for f in findings:
        out += ["", f"### {f['id']} {flat(f.get('title'))}", "", "- " + " / ".join(classification(f, t))]
        out += [f"- {t['finding_fields'][field]}: {flat(f[field])}" for field in DETAILS if f.get(field)]
        out += [f"- {t['concerns']}: {c} {named(known.get(c, {}))}".rstrip() for c in f.get("concerns") or []]
        for sid in f.get("sources") or []:
            s = sources.get(sid, {})
            out.append(f"- {t['sources']}: `{sid}` {s.get('kind')} `{source_ref(s, meta, t)}`: “{flat(s.get('quote'))}”")
    out += ["", f"## {t['review_coverage']}", ""]
    out += table([t["lens"], t["examined"], t["examined_items"], t["findings"]], lens_rows(data, t))
    if excluded(data):
        out += ["", f"### {t['not_reviewed']}", ""]
        out += [f"- {i['id']} {i.get('kind')} {flat(i.get('name'))}: {flat(i['out_of_scope'])}" for i in excluded(data)]
    if limits := report.collection_limits(meta):
        out += ["", f"### {t['collection_limits']}", "", *(f"- {flat(item)}" for item in limits)]
    return "\n".join(out) + "\n"


class ReportLinks(report.Context):
    """Tags in a finding open the entry in report.html, beside this page."""

    def badge(self, tid, unsure=False, anchor=None, *, linked=True):
        return super().badge(tid, unsure, anchor, linked=linked).replace('href="#', 'href="report.html#', 1)


def html_page(data, t, stamp, pal=None, logo=None):
    esc, meta, findings = report.esc, data["meta"], ordered(data.get("findings", []))
    sources, known = {s["id"]: s for s in data["sources"]}, subjects(data)
    ctx = ReportLinks(*({e["id"]: e for e in data[key]} for key in ("claims", "conflicts", "gaps")), {}, set(), t)

    def prose(value):
        return report.inline(flat(value), ctx)

    def severity(f):
        value = f.get("severity")
        return f'<span class="sev {esc(value)}">{esc(label(t, "severities", value))}</span>'

    def grid(head, rows):
        return (f'<div class="table" tabindex="0" role="region" aria-label="{esc(t["table_region"])}"><table><thead><tr>'
                + "".join(f'<th scope="col">{esc(h)}</th>' for h in head) + "</tr></thead><tbody>"
                + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
                + "</tbody></table></div>")

    def reference(fid):
        return f'<a class="identifier" href="#{esc(fid)}">{esc(fid)}</a>'

    def concern(cid):
        badge = (ctx.badge(cid, ctx.claims.get(cid, {}).get("grade") in report.UNRECORDED) if cid[0] in "CDG"
                 else f"<code>{esc(cid)}</code>")
        return f"<li>{badge} {esc(named(known.get(cid, {})))}</li>"

    def source(sid):
        s = sources.get(sid, {})
        return (f'<li><code>{esc(sid)}</code> {esc(s.get("kind"))} <code>{esc(source_ref(s, meta, t))}</code> '
                f'<span class="quote">“{esc(flat(s.get("quote")))}”</span></li>')

    def entry(f):
        rows = [(t["finding_fields"][field], prose(f[field])) for field in DETAILS if f.get(field)]
        rows += [(t["concerns"], "<ul>" + "".join(map(concern, f.get("concerns") or [])) + "</ul>"),
                 (t["sources"], "<ul>" + "".join(map(source, f.get("sources") or [])) + "</ul>")]
        return (f'<article class="entry finding" id="{esc(f["id"])}"><h3>{esc(f["id"])} {prose(f.get("title"))}</h3>'
                f'{severity(f)} {esc(" / ".join(classification(f, t)[1:]))}<dl>'
                + "".join(f"<dt>{esc(name)}</dt><dd>{value}</dd>" for name, value in rows) + "</dl></article>")

    counts = "".join(f'<div class="stat {s}"><b>{sum(1 for f in findings if f.get("severity") == s)}</b> '
                     f'{esc(t["severities"][s])}</div>' for s in SEVERITIES)
    listing = (grid(["ID", t["finding_title"], t["severity"], t["col_kind_of"], t["lens"], t["confidence"]],
                    [[reference(f["id"]), prose(f.get("title")), severity(f), *map(esc, classification(f, t)[1:])]
                     for f in findings]) if findings else f'<p class="empty">{esc(t["no_findings"])}</p>')
    coverage = grid([t["lens"], t["examined"], t["examined_items"], t["findings"]],
                    [[esc(lens), prose(text), count, " ".join(reference(i) for i in ids.split(", ") if i)]
                     for lens, text, count, ids in lens_rows(data, t)])
    if excluded(data):
        coverage += (f'<h3>{esc(t["not_reviewed"])}</h3><ul>' + "".join(
            f'<li>{esc(i["id"])} {esc(i.get("kind"))} <code>{esc(i.get("name"))}</code>: {esc(i["out_of_scope"])}</li>'
            for i in excluded(data)) + "</ul>")
    coverage += report.limitations_section(meta, t)
    sections = [("list", t["finding_list"], f'<div class="counts">{counts}</div>{listing}')]
    if findings:
        sections.append(("details", t["finding_details"], "".join(map(entry, findings))))
    sections.append(("coverage", t["review_coverage"], coverage))
    title = meta.get("title") or meta["scope"]
    revisions = "".join(f'<p class="meta">{esc(name)} <code>{esc(sha)}</code></p>' for name, sha in revision_rows(meta, t))
    nav = "".join(f'<a href="#{sid}">{esc(name)}</a>' for sid, name, _ in sections)
    return (f'<!doctype html>\n<html lang="{esc(meta["lang"])}">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{esc(title)} {esc(t["review_title"])}</title>\n{stamp}\n'
            f"<style>{report.CSS}{CSS}{report.brand_css(pal)}</style>\n</head>\n<body>\n"
            f'<header><div class="inner">{report.logo_html(logo, report.brand_name(meta))}'
            f'<p class="kicker">{esc(t["review_title"])}</p><h1>{esc(title)}</h1>{revisions}'
            f'<p class="review-note">{esc(t["review_about"])}</p></div></header>\n'
            f'<div class="layout"><nav aria-label="{esc(t["contents"])}"><h2>{esc(t["contents"])}</h2>{nav}'
            f'<a href="report.html">{esc(t["report"])}</a></nav>\n<main>\n'
            + "\n".join(f'<section class="doc" id="{sid}"><h2>{esc(name)}</h2>{body}</section>'
                        for sid, name, body in sections)
            + "\n</main></div>\n</body>\n</html>\n")
