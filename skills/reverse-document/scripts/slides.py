"""slides.html: a 16:9 summary deck for the client, from the same ledger.

It is written for the client's business side: the purpose, the context, what the
system does, business rules, how the screens connect and each screen's items.
In change mode the purpose and context come first, then the changes grouped by the
business-facing document that holds them (DELTA_DOCS); claims of technical documents
(interfaces, data model, database, glossary) stay in the specification. Conflicts and
gaps with a reader-facing statement are listed as observations, never as questions.
Statements and model elements carry their evidence qualifications. Screen items fill a slide by their estimated
height, shared out evenly, so long text continues on the next slide instead of
running off it, and screens small enough share a slide.
Text is escaped; the page runs no script and loads nothing from the network.
"""
import html
import math
import re

from labels import TITLES, revision_rows
from report import CSS as BASE_CSS, COVER_ART, Context, brand_css, brand_name, edition_nav, inline, limitations_link, logo_html, tags_in, to_html

PURPOSE_HEIGHT = 480
FIGURE_WIDTH = 1136
FIGURE_SCALE = 0.8
FLOW_BOX = (FIGURE_WIDTH, 480)
FEATURES_HEIGHT = 440
ITEMS_HEIGHT = 430
SHOT_LINE = 40
NEXT_LINE = 22
SHOT_HEIGHT = 440
FLOW_LIST_HEIGHT = 470
FLOW_LIST_SHRINK = 0.8
SHORT_COLUMN = 10
CARD_LINES = 1.8
AGENDA_ROWS = 7
SCREENS_HEIGHT = 470
# The documents whose change claims a business reader acts on, in the order the deck shows them.
# A screens claim appears only with its previous behaviour: what a screen shows now is on its own slide.
DELTA_DOCS = ("requirements", "rules", "history", "screens", "non-functional", "decisions")
SHORT_REVISION = 12
HEADING_LINE = 30  # full-width characters a slide heading holds on one line
POINT_LINE = 52
ROOMY_LINE = 40
ROOMY_LINES = 10
# Documents whose slides show their own written passages: a requirement cites rules kept in other documents,
# so the requirement's own claims alone leave its main flow out.
PROSE_DOCS = ("requirements",)

SLIDE_CSS = """@page{size:338.67mm 190.5mm;margin:0}
body.deck{background:var(--bg);margin:0;padding:24px 0}
.slide{container-type:inline-size;width:min(1280px,calc(100vw - 32px));aspect-ratio:16/9;margin:0 auto 24px;background:#fff;
color:#16191f;position:relative;overflow:hidden;box-shadow:0 2px 12px rgba(16,24,40,.12);border-radius:10px}
.slide .in{--u:calc(100cqw / 1280);position:absolute;inset:0;padding:calc(var(--u)*64) calc(var(--u)*72) calc(var(--u)*72);
display:flex;flex-direction:column;font-size:calc(var(--u)*20);line-height:1.6}
.slide h1,.slide h2,.slide h3{word-break:auto-phrase}
.slide h2{font-size:calc(var(--u)*36);line-height:1.25;margin:0 0 calc(var(--u)*8);letter-spacing:-.025em}
.slide .kick{display:flex;align-items:center;gap:calc(var(--u)*12);color:var(--accent);font-weight:700;font-size:calc(var(--u)*15);letter-spacing:.08em;margin:0 0 calc(var(--u)*10)}
.slide .kick::before{content:"";width:calc(var(--u)*30);height:calc(var(--u)*3);background:var(--brand)}
.slide .body{flex:1;min-height:0;display:flex;flex-direction:column}
.slide footer{position:absolute;left:calc(var(--u)*72);right:calc(var(--u)*72);bottom:calc(var(--u)*26);display:flex;gap:calc(var(--u)*16);
font-size:calc(var(--u)*12);color:#5f6775;border-top:1px solid #e3e6eb;padding-top:calc(var(--u)*10)}
.slide footer .mark{color:#b42318;font-weight:700}.slide footer .pg{margin-left:auto;font-variant-numeric:tabular-nums}
.slide.cover .in{justify-content:center;padding-right:42%;overflow-wrap:anywhere}
.slide.cover .cover-art{position:absolute;inset:0 0 0 64%}
.slide.cover .brandmark{align-self:flex-start;margin-bottom:auto;max-height:calc(var(--u)*56);max-width:calc(var(--u)*320)}
.slide.cover .brandmark.wordmark{font-size:calc(var(--u)*26);font-weight:800;color:var(--accent)}
.slide.cover h1{font-size:calc(var(--u)*62);line-height:1.18;letter-spacing:-.045em;margin:auto 0 calc(var(--u)*14);text-wrap:balance}
.slide.cover .sub{font-size:calc(var(--u)*24);font-weight:600;color:var(--accent);margin:0 0 auto}
.slide.cover dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:calc(var(--u)*6) calc(var(--u)*28);margin:calc(var(--u)*32) 0 0;
padding-top:calc(var(--u)*16);border-top:1px solid var(--line-2);font-size:calc(var(--u)*17)}
.slide.cover dl:empty{display:none}
.slide.cover dt{color:#5f6775}.slide.cover dd{margin:0;font-weight:600}
.points{list-style:none;padding:0;margin:0 0 calc(var(--u)*12);display:grid;gap:calc(var(--u)*14)}
.points li{max-width:none;padding:calc(var(--u)*14) calc(var(--u)*20);background:var(--accent-soft);border-radius:calc(var(--u)*10);border-left:calc(var(--u)*4) solid var(--brand)}
.changes{list-style:none;padding:0;margin:0;display:grid;gap:calc(var(--u)*12)}
.changes li{max-width:none;margin:0;padding:calc(var(--u)*12) calc(var(--u)*16);
border:1px solid var(--line-2);border-radius:calc(var(--u)*8)}
.change-head{display:flex;align-items:center;justify-content:space-between;gap:12px}
.delta-kind{font-size:calc(var(--u)*15);color:var(--accent)}
.change-source{display:none}
.changes dl{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));margin:calc(var(--u)*6) 0 0;gap:calc(var(--u)*16)}
.changes dl>div{min-width:0}.changes dl>div:only-child{grid-column:1/-1}
.changes dt{font-size:calc(var(--u)*14);font-weight:700;color:var(--muted)}
.changes dd{margin:0;font-size:calc(var(--u)*18);line-height:1.45;overflow-wrap:anywhere}
.changes .current{padding-inline-start:calc(var(--u)*12);border-inline-start:3px solid var(--brand)}
.changes .current dt{color:var(--accent)}.changes .current dd{font-weight:600}
.changes .said{margin:calc(var(--u)*4) 0 0;font-size:calc(var(--u)*18);line-height:1.45;font-weight:600;overflow-wrap:anywhere;max-width:none}
.features .c-feature{width:26%}.features .c-screens{width:28%}.features td:last-child{color:#3d4451}
.features .lbl{display:block;color:var(--accent);font-size:calc(var(--u)*12);font-weight:700;letter-spacing:.06em}
.chip{display:inline-block;font-size:calc(var(--u)*12);font-weight:700;border-radius:999px;padding:0 calc(var(--u)*10);
margin-left:calc(var(--u)*8);vertical-align:calc(var(--u)*2);line-height:1.7;white-space:nowrap}
.chip.unrecorded{color:#8a4b00;background:#fff4e0}.chip.conflict{color:#b42318;background:#fdecea}.chip.gap{color:#4b5563;background:#f1f2f4}
.fig{flex:1;min-height:0;display:flex;align-items:center;justify-content:center}
.fig svg{width:100%;height:100%}
.split{display:grid;grid-template-columns:1fr 1.7fr;gap:calc(var(--u)*32);flex:1;min-height:0}
.stack{display:grid;gap:calc(var(--u)*16)}
.panel h3{font-size:calc(var(--u)*20);margin:0 0 calc(var(--u)*8);border:none;padding:0}
.panel .split{flex:none}.panel .facts{margin:0}
.shotted{display:grid;grid-template-columns:auto minmax(0,1fr);gap:calc(var(--u)*36);flex:1;min-height:0;align-items:start}
.shotted .phone{display:block;width:auto;height:auto;max-height:calc(var(--u)*430);max-width:calc(var(--u)*420);
border:1px solid #e3e6eb;border-radius:calc(var(--u)*14);box-shadow:0 calc(var(--u)*6) calc(var(--u)*20) rgba(22,25,31,.12)}
.facts{display:grid;grid-template-columns:max-content 1fr;gap:calc(var(--u)*6) calc(var(--u)*18);margin:0 0 calc(var(--u)*18);font-size:calc(var(--u)*16)}
.slide code{overflow-wrap:anywhere}
.facts dt{color:#5f6775}.facts dd{margin:0}.facts code{font-size:calc(var(--u)*15)}
.items{width:100%;table-layout:fixed;border-collapse:collapse;font-size:calc(var(--u)*15);line-height:1.5}
.items .c-name{width:28%}.items .c-kind{width:15%}
.items th{background:var(--accent-soft);color:var(--ink);font-size:calc(var(--u)*12.5);text-align:left;padding:calc(var(--u)*8) calc(var(--u)*12)}
.items td{padding:calc(var(--u)*8) calc(var(--u)*12);border-bottom:1px solid #e3e6eb;vertical-align:top}
.items td:first-child{font-weight:600}
.items.compact{font-size:calc(var(--u)*14);line-height:1.4}.items.compact td{padding:calc(var(--u)*6) calc(var(--u)*10)}
.items.compact th{padding:calc(var(--u)*6) calc(var(--u)*10)}
.kind{display:inline-block;white-space:nowrap;font-size:calc(var(--u)*12);color:#3d4451;background:#f1f3f6;border-radius:calc(var(--u)*4);padding:0 calc(var(--u)*8)}
.next{margin-top:calc(var(--u)*16);font-size:calc(var(--u)*15);color:#3d4451}.next b{color:#16191f}
.facts .next .to{display:block}
.slide .lead{font-size:calc(var(--u)*27);font-weight:700;line-height:1.45;margin:calc(var(--u)*6) 0 calc(var(--u)*20);
color:#16191f;max-width:none;text-wrap:pretty}
.told{flex:1;min-height:0;display:flex;flex-direction:column;gap:calc(var(--u)*18);font-size:calc(var(--u)*22)}
.told li,.told p,.told blockquote{font-size:calc(var(--u)*22);line-height:1.55}
.told p{margin:0;max-width:none}.told ul,.told ol{margin:0;padding-left:1.2em;display:grid;gap:calc(var(--u)*8)}
.told li{max-width:none;margin:0}.told strong{color:var(--accent)}
.agenda{margin:0;padding:0;list-style:none;display:grid;grid-auto-flow:column;gap:calc(var(--u)*10) calc(var(--u)*40);font-size:calc(var(--u)*20)}
.agenda li{margin:0;max-width:none;display:flex;gap:calc(var(--u)*12);align-items:baseline}
.agenda li::before{content:attr(data-page);min-width:1.4em;color:var(--accent);font-weight:800;font-size:calc(var(--u)*16)}
.marks{margin-top:calc(var(--u)*28);padding:calc(var(--u)*14) calc(var(--u)*18);background:#f6f7f9;border-radius:calc(var(--u)*8);
font-size:calc(var(--u)*15);color:#3d4451}
.marks p{margin:0;max-width:none}.marks p:first-child{font-weight:700;color:#16191f;margin-bottom:calc(var(--u)*8)}
.marks dl{display:grid;grid-template-columns:max-content 1fr;gap:calc(var(--u)*6) calc(var(--u)*12);margin:0 0 calc(var(--u)*8)}
.marks dt{margin:0}.marks dd{margin:0}.marks .chip{margin-left:0}
.told .shots{display:flex;justify-content:center;align-items:flex-start;gap:calc(var(--u)*44);flex:none}
.told .shots figure{margin:0;flex:none;display:flex;flex-direction:column;align-items:center;gap:calc(var(--u)*10)}
.told .shots img{display:block;width:auto;height:calc(var(--u)*320);border:1px solid #e3e6eb;border-radius:calc(var(--u)*14);
box-shadow:0 calc(var(--u)*6) calc(var(--u)*20) rgba(22,25,31,.12)}
.told .shots figcaption{display:block;font-size:calc(var(--u)*16);font-weight:700;color:#16191f;text-align:center}
.told .beside{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:calc(var(--u)*44);align-items:start}
.told .beside .shots{flex:none}
.told th .chip{margin-left:calc(var(--u)*6)}
.screen-list{margin-top:calc(var(--u)*24)}
.told ul{list-style:none;padding:0;gap:calc(var(--u)*12)}
.told ul li{padding:calc(var(--u)*14) calc(var(--u)*22);background:var(--accent-soft);border-left:calc(var(--u)*4) solid var(--brand);
border-radius:calc(var(--u)*10)}
.told .nowrap{white-space:nowrap}
.told ol{list-style:none;padding:0;counter-reset:step;gap:calc(var(--u)*12)}
.told ol li{counter-increment:step;display:flex;gap:calc(var(--u)*14);padding:calc(var(--u)*14) calc(var(--u)*22);
background:var(--accent-soft);border-left:calc(var(--u)*4) solid var(--brand);border-radius:calc(var(--u)*10)}
.told ol li::before{content:counter(step);font-weight:800;color:var(--accent);flex:none}
.glue{white-space:nowrap}
.told.roomy li,.told.roomy p,.told.roomy blockquote{font-size:calc(var(--u)*26)}.told.roomy ul,.told.roomy ol{gap:calc(var(--u)*20)}
.told.roomy ul li,.told.roomy ol li{padding:calc(var(--u)*26) calc(var(--u)*30)}
.told .table{margin:0;border:0;border-radius:0;overflow:visible}
.told table{width:100%;border-collapse:collapse;font-size:calc(var(--u)*18);line-height:1.45}
.told th{background:var(--accent-soft);color:var(--ink);text-align:left;font-size:calc(var(--u)*14);padding:calc(var(--u)*8) calc(var(--u)*12)}
.told td{padding:calc(var(--u)*8) calc(var(--u)*12);border-bottom:1px solid #e3e6eb;vertical-align:top}
.told td:first-child{font-weight:700;white-space:nowrap}
.told figure{margin:0;padding:0;border:0;background:none;flex:1;min-height:0;display:flex;align-items:center;justify-content:center}
.told figure svg{width:100%;height:100%;max-height:calc(var(--u)*400)}.told figcaption{display:none}
.told blockquote{margin:0;padding:calc(var(--u)*12) calc(var(--u)*18);background:var(--accent-soft);border-left:calc(var(--u)*4) solid var(--brand);border-radius:calc(var(--u)*8)}
.slide-table,.chip-ending{display:contents}
@media screen{
.change-source{display:inline-flex;align-items:center;min-height:32px;color:var(--accent);font-size:14px}
body.deck{padding-top:0}.deck main{padding:0}
.deck-page,.deck-index{width:min(1280px,calc(100% - 32px));margin:auto}
.deck-page .slide{width:100%;margin-bottom:0}
.deck-tools,.deck-index{position:static;max-height:none;overflow:visible;white-space:normal;border:0}
.deck-tools{display:flex;align-items:center;flex-wrap:wrap;gap:4px;padding:8px 0;background:var(--bg);font-size:14px}
.deck-tools a,.deck-index a{display:flex;align-items:center;min-height:44px;padding:6px 12px;border-radius:8px;
border:1px solid transparent;background:transparent;color:var(--accent);font-weight:600;text-decoration:none}
.deck-tools a:hover,.deck-index a:hover{background:var(--accent-soft);color:var(--accent);text-decoration:underline}
.deck-tools a:first-child{background:var(--panel);border-color:var(--line-2)}
.deck-tools .pg{margin-inline:auto 0;color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap}
.deck-index{display:none;padding:clamp(18px,3vw,40px);margin:16px auto;background:var(--panel);border:1px solid var(--line);border-radius:12px}
.deck-index:target{display:block}
.deck-index h2{margin:0 0 16px;font-size:24px}.deck-index ol{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr));gap:0 24px;list-style:none;margin:0;padding:0}
.deck-index li{max-width:none;margin:0;border-top:1px solid var(--line)}
.deck-index a{gap:14px}.deck-index .pg{min-width:2ch;font:600 13px var(--mono);color:var(--muted)}
.deck-page:focus-visible,.deck-index:focus-visible{outline-offset:-2px}
.deck-page .chip{white-space:normal}
.chip-ending{display:inline;white-space:nowrap}
.slide-table{display:block;max-width:100%;overflow-x:auto;overscroll-behavior-x:contain}
.told .table{max-width:100%;overflow-x:auto;overscroll-behavior-x:contain}
.told td:first-child{white-space:normal}
.told figure.unavailable{display:block}
.slide-table:focus-visible,.fig:focus-visible,.told .table:focus-visible,.told figure:focus-visible{outline-offset:-3px}
.deck .edition-switch{width:min(1280px,calc(100% - 32px));margin:16px auto}
}
@media screen and (min-width:1221px){
.deck-page .slide{aspect-ratio:auto}.deck-page .slide .in{position:relative;min-height:calc(var(--u)*720);
padding-bottom:calc(var(--u)*26);overflow-wrap:anywhere}
.deck-page .slide.cover .in{padding-bottom:calc(var(--u)*72)}
.deck-page .slide footer{position:static;margin-top:calc(var(--u)*28);flex-wrap:wrap}
.deck-page .fig svg{max-height:calc(var(--u)*480)}}
@media screen and (max-width:1220px){
body.deck{padding:12px}.slide{width:100%;aspect-ratio:auto;margin:0 0 12px}
.deck-page,.deck-index{width:100%}
.slide .in{--u:1px;position:static;display:block;padding:22px 16px;overflow-wrap:anywhere;font-size:16px}
.slide h2{font-size:24px;margin-bottom:16px}.slide .kick{font-size:12px}
.slide.cover .in{padding:0 16px 22px}.slide.cover .cover-art{position:relative;inset:auto;height:120px;margin:0 -16px 22px}
.slide.cover .brandmark{max-width:100%;max-height:38px;margin-bottom:12px}.slide.cover h1{font-size:32px}
.slide.cover .sub{font-size:18px}.slide.cover dl{font-size:14px;margin-top:20px}
.slide .body{display:block}.split{grid-template-columns:minmax(0,1fr);gap:16px}.shotted{grid-template-columns:minmax(0,1fr);gap:16px}.shotted .phone{max-width:100%}.facts{grid-template-columns:auto minmax(0,1fr)}
.items th,.items td{padding:8px 6px}.items th,.kind,.chip{white-space:normal}.items .c-kind{width:22%}
.chip{margin:2px 0 2px 4px}.fig{display:block;width:100%;overflow:auto}.fig svg{display:block;width:auto;height:auto;margin:0 auto}
.slide footer{position:static;flex-wrap:wrap;margin-top:24px;gap:4px 12px}.slide footer .pg{white-space:nowrap}
.deck .edition-switch{width:100%;margin:0 0 12px}
.slide .body,.split>div,.shotted>div,.told,.told .beside>*{min-width:0}
.told .shots{flex-wrap:wrap;gap:20px;min-width:0;align-items:start}
.told .shots figure{min-width:0;max-width:100%;flex:0 1 auto}
.told .shots img{width:auto;height:auto;max-width:100%;max-height:420px;object-fit:contain}
.told .shots figcaption{max-width:100%;overflow-wrap:anywhere}
.told .beside{grid-template-columns:minmax(0,1fr);gap:20px}
.told table{min-width:32rem;table-layout:auto}
.told td:first-child,.told .nowrap,.glue{white-space:normal}
.told td,.told th,.slide code{overflow-wrap:anywhere}
.told figure:not(.shot){display:block;max-width:100%;overflow-x:auto;overscroll-behavior-x:contain}
.told figure:not(.shot) svg{display:block;width:auto;height:auto;max-width:none;max-height:none;flex:none}
.told figure:not(.shot) figcaption{display:block;margin-top:12px;font-size:14px}
.slide .marks dl{grid-template-columns:minmax(0,1fr);gap:4px}
.slide .marks dd{margin-bottom:8px}
}
@media screen and (min-width:650px) and (max-width:1220px){
.deck .slide .in{padding:32px}.deck .slide.cover .in{padding-right:42%;min-height:300px}
.slide.cover .cover-art{position:absolute;inset:0 0 0 64%;margin:0;height:auto}
.slide .split{grid-template-columns:minmax(0,1fr) minmax(0,1.7fr);gap:24px}}
@media screen and (max-width:650px){
.changes dl{grid-template-columns:minmax(0,1fr);gap:10px}.changes dd{font-size:16px}.change-source{min-height:44px}
.agenda{grid-auto-flow:row;grid-template-columns:minmax(0,1fr);grid-template-rows:none!important;gap:12px;font-size:17px}
.told,.told li,.told p,.told blockquote,.told.roomy li,.told.roomy p,.told.roomy blockquote{font-size:17px}
.slide .lead{font-size:21px}.told .shots{display:grid;grid-template-columns:minmax(0,1fr)}
.told .shots figure{width:100%}.told ul li,.told ol li{padding:12px 14px}
.slide-table>.items{min-width:26rem}}
@media print{body.deck{background:#fff;padding:0}.deck main{padding:0}.deck-page{display:contents}
.deck-tools,.deck-index{display:none}.slide{width:100vw;margin:0;box-shadow:none;border-radius:0;break-after:page}}"""


def esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def prose(value):
    """Escaped text whose `code spans` show as code instead of as backticks."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(value))


def glued(text, chips):
    """The text with its chips, the last characters held to the chips so that a chip never starts a line alone."""
    text = str(text or "")
    if not chips or len(text) < 2 or "`" in text[-2:]:
        return prose(text) + chips
    return f'{prose(text[:-2])}<span class="glue">{prose(text[-2:])}{chips}</span>'


def lines(text, per_line):
    """Lines a text takes at per_line full-width characters; Latin letters and digits count a little over half."""
    width = sum(1 if ord(ch) > 0x2E7F else 0.55 for ch in str(text or ""))
    return max(1, math.ceil(width / per_line))


def _pack(heights, budget):
    pages, used = [[]], 0
    for i, h in enumerate(heights):
        if pages[-1] and used + h > budget:
            pages.append([])
            used = 0
        pages[-1].append(i)
        used += h
    return pages


def fill(entries, height, budget):
    """Slides of entries in as few slides as their estimated heights allow, shared out evenly so that
    no slide is left with a stray entry; one entry always fits."""
    heights = [height(entry) for entry in entries]
    count = len(_pack(heights, budget))
    # Only groups that fit on one slide can influence its balanced height.
    sums = set()
    for start in range(len(heights)):
        for end in range(start, len(heights)):
            used = sum(heights[start:end + 1])
            if used > budget:
                break
            sums.add(used)
    even = next((s for s in sorted(sums) if len(_pack(heights, s)) == count), budget)
    return [[entries[i] for i in page] for page in _pack(heights, even)]


def compact_height(item, label=""):
    """A row of the compact item table set beside a screen capture."""
    return 12 + 19.6 * max(lines(item.get("name"), 12), lines(f'{item.get("spec") or ""}{chip_room(label)}', 28))


def item_height(item, label=""):
    """A row of a screen's item table; label is the text of the chip after its rule, if it has one."""
    return 18 + 22.5 * max(lines(item.get("name"), 11), lines(f'{item.get("spec") or ""}{chip_room(label)}', 26))


def figure_height(svg):
    """The height a diagram takes at FIGURE_SCALE of the size it fits the slide's width at."""
    found = re.search(r'width="(\d+(?:\.\d+)?)" height="(\d+(?:\.\d+)?)"', svg)
    w, h = map(float, found.groups()) if found else (FIGURE_WIDTH, PURPOSE_HEIGHT)
    return h * min(1, FIGURE_WIDTH / w) * FIGURE_SCALE


def chip_room(label):
    """The full-width characters a chip after a text takes, its padding and margin included."""
    return "　" * (round(len(label) * 0.8) + 2) if label else ""


def purpose_height(claim, label=""):
    """A point on a slide; label is the text of the chip after it, if it has one. A line holds 54.6 full-width
    characters; POINT_LINE leaves room for line-breaking rules that move a character to the next line."""
    return 42 + 32 * lines(claim["statement"] + chip_room(label), POINT_LINE)


def feature_height(f, label=""):
    """A row of the feature table; label is the text of the chip after the feature's name, if it has one."""
    room = "　" * (round(len(label) * 0.8) + 2) if label else ""
    return 18 + max(18 + 22.5 * lines(f'{f["name"]}{room}', 16),
                    22.5 * lines(f.get("description"), 31), 22.5 * lines(f.get("_screens"), 18))


def next_lines(nxt):
    """Lines of a screen's transitions, one transition a line, each on its own line of the facts' value column."""
    return sum(lines(to, NEXT_LINE) for to in nxt.split("\n"))


def screen_height(v, nxt, row=item_height):
    left = (26 if v.get("route") else 0) + 6 + 25.6 * lines(v.get("purpose"), 26) + (16 + 24 * next_lines(nxt) if nxt else 0)
    table = 35 + sum(map(row, v.get("items", []))) if v.get("items") else 0
    return 40 + max(left, table) + 16


TAG_TEXT = re.compile(r"\s*\[[CDG]-\d{3,}\??\]")


def passages(docs):
    """{document: [(section heading, text, tag ids)]}: each paragraph or list item of a document that carries a
    tag, its tags taken out, in order. Navigation text, headings, figures and tables are left out."""
    out = {}
    for name, markdown in docs:
        heading, context, found = "", False, out.setdefault(name, [])
        for line in markdown.splitlines():
            text = line.strip()
            if text.startswith("## "):
                heading = text[3:].strip()
            elif text == "<!-- context -->":
                context = True
                continue
            elif text and not context and not text.startswith(("#", "|", "!", "<!--")):
                tags = [tag for tag, _ in tags_in(text)]
                if tags:
                    found.append((heading, TAG_TEXT.sub("", re.sub(r"^[-*]\s+", "", text)).strip(), tags))
            context = False
    return out


def placement(docs):
    """{document: {claim id: (the section heading it is first tagged under, its order in the document)}}."""
    out = {}
    for name, markdown in docs:
        heading, seen = "", out.setdefault(name, {})
        for line in markdown.splitlines():
            if line.startswith("## "):
                heading = line[3:].strip()
                continue
            for tag, _ in tags_in(line):
                seen.setdefault(tag, (heading, len(seen)))
    return out


def reader_regions(fragment, heading, t):
    """Give overflow containers a keyboard stop and a name; print keeps the original table layout."""
    table_name = esc(f'{heading} · {t["table_region"]}')
    diagram_name = esc(f'{heading} · {t["diagram_region"]}')
    fragment = re.sub(r'<div class="fig"(?=[ >])',
                      lambda _: f'<div class="fig" tabindex="0" role="region" aria-label="{diagram_name}"', fragment)
    fragment = re.sub(r'<table class="items(?: [^"]*)?"[^>]*>.*?</table>',
                      lambda match: f'<div class="slide-table" tabindex="0" role="region" '
                                    f'aria-label="{table_name}">{match[0]}</div>', fragment, flags=re.S)
    return fragment


def chip_punctuation(fragment):
    """Keep a qualification and its following punctuation together in the on-screen layout.

    The wrapper has no print box, so the original printed line breaking is retained.
    Apply after table lifting so this does not change how qualifications are grouped.
    """
    return re.sub(r'(<span class="chip [^"]+">[^<]*</span>)([.,;:!?、。，．？！：；]+)',
                  r'<span class="chip-ending">\1\2</span>', fragment)


def deck(data, svgs, images, t, stamp, issued, pal=None, logo=None, flow=(), docs=(), script=None):
    """flow: the screen transition diagram split to fit FLOW_BOX, shown instead of screens.svg when given.
    docs: the hand-written documents as (name, Markdown), whose section headings divide the business slides.
    script: the deck script (deck.md); when given, its slides tell the story and the screens follow as an appendix."""
    # the deck shows no ids and has no evidence section: a box in a diagram drops its link and its tag tooltip
    def unlink(svg):
        return re.sub(r'<a href="#[\w-]+"><title>[^<]*</title>|</a>', "", svg)
    svgs = {name: unlink(svg) for name, svg in svgs.items()}
    flow = [unlink(svg) for svg in flow] or [svgs[name] for name in ("screens.svg",) if name in svgs]
    meta = data["meta"]
    title = meta.get("title") or meta["scope"]
    doc = meta.get("document") or {}
    claims = {c["id"]: c for c in data["claims"]}

    def mark(tags):
        tags = tags or []
        grades = {claims[g]["grade"] for g in tags if g in claims}
        labels = []
        if "inferred" in grades:
            labels.append(("unrecorded", t["grade"]["inferred"]))
        if "implemented" in grades:
            labels.append(("unrecorded", t["deck_implemented"]))
        if any(g.startswith("D-") for g in tags):
            labels.append(("conflict", t["chip_conflict"]))
        if not tags or any(g.startswith("G-") for g in tags):
            labels.append(("gap", t["chip_gap"]))
        return "".join(f'<span class="chip {cls}">{esc(label)}</span>' for cls, label in labels)

    def claim_chip(c):
        return mark([c["id"]])

    def point_height(c):
        return purpose_height(c, re.sub(r"<[^>]+>", "", claim_chip(c)))

    slides = []

    def slide(body, title, kicker):
        head = (f'<p class="kick">{esc(kicker)}</p>' if kicker else "") + f'<h2>{esc(title)}</h2>'
        slides.append(("", title, head + f'<div class="body">{body}</div>'))

    rows = [(t["prepared_for"], meta.get("prepared_for")), (t["prepared_by"], meta.get("prepared_by")),
            (t["version"], doc.get("version")), (t["issued"] if meta.get("issued") else t["generated_on"], meta.get("issued") or issued),
            (t["classification"], doc.get("classification"))]
    # the cover names the version it describes; the full commit IDs are in the specification
    rows.extend((k, v[:SHORT_REVISION]) for k, v in revision_rows(meta, t))
    slides.append(("cover", title, COVER_ART + logo_html(logo, brand_name(meta), "brandmark") + f'<h1>{esc(title)}</h1>'
                            f'<p class="sub">{esc(t["deck"])}</p><dl class="cover-meta">'
                            + "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in rows if v) + "</dl>"))

    screens = {v["id"]: v for v in data.get("screens", [])}
    separator = "、" if meta["lang"] == "ja" else ", "

    class Told(Context):
        """The deck script's tags turn into the chips that qualify a statement, never into links or ids."""
        def tag(self, m):
            tid = f"{m[1]}-{m[2]}"
            return mark([tid]) if tid in claims or m[1] in "DG" else ""

    def told(markdown):
        """One slide per '## ' heading of the deck script: its first paragraph is the message the slide states,
        the rest (a table, a figure from the model, a short list) supports it."""
        drawn = {**svgs, "screens.svg": "".join(flow)} if flow else svgs
        ctx = Told(claims, {}, {}, drawn, (), t, images)
        # a tag sits after its text: the space before it goes with it, and a repeated chip shows once
        markdown = re.sub(r"[ \t]+(?=\[[CDG]-\d{3,}\??\])", "", markdown)

        def once(fragment):
            return re.sub(r'(<span class="chip [^"]+">[^<]*</span>)(?=.*?\1)', "", fragment)
        start = len(slides)
        for part in re.split(r"(?m)^## ", markdown)[1:]:
            heading, _, rest = part.partition("\n")
            rows = rest.strip("\n").split("\n")
            lead, i = [], 0
            while i < len(rows) and not rows[i].strip():
                i += 1
            while (i < len(rows) and rows[i].strip()
                   and not rows[i].lstrip().startswith(("|", "- ", "* ", "!", ">", "<!--"))):
                lead.append(rows[i].strip())
                i += 1
            message = f'<p class="lead">{once(inline(" ".join(lead), ctx))}</p>' if lead else ""
            body = [line for line in rows[i:] if line.strip() and not line.lstrip().startswith("<!--")]
            words = [line for line in body if not line.lstrip().startswith("!")]
            only_text = not any(line.lstrip().startswith("|") for line in body)
            items = sum(1 for line in words if re.match(r"\s*(?:[-*]|\d+\.)\s", line))
            short = sum(lines(TAG_TEXT.sub("", line), ROOMY_LINE) for line in words) + CARD_LINES * items <= ROOMY_LINES
            room = " roomy" if words and only_text and short else ""
            supports = re.sub(r'(?:<p>)?((?:<figure class="shot">.*?</figure>\s*)+)((?:<span class="chip [^"]+">[^<]*</span>)*)'
                              r'(?:</p>)?', captures, to_html(chr(10).join(rows[i:]), ctx), flags=re.S)
            supports = re.sub(r'^(<[uo]l>.*?</[uo]l>)\s*(<div class="shots">(?:(?!</figure>).)*</figure>\s*</div>)$',
                              r'<div class="beside">\1\2</div>', lift(supports), flags=re.S)
            slide(message + f'<div class="told{room}">{supports}</div>', heading.strip(), "")
        agenda(start)

    def captures(m):
        """A run of screen captures side by side; the chips that qualify them close the last caption."""
        figures = m[1].rstrip()
        if m[2]:
            at = figures.rindex("</figcaption>")
            figures = figures[:at] + m[2] + figures[at:]
        return f'<div class="shots">{figures}</div>'

    def lift(fragment):
        """A chip that ends every cell of a table column says the same of each row; it is shown once, in the
        column's heading."""
        def table(m):
            head, body = m[1], m[2]
            rows = [re.findall(r"<td>(.*?)</td>", r, flags=re.S) for r in re.findall(r"<tr>(.*?)</tr>", body, flags=re.S)]
            headers = re.findall(r"<th([^>]*)>(.*?)</th>", head, flags=re.S)
            heads = [content for _, content in headers]
            if len(rows) < 2 or any(len(r) != len(heads) for r in rows):
                return m[0]
            for c in range(len(heads)):
                ends = {re.search(r'((?:<span class="chip [^"]+">[^<]*</span>)*)$', r[c])[1] for r in rows}
                if len(ends) == 1 and (end := ends.pop()):
                    heads[c] += end
                    for r in rows:
                        r[c] = r[c][:-len(end)]
            return ("<thead><tr>" + "".join(f"<th{attrs}>{h}</th>" for (attrs, _), h in zip(headers, heads))
                    + "</tr></thead><tbody>"
                    + "".join("<tr>" + "".join(f"<td>{d}</td>" for d in r) + "</tr>" for r in rows) + "</tbody>")
        return widths(re.sub(r"<thead>(.*?)</thead><tbody>(.*?)</tbody>", table, fragment, flags=re.S))

    def widths(fragment):
        """A column of a script table whose every value is short keeps each on one line; the browser shares the
        rest of the width among the columns of sentences by what they hold."""
        def sized(m):
            rows = re.findall(r"<tr>(.*?)</tr>", m[0], flags=re.S)
            cells = [re.findall(r"<(t[hd])([^>]*)>(.*?)</\1>", r, flags=re.S) for r in rows]
            if not cells or any(len(r) != len(cells[0]) for r in cells):
                return m[0]
            short = {c for c in range(len(cells[0]))
                     if max(lines(re.sub(r'<span class="chip[^>]*>[^<]*</span>|<[^>]+>', "", r[c][2]), 1)
                            for r in cells) <= SHORT_COLUMN}
            table = m[0]
            for row, cell in zip(rows, cells):
                table = table.replace(f"<tr>{row}</tr>", "<tr>" + "".join(
                    f'<{tag}{attrs} class="nowrap">{body}</{tag}>' if c in short else f"<{tag}{attrs}>{body}</{tag}>"
                    for c, (tag, attrs, body) in enumerate(cell)) + "</tr>", 1)
            return table
        return re.sub(r"<table>.*?</table>", sized, fragment, flags=re.S)

    def agenda(start):
        """Before the script's slides, the story they tell and what each mark on them means, so a reader meets
        the order and the marks once rather than working them out slide by slide."""
        told_slides = slides[start:]
        steps = [heading for _, heading, _ in told_slides]
        if appendix_flow and data.get("screens"):
            steps.append(f'{t["deck_appendix"]}: {t["deck_appendix_screens"]}')
        elif appendix_flow:
            steps.append(f'{t["deck_appendix"]}: {t["flow_slide"]}')
        elif data.get("screens"):
            steps.append(f'{t["deck_appendix"]}: {t["screen_slide"]}')
        notes = {t["deck_implemented"]: "chip_note_implemented", t["grade"]["inferred"]: "chip_note_inferred",
                 t["chip_conflict"]: "chip_note_conflict", t["chip_gap"]: "chip_note_gap"}
        shown = dict.fromkeys(re.findall(r'<span class="chip ([^"]+)">([^<]*)</span>',
                                         "".join(inner for _, _, inner in told_slides)))
        marks = "".join(f'<dt><span class="chip {esc(cls)}">{esc(label)}</span></dt><dd>{esc(t[notes[label]])}</dd>'
                        for cls, label in sorted(shown, key=lambda m: list(notes).index(m[1])))
        rows = math.ceil(len(steps) / (2 if len(steps) <= AGENDA_ROWS * 2 else 3))
        first_page = start + 2
        body = (f'<ol class="agenda" style="grid-template-rows:repeat({rows},auto)">'
                + "".join(f'<li data-page="{first_page + n:02}">{esc(step)}</li>' for n, step in enumerate(steps)) + "</ol>"
                + (f'<div class="marks"><p>{esc(t["deck_marks"])}</p><dl>{marks}</dl><p>{esc(t["deck_plain"])}</p></div>'
                   if marks else ""))
        slide(body, t["deck_agenda"], "")
        slides.insert(start, slides.pop())

    def narrative():
        """The deck built from the ledger alone: purpose, changes or requirements and rules, findings, features."""
        is_change = meta["mode"] == "change"
        every = list(claims.values())
        # In change mode the purpose may itself be a change claim; one with a previous behaviour is shown as a change.
        purpose = [c for c in every if c.get("doc") == "overview" and not c.get("before")]
        if purpose:
            picture = f'<div class="fig">{svgs["context.svg"]}</div>' if "context.svg" in svgs else ""
            together = bool(picture) and sum(map(point_height, purpose)) + figure_height(svgs["context.svg"]) <= PURPOSE_HEIGHT
            for n, group in enumerate(fill(purpose, point_height, PURPOSE_HEIGHT)):
                slide('<ul class="points">' + "".join(f"<li>{prose(c['statement'])}{claim_chip(c)}</li>" for c in group)
                      + "</ul>" + (picture if together else ""),
                      t[{"change": "change_purpose", "feature": "feature_purpose"}.get(meta["mode"], "purpose")]
                      + (f" ({t['continued']})" if n else ""), title)
            if picture and not together:
                slide(picture, t["context"], title)
        elif "context.svg" in svgs:
            slide(f'<div class="fig">{svgs["context.svg"]}</div>', t["context"], title)

        def change_height(c):
            columns = 27 if c.get("before") else 55
            label = re.sub(r"<[^>]+>", "", claim_chip(c))
            return (86 if c.get("change") else 54) + 27 * max(lines(c.get("before"), columns),
                                                              lines(c["statement"] + label, columns))

        def change_item(c):
            cid = esc(c["id"])
            statement = f'<span id="change-{cid}">{prose(c["statement"])}</span>{claim_chip(c)}'
            kind = f'<b class="delta-kind">{esc(t["changes"][c["change"]])}</b>' if c.get("change") else ""
            head = (f'<div class="change-head">{kind}<a class="change-source" href="report.html#{cid}" id="source-{cid}" '
                    f'aria-labelledby="source-{cid} change-{cid}">{esc(t["item_evidence"])}</a></div>')
            if c.get("before"):
                body = (f'<dl><div><dt>{esc(t["before"])}</dt><dd>{prose(c["before"])}</dd></div>'
                        f'<div class="current"><dt>{esc(t["this_version"])}</dt><dd>{statement}</dd></div></dl>')
            else:
                body = f'<p class="said">{statement}</p>'
            return f"<li>{head}{body}</li>"

        changes = []
        if is_change:
            for name in DELTA_DOCS:
                entries = [c for c in every if c.get("doc") == name and (name != "screens" or c.get("before"))]
                if not entries:
                    continue
                changes.extend(entries)
                # a modification of what readers know comes first, then an addition, then what this version keeps
                entries.sort(key=lambda c: (not c.get("before"), not c.get("change")))
                heading = t["delta_of"].format(doc=TITLES[meta["lang"]][name])
                for n, group in enumerate(fill(entries, change_height, PURPOSE_HEIGHT)):
                    slide('<ul class="changes">' + "".join(map(change_item, group)) + "</ul>",
                          heading + (f" ({t['continued']})" if n else ""), title)
            overview_changes = [c for c in every if c.get("doc") == "overview" and c.get("before")]
            for n, group in enumerate(fill(overview_changes, change_height, PURPOSE_HEIGHT) if overview_changes else []):
                slide('<ul class="changes">' + "".join(map(change_item, group)) + "</ul>",
                      t["delta"] + (f" ({t['continued']})" if n else ""), title)
            changes.extend(overview_changes)

        current = [c for c in every if not c.get("change")]
        sections = [] if is_change else ["requirements", "rules"]
        if not (changes or purpose or any(c["doc"] in sections for c in current)
                or data.get("features") or data.get("screens")):
            # Narrow technical restorations can have no overview, model or business rules.
            # Use their actual statements so the deck still describes the documented system.
            sections = list(dict.fromkeys(c["doc"] for c in current))
        place, written = placement(docs), passages(docs)
        for name in sections:
            parts = {}
            if name in PROSE_DOCS and written.get(name):
                # a requirement reads as its document wrote it, since its rules are cited from other documents
                for heading, text, tags in written[name]:
                    parts.setdefault(heading, []).append((text, mark([g for g in tags if g in claims or g[0] in "DG"])))
            else:
                entries = [c for c in current if c.get("doc") == name]
                where = place.get(name, {})
                # the claims follow the document: its section headings divide the slides and its order is theirs
                entries.sort(key=lambda c: where.get(c["id"], ("", math.inf))[1])
                for c in entries:
                    parts.setdefault(where.get(c["id"], ("", 0))[0], []).append((c["statement"], claim_chip(c)))
            for heading, part in parts.items():
                name_title = TITLES[meta["lang"]][name] + (f": {heading}" if heading else "")
                height = lambda p: purpose_height({"statement": p[0]}, re.sub(r"<[^>]+>", "", p[1]))
                for n, group in enumerate(fill(part, height, PURPOSE_HEIGHT)):
                    slide('<ul class="points">' + "".join(f"<li>{prose(text)}{chip}</li>" for text, chip in group)
                          + "</ul>", name_title + (f" ({t['continued']})" if n else ""), title)

        # What the evidence leaves open is stated as an observation: a conflict by its summary, a gap by its statement.
        # Its question and any note written for the team stay in the specification.
        def shown(point):
            return point.get("audience") != "team"
        findings = ([(d["summary"], "conflict", t["chip_conflict"]) for d in data.get("conflicts", [])
                     if d.get("summary") and shown(d)]
                    + [(g["statement"], "gap", t["chip_gap"]) for g in data.get("gaps", []) if g.get("statement") and shown(g)])
        for n, group in enumerate(fill(findings, lambda f: purpose_height({"statement": f[0]}, f[2]), PURPOSE_HEIGHT)):
            if not group:
                break
            slide('<ul class="points">' + "".join(f'<li>{prose(text)}<span class="chip {cls}">{esc(label)}</span></li>'
                                                  for text, cls, label in group) + "</ul>",
                  t["questions"] + (f" ({t['continued']})" if n else ""), title)

        features = data.get("features", [])
        sized = [{**f, "_screens": separator.join(screens[s]["name"] for s in f.get("screens") or [] if s in screens)}
                 for f in features]
        for n, group in enumerate(fill(sized, lambda f: feature_height(f, re.sub(r"<[^>]+>", "", mark(f.get("tags")))),
                                       FEATURES_HEIGHT)):
            if not group:
                break
            slide(f'<table class="items features"><colgroup><col class="c-feature"><col><col class="c-screens"></colgroup>'
                  f'<thead><tr><th>{esc(t["col_feature"])}</th><th>{esc(t["col_does"])}</th><th>{esc(t["screens_of"])}</th>'
                  f'</tr></thead><tbody>'
                  + "".join("<tr><td>" + (f'<span class="lbl">{esc(f["label"])}</span>' if f.get("label") else "")
                            + f'{esc(f["name"])}{mark(f.get("tags"))}</td><td>{prose(f.get("description") or t["not_recorded"])}</td>'
                            f'<td>{esc(f["_screens"] or t["no_screen"])}</td></tr>'
                            for f in group) + "</tbody></table>",
                  t["features_slide"] + (f" ({t['continued']})" if n else ""), t["col_feature"])

    appendix_flow = bool(flow) and not (script and "diagrams/screens.svg" in script)
    if script:
        told(script)
    else:
        narrative()

    def listed(v):
        return 12 + 19.6 * max(lines(v["name"], 12), lines(f'{v.get("purpose") or ""}{chip_room(t["deck_implemented"])}', 54))

    for n, svg in enumerate(flow if appendix_flow else ()):
        w, h = re.search(r'width="([\d.]+)" height="([\d.]+)"', svg).groups()
        drawn = float(h) * min(1, FIGURE_WIDTH / float(w))
        listing = data.get("screens", []) if len(flow) == 1 else []
        room = FLOW_LIST_HEIGHT - 24 - 32 - sum(map(listed, listing))
        if listing and room >= drawn * FLOW_LIST_SHRINK:
            h = f"{min(float(h), room):g}"
        else:
            listing = []
        rows = "".join(f'<tr><td>{esc(v["name"])}</td><td>{glued(v.get("purpose"), mark(v.get("tags")))}</td></tr>'
                       for v in listing)
        slide(f'<div class="fig" style="max-width:calc(var(--u)*{w});max-height:calc(var(--u)*{h});margin:0 auto'
              f'{";flex:none" if listing else ""}">{svg}</div>'
              + (f'<table class="items compact screen-list"><colgroup><col class="c-name"><col></colgroup><thead><tr>'
                 f'<th>{esc(t["col_screen"])}</th><th>{esc(t["col_purpose"])}</th></tr></thead><tbody>{rows}</tbody></table>'
                 if listing else ""),
              t["flow_slide"] + (f" ({t['continued']})" if n else ""), t["deck_appendix"] if script else t["col_screen"])

    transitions = [tr for tr in data.get("transitions", []) if tr.get("to") in screens]

    def goes_to(v):
        outgoing = [tr for tr in transitions if tr.get("from") == v["id"]]
        return ("\n".join(f"{tr['trigger']} → {screens[tr['to']]['name']}" for tr in outgoing),
                "".join(f'<span class="to">{prose(tr["trigger"])} → {esc(screens[tr["to"]]["name"])}'
                        f'{mark(tr.get("tags"))}</span>' for tr in outgoing))

    def row(item):
        return item_height(item, re.sub(r"<[^>]+>", "", mark(item.get("tags"))))

    def compact_row(item):
        return compact_height(item, re.sub(r"<[^>]+>", "", mark(item.get("tags"))))

    def facts(v):
        route = (f'<dt>{esc(t["col_route"])}</dt><dd><code class="route">{esc(v["route"])}</code></dd>'
                 if v.get("route") else "")
        nxt = goes_to(v)[1]
        return (f'<dl class="facts">{route}'
                f'<dt>{esc(t["col_purpose"])}</dt><dd>{glued(v.get("purpose"), mark(v.get("tags")))}</dd>'
                + (f'<dt>{esc(t["goes_to"])}</dt><dd class="next">{nxt}</dd>' if nxt else "") + "</dl>")

    def table(items, compact=False):
        if not items:
            return ""
        return (f'<table class="items{" compact" if compact else ""}"><colgroup><col class="c-name"><col class="c-kind"><col></colgroup><thead><tr><th>{esc(t["col_item"])}</th><th>{esc(t["col_item_kind"])}</th>'
                f'<th>{esc(t["col_spec"])}</th></tr></thead><tbody>'
                + "".join(f'<tr><td>{esc(i["name"])}</td><td><span class="kind">{esc(t["item_kinds"].get(i.get("kind"), i.get("kind")))}</span></td>'
                          f'<td>{glued(i.get("spec"), mark(i.get("tags")))}</td></tr>' for i in items)
                + "</tbody></table>")

    def small(v):
        return not images.get(v.get("image") or "") and screen_height(v, goes_to(v)[0], row) <= SCREENS_HEIGHT

    def screen_slides(v):
        text = goes_to(v)[0]
        shot = images.get(v.get("image") or "")
        kicker = t["deck_appendix"] if script else t["screen_slide"]
        above = (6 + 25.6 * lines(v.get("purpose"), SHOT_LINE) + (26 if v.get("route") else 0)
                 + (16 + 24 * next_lines(text) if text else 0))
        pages = (fill(v.get("items", []), compact_row, SHOT_HEIGHT - above) if shot
                 else fill(v.get("items", []), row, ITEMS_HEIGHT))
        for n, items in enumerate(pages):
            if n:
                slide(table(items), f"{v['name']} ({t['continued']})", kicker)
            elif shot:
                slide(f'<div class="shotted"><img class="phone" src="{esc(shot)}" alt="{esc(v["name"])}">'
                      f'<div>{facts(v)}{table(items, compact=True)}</div></div>', v["name"], kicker)
            else:
                slide(f'<div class="split"><div>{facts(v)}</div><div>{table(items)}</div></div>', v["name"], kicker)

    run = []

    def group_title(group):
        """The names of the screens a slide shows when they fit the heading's one line; else their count, since each
        panel carries its name and a heading on two lines would push the panels off the slide."""
        names = separator.join(v["name"] for v in group)
        return names if lines(names, HEADING_LINE) == 1 else t["screens_group"].format(n=len(group))

    def flush():
        for group in fill(run, lambda v: screen_height(v, goes_to(v)[0], row), SCREENS_HEIGHT):
            if len(group) == 1:
                screen_slides(group[0])
            elif group:
                slide('<div class="stack">' + "".join(
                    f'<section class="panel"><h3>{esc(v["name"])}</h3><div class="split"><div>{facts(v)}</div>'
                    f'<div>{table(v.get("items", []))}</div></div></section>' for v in group) + "</div>",
                    group_title(group), t["deck_appendix"] if script else t["screen_slide"])
        run.clear()

    for v in data.get("screens", []):
        if small(v):
            run.append(v)
            continue
        flush()
        screen_slides(v)
    flush()

    if len(slides) == 1:
        slide(f'<p>{esc(t["deck_no_behavior"])}</p>', t["deck_scope"], title)

    total = len(slides)
    marking = esc(doc.get("classification") or "")
    footer = f'<span>{esc(title)} — {esc(t["deck"])}</span>' + (f'<span class="mark">{marking}</span>' if marking else "")
    pages, contents = [], []
    for i, (cls, heading, inner) in enumerate(slides, 1):
        inner = chip_punctuation(reader_regions(inner, heading, t))
        contents.append(f'<li><a href="#slide-{i}"><span class="pg">{i:02}</span>{esc(heading)}</a></li>')
        prev = f'<a href="#slide-{i - 1}">{esc(t["deck_prev"])}</a>' if i > 1 else ""
        nxt = (f'<a href="#slide-{i + 1}">{esc(t["deck_next"])}</a>' if i < total else
               f'<a href="report.html#evidence">{esc(t["evidence"])}</a>')
        tools = (f'<nav class="deck-tools" aria-label="{esc(t["page"])} {i}">'
                 f'<a href="#deck-contents">{esc(t["contents"])}</a>'
                 f'<span class="pg">{i} / {total}</span>{prev}{nxt}</nav>')
        foot = f'<footer>{footer}<span class=pg>{i} / {total}</span></footer>' if cls != "cover" else ""
        pages.append(f'<div class="deck-page" id="slide-{i}" tabindex="-1">{tools}'
                     f'<section class="slide {cls}"><div class="in">{inner}{foot}</div></section></div>')
    index = (f'<nav class="deck-index" id="deck-contents" tabindex="-1" aria-labelledby="deck-index-heading">'
             f'<h2 id="deck-index-heading">{esc(t["contents"])}</h2><ol>{"".join(contents)}</ol></nav>')
    return (f'<!doctype html>\n<html lang="{esc(meta["lang"])}" data-theme="light">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{esc(title)} {esc(t['deck'])}</title>\n{stamp}\n<style>{BASE_CSS}\n{SLIDE_CSS}{brand_css(pal)}</style>\n</head>\n"
            f'<body class="deck">\n{edition_nav(t, "slides")}{limitations_link(meta, t, "report.html#record-limits")}'
            f'{index}<main>{"".join(pages)}</main></body>\n</html>\n')
