"""report.html: every document, diagram, open question and source on one self-contained page.

The Markdown of the documents is converted with a small converter for the subset the
documents use (headings, paragraphs, lists, tables, fenced code, quotes, inline code,
bold, links and images). Diagrams referenced as ../diagrams/<name>.svg are inlined.
Every tag becomes a link to its entry in the evidence or open-questions section,
styled by its strength. Text is escaped; the page runs no script.
"""
import html
import re

from labels import revision_rows, source_ref
from model import UNRECORDED

TAG = re.compile(r"\[([CDG])-(\d{3,})(\?)?\]")
ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")
IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
DOC_LINK = re.compile(r"^(?:\.\./)?(?:spec/)?([\w-]+)\.md(?:#[\w-]*)?$")
INLINE = re.compile(r"(?P<code>`[^`]+`)|(?P<image>" + IMAGE.pattern + r")|(?P<link>" + LINK.pattern
                    + r")|(?P<tag>" + TAG.pattern + r")|(?P<strong>\*\*.+?\*\*)")
LABEL_INLINE = re.compile(r"(?P<code>`[^`]+`)|(?P<strong>\*\*.+?\*\*)")

COVER_ART = '<div class="cover-art" aria-hidden="true"><i></i></div>'

CSS = """:root{--bg:#f5f5f9;--panel:#fff;--ink:#202036;--ink-2:#424257;--muted:#626277;--line:#e2e1eb;--line-2:#c9c8d8;
--accent:#5146aa;--accent-soft:#f0eefb;--brand:#5b52bd;--brand-accent:#cce7a6;--code:#f0f0f6;--zebra:#f9f9fc;
--stated:#2f5bd3;--stated-bg:#eef2fd;--unrecorded:#8a4b00;--unrecorded-bg:#fff4e0;
--conflict:#b42318;--conflict-bg:#fdecea;--gap:#4b5563;--gap-bg:#f1f2f4;
--sans:"Inter",-apple-system,BlinkMacSystemFont,"Hiragino Sans","Hiragino Kaku Gothic ProN","Noto Sans JP","Noto Sans CJK JP","Yu Gothic UI","Segoe UI",sans-serif;
--mono:ui-monospace,"SFMono-Regular",Menlo,Consolas,"Liberation Mono",monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#111317;--panel:#191c21;--ink:#eceef2;--ink-2:#c9ced6;
--muted:#9aa2ae;--line:#2b3038;--line-2:#3a414c;--accent:#8fb0ff;--accent-soft:#1d2740;--code:#22262d;--zebra:#1c1f25;
--stated:#8fb0ff;--stated-bg:#1d2740;--unrecorded:#f0b462;--unrecorded-bg:#33270f;--conflict:#ff8a80;--conflict-bg:#3a1c1a;
--gap:#b4bac4;--gap-bg:#262a31}}
:root[data-theme="dark"]{--bg:#111317;--panel:#191c21;--ink:#eceef2;--ink-2:#c9ced6;--muted:#9aa2ae;--line:#2b3038;
--line-2:#3a414c;--accent:#8fb0ff;--accent-soft:#1d2740;--code:#22262d;--zebra:#1c1f25;--stated:#8fb0ff;--stated-bg:#1d2740;
--unrecorded:#f0b462;--unrecorded-bg:#33270f;--conflict:#ff8a80;--conflict-bg:#3a1c1a;--gap:#b4bac4;--gap-bg:#262a31}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.cover-art{position:relative;overflow:hidden;container-type:size;
background-color:var(--brand);background-image:radial-gradient(#fff5 .8px,transparent 1px),
linear-gradient(125deg,color-mix(in srgb,var(--brand) 32%,#15151b),var(--brand) 64%,color-mix(in srgb,var(--brand) 56%,white));
background-size:14px 14px,cover}
.cover-art i{position:absolute;top:50%;left:50%;width:min(52cqw,82cqh);aspect-ratio:1.45;
transform:translate(-50%,-60%) rotate(-30deg) skewX(24deg);border-radius:4%;border:1px solid #fff9;
background:linear-gradient(var(--brand),var(--brand)) 14% 23% / 30% 5% no-repeat,
repeating-linear-gradient(to bottom,#24242c55 0 1px,transparent 1px 10px) 20% 68% / 67% 32% no-repeat,
linear-gradient(110deg,#fff,color-mix(in srgb,var(--brand) 10%,white));
box-shadow:-.8cqw 1.8cqw 0 color-mix(in srgb,var(--brand) 26%,white),-1.1cqw 2.1cqw 0 #393940,
-2cqw 4cqw 0 color-mix(in srgb,var(--brand) 44%,white),-2.3cqw 4.3cqw 0 #393940,
-3.2cqw 6.2cqw 0 color-mix(in srgb,var(--brand-accent) 65%,white),-3.5cqw 6.5cqw 0 #393940,-4cqw 8cqw 4cqw #18182052}
.cover-art i::after{content:"";position:absolute;right:13%;top:0;width:10%;height:24%;background:var(--brand-accent);
clip-path:polygon(0 0,100% 0,100% 100%,50% 78%,0 100%)}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.85 var(--sans);font-feature-settings:"palt" 1;
letter-spacing:.01em;-webkit-font-smoothing:antialiased}
header .inner{max-width:1320px;margin:0 auto;padding:24px 40px 0}
.masthead{display:grid;grid-template-columns:minmax(0,1.8fr) minmax(0,1fr);border:1px solid var(--line);border-radius:18px;
overflow:hidden;background:var(--panel);box-shadow:0 4px 14px #18153508}
.masthead .identity{padding:clamp(24px,3.4vw,52px);align-self:center;min-width:0;overflow-wrap:anywhere}
header .logo{display:block;max-height:36px;max-width:min(220px,100%);margin:0 0 14px}header .wordmark{font-weight:800;font-size:18px;color:var(--accent)}
header .kicker{display:flex;align-items:center;gap:10px;margin:0 0 8px;color:var(--accent);font-size:13px;font-weight:700;letter-spacing:.09em}
header .kicker::before{content:"";width:24px;height:3px;background:var(--brand)}
header h1{margin:0;font-size:clamp(32px,3.6vw,54px);line-height:1.18;letter-spacing:-.035em;text-wrap:balance}
header .meta{margin:10px 0 0;color:var(--muted);font-size:13px;overflow-wrap:anywhere}header .meta code{font-size:12px}
.counts{display:flex;flex-wrap:wrap;gap:10px;margin-top:22px}
.stat{display:flex;align-items:baseline;gap:8px;padding:10px 16px 10px 14px;border:1px solid var(--line);border-radius:10px;
background:var(--panel);border-left:4px solid var(--c,var(--line-2));font-size:13px;color:var(--ink-2);min-width:120px}
.stat b{font-size:22px;line-height:1;color:var(--ink);font-variant-numeric:tabular-nums}
.stat.stated{--c:var(--stated)}.stat.unrecorded{--c:var(--unrecorded)}.stat.conflict{--c:var(--conflict)}.stat.gap{--c:var(--gap)}
.layout{display:grid;grid-template-columns:214px minmax(0,1fr);gap:32px;max-width:1320px;margin:0 auto;padding:0 40px}
nav{position:sticky;top:0;align-self:start;max-height:100vh;overflow:auto;padding:30px 0;font-size:13.5px}
nav p{margin:16px 0 5px 10px;color:var(--muted);font-size:12px;font-weight:700;letter-spacing:.06em}
nav h2{margin:0 0 8px 10px;font-size:18px}
nav a{display:block;color:var(--ink-2);text-decoration:none;padding:5px 10px;border-radius:6px;line-height:1.5}
nav a:hover{background:var(--panel);color:var(--accent)}
main{padding:24px 0 80px;min-width:0;overflow-wrap:anywhere}
section.doc{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:12px 44px 32px;margin:0 0 24px;
box-shadow:0 1px 2px rgba(16,24,40,.04)}
section.doc>h2{font-size:clamp(24px,2.2vw,32px);line-height:1.35;letter-spacing:-.025em;margin:22px 0 18px;padding-bottom:18px;border-bottom:1px solid var(--line)}
h3{font-size:18px;line-height:1.5;margin:30px 0 10px}
h4{font-size:15.5px;margin:24px 0 8px;color:var(--ink-2)}
p,li{max-width:46em}p{margin:10px 0}ul,ol{padding-left:22px}li{margin:3px 0}
code{font-family:var(--mono);font-size:max(.86em,12px);background:var(--code);border-radius:4px;padding:.1em .4em}
pre{font-family:var(--mono);background:var(--code);padding:14px 16px;border-radius:8px;overflow:auto;font-size:13px}pre code{padding:0;background:none}
.table{overflow-x:auto;margin:14px 0 18px;border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;font-size:13.5px;line-height:1.65;min-width:100%}
th,td{padding:9px 14px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line)}
th{background:var(--accent-soft);color:var(--ink-2);font-size:12px;font-weight:700;letter-spacing:.04em;white-space:nowrap}
tbody tr:nth-child(even){background:var(--zebra)}tbody tr:last-child td{border-bottom:none}
td:first-child{font-weight:600;color:var(--ink)}
.identifier{white-space:nowrap}
figure{margin:18px 0 22px;overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 16px 10px}
figure svg{display:block;max-width:100%;height:auto;margin:0 auto}
figure.shot img{display:block;max-width:100%;height:auto;margin:0 auto;border-radius:6px;box-shadow:0 1px 4px rgba(16,24,40,.12)}
figcaption{color:#515367;font-size:12px;font-weight:600;margin-top:12px;padding-top:8px;border-top:1px solid #e2e3eb}
a{color:var(--accent);text-underline-offset:2px}
.tag{display:inline-block;font:700 12px/1.5 var(--mono);letter-spacing:0;text-decoration:none;white-space:nowrap;
border:1px solid transparent;border-radius:999px;padding:0 7px;margin:0 2px;vertical-align:1px}
.tag.stated{color:var(--stated);background:var(--stated-bg)}
.tag.unrecorded{color:var(--unrecorded);background:var(--unrecorded-bg);border-color:currentColor;border-style:dashed}
.tag.conflict{color:var(--conflict);background:var(--conflict-bg);border-color:currentColor}
.tag.gap{color:var(--gap);background:var(--gap-bg);border-color:currentColor;border-style:dotted}
ul.legend{list-style:none;padding:0;display:grid;gap:8px;max-width:none}.legend li{max-width:none}
.entry{border:1px solid var(--line);border-radius:10px;padding:16px 20px;margin:12px 0}
.entry:target{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.entry .head{font-weight:700}.entry p{margin:8px 0}.entry ul{margin:10px 0 0;padding:10px 0 0 18px;border-top:1px solid var(--line);font-size:13.5px}
.quote{color:var(--muted)}
blockquote{margin:12px 0;padding:8px 16px;border-left:3px solid var(--line-2);color:var(--ink-2);background:var(--zebra);border-radius:0 8px 8px 0}
@media screen and (max-width:860px){.layout{grid-template-columns:minmax(0,1fr);padding:0;gap:0}figure svg{max-width:none}
nav{position:static;max-height:none;border-bottom:1px solid var(--line);padding:16px}
main{padding:16px 16px 48px}header .inner{padding:24px 16px 20px}header h1{font-size:24px}
section.doc{padding:4px 18px 20px;border-radius:12px}.stat{min-width:0;flex:1 1 40%}}
.mini i{display:block;min-width:3px}
.g-stated{background:var(--stated)}.g-pinned{background:var(--stated);opacity:.55}
.g-implemented{background:var(--unrecorded)}
.g-inferred{background:repeating-linear-gradient(135deg,var(--unrecorded) 0 3px,var(--unrecorded-bg) 3px 6px)}
nav a.docl{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;column-gap:8px}
nav .mini{grid-column:1/-1;display:flex;height:4px;border-radius:999px;overflow:hidden;gap:1px;margin:3px 0 2px;background:var(--line)}
nav .open{grid-column:2;grid-row:1;font:700 12px/1.6 var(--mono);color:var(--conflict);background:var(--conflict-bg);border-radius:999px;padding:0 7px}
nav .open.g{color:var(--gap);background:var(--gap-bg)}
.entry .cited{color:var(--muted)}
@media screen and (max-width:860px){header .inner{padding:18px 16px 16px}header .kicker{margin-bottom:2px}
.masthead{grid-template-columns:minmax(0,1fr) 25%;border-radius:12px}.masthead .identity{padding:20px 16px}header h1{font-size:clamp(26px,5vw,38px)}
section.doc,.entry{scroll-margin-top:54px}
header .meta{margin-top:4px;font-size:12px}header .meta code{font-size:12px}
}
@media print{nav{display:none}.layout{display:block}section.doc{break-inside:auto;border:none;box-shadow:none}}"""

READER_CSS = """
.changes{list-style:none;padding:0;max-width:none}
.changes>li{max-width:none;margin:0;padding:18px 0;border-block-end:1px solid var(--line)}
.changes>li:first-child{padding-top:0}.changes>li:last-child{border:0;padding-bottom:0}
.change-meta{display:flex;align-items:baseline;flex-wrap:wrap;gap:4px 12px;font-size:13px}
.change-meta strong{color:var(--accent);border:1px solid var(--line-2);border-radius:4px;padding:0 6px}
.change-source{margin-inline-start:auto}
.changes dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr));gap:12px;
margin:10px 0 0}.changes dl div{min-width:0;padding:8px 12px;border-inline-start:3px solid var(--line-2)}
.changes dl div:last-child{border-color:var(--accent);background:var(--accent-soft)}
.changes dt{font-size:13px;font-weight:700;color:var(--ink-2)}.changes dd{margin:2px 0 0}
.shortcuts,.skip,.reader-start{display:none}
@media screen{
.masthead .identity{padding:clamp(24px,3vw,36px)}
header h1{font-size:clamp(28px,3.2vw,42px)}
.reader-start{display:block;margin-top:20px}
.reader-start>p{margin:6px 0 16px;color:var(--ink-2);font-size:14px}
.reader-actions{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:8px}
.reader-actions a{display:flex;align-items:center;justify-content:center;min-height:44px;padding:9px 16px;
border:1px solid var(--line-2);border-radius:8px;font-size:14px;font-weight:650;text-decoration:none;line-height:1.5}
.reader-actions a.primary{background:var(--accent);border-color:var(--accent);color:var(--panel)}
.reader-actions a:hover{text-decoration:underline;text-underline-offset:4px}
.reading-key{display:flex;flex-wrap:wrap;gap:8px 16px;list-style:none;padding:0;margin:12px 0;font-size:13px;line-height:1.7;color:var(--ink-2)}
.reading-key li{display:flex;align-items:center;gap:4px;max-width:none;margin:0}
.reading-key .tag{margin:0}.reader-help{font-size:13px;color:var(--ink-2)}
.reader-help summary{cursor:pointer;min-height:36px;padding:6px 0;color:var(--accent);font-weight:650}
.reader-help p{margin:4px 0 10px}.reader-help a{display:inline-block;padding:6px 0}
.skip:focus{display:block;position:fixed;inset:8px auto auto 8px;z-index:5;padding:8px 14px;background:var(--panel)}
.skip{display:block;position:absolute;inset:auto auto 100% 0}
#report-index{overflow-wrap:anywhere}
#report-index a{border-inline-start:3px solid transparent}
#report-index .open{display:inline-flex;align-items:center;gap:3px}
.chapter-outline{margin:0 0 24px;border:1px solid var(--line-2);border-radius:8px}
.chapter-outline summary{padding:10px 16px;cursor:pointer;color:var(--accent);font-weight:700;scroll-margin-top:4.5rem}
.chapter-outline summary small{font:600 .85em var(--mono);margin-inline-start:8px;color:var(--muted)}
.chapter-outline ul{list-style:none;margin:0;padding:6px 16px 12px;border-top:1px solid var(--line);
display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,17em),1fr));column-gap:20px}
.chapter-outline li{margin:0}.chapter-outline a{display:block;padding:8px 4px;line-height:1.5}
.section-heading{display:flex;align-items:baseline;justify-content:space-between;gap:8px;margin:30px 0 10px}
.section-heading h3{min-width:0;margin:0;scroll-margin-top:4.5rem}
.section-heading h3:target{border-inline-start:3px solid var(--accent);padding-inline-start:10px}
.section-heading>a{flex:none;padding:5px 0;font-size:12px}
.open+.open{grid-column:2;grid-row:2}
.open+.open+.mini{grid-row:3}
.tag:target{outline:3px solid var(--accent);outline-offset:2px}
.tag:target{scroll-margin-block-start:min(25vh,10rem)}
.entry:target{scroll-margin-block-start:4rem}
.tag{line-height:1.85}
.entry .quote{display:block;white-space:pre-wrap;color:var(--ink-2);padding:.35em .8em;margin:.4em 0 .7em;border-inline-start:2px solid var(--line-2)}
.entry .cited{margin-block-start:10px}
.entry .cited ul{list-style:none;margin:6px 0 0;padding:0;border:0;display:grid;
grid-template-columns:repeat(auto-fit,minmax(min(100%,20rem),1fr));gap:6px}
.entry .cited li{margin:0;max-width:none}
.entry .cited a{display:block;max-width:100%;min-height:44px;padding:9px 10px;border:1px solid var(--line);
border-radius:6px;line-height:1.6}
.entry .cited a:hover{background:var(--accent-soft)}
.masthead dl{display:grid;grid-template-columns:fit-content(35%) minmax(0,1fr);gap:2px 16px;margin:12px 0 0;font-size:13px}
.masthead dt{color:var(--muted)}.masthead dd{margin:0}
.empty{color:var(--muted);padding:.65em 1em;border-inline-start:3px solid var(--line-2);background:var(--zebra)}
.unavailable{background:var(--zebra);color:var(--ink-2);border-style:dashed}
.unavailable p{font-size:14px;margin:8px 0}.unavailable strong{display:block}
main section[id]{scroll-margin-top:24px}
.table[tabindex],figure[tabindex]{overscroll-behavior-inline:contain}
.table[tabindex]:focus-visible,figure[tabindex]:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
}
@media screen and (max-width:860px){
.masthead .identity{padding:20px 16px}
.reader-actions a{flex:1 1 12rem}
main section[id]{scroll-margin-top:5rem}
.shortcuts{position:sticky;top:0;z-index:2;display:flex;align-items:stretch;justify-content:space-evenly;gap:4px;
padding:4px 8px;background:var(--panel);border-block:1px solid var(--line-2)}
.shortcuts a{display:grid;align-items:center;text-align:center;padding:4px 8px;min-height:40px;border-radius:6px;
font-weight:650;font-size:14px;line-height:1.3;text-decoration:none}
.shortcuts a:first-child::before{content:"";display:inline-block;width:14px;height:10px;border-block:2px solid;
background:linear-gradient(currentColor,currentColor) center / 100% 2px no-repeat}
.shortcuts a:first-child{display:flex;align-items:center;gap:6px}
body:has(#report-index:target) .shortcuts a[href="#report-index"],
body:has(#evidence:target,#evidence :target) .shortcuts a[href="#evidence"]{background:var(--accent-soft)}
#report-index{display:none;position:static;max-height:none;margin:12px 16px 0;padding:16px;
border:1px solid var(--line);border-radius:12px;background:var(--panel);scroll-margin-top:4rem}
#report-index:target{display:block}
#report-index a{padding:10px;min-height:44px;border-bottom:1px solid var(--line);border-radius:0}
#report-index a:hover,.shortcuts a:hover{background:var(--accent-soft)}
}
@media screen and (max-width:540px){
.masthead{grid-template-columns:minmax(0,1fr);border-block-start:4px solid var(--brand)}
.masthead>.cover-art{display:none}
}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""

# Shared screen-only controls also travel with slides.html and print.html.
CSS += """
.edition-switch,.print-help,.record-limits-link{display:none}
@media screen{
.record-limits-link{display:block;font-size:13px;margin:8px 0;color:var(--ink-2)}
.deck>.record-limits-link{width:min(1280px,calc(100% - 32px));margin:0 auto 12px}
.record-limits{scroll-margin-top:5rem}
.edition-switch{display:block;position:static;max-height:none;overflow:visible;padding:0;
background:var(--panel);border-bottom:1px solid var(--line)}
.edition-inner{max-width:1320px;margin:auto;padding:10px 40px;display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.edition-switch .edition-label{margin-inline-end:auto;font-size:12px;font-weight:700;color:var(--muted);letter-spacing:.04em}
.edition-switch a{min-height:44px;display:flex;align-items:center;padding:8px 14px;border:1px solid transparent;
color:var(--ink-2);font-size:14px;line-height:1.4;white-space:normal}
.edition-switch a[aria-current="page"]{background:var(--accent-soft);border-color:var(--line-2);color:var(--accent);font-weight:750}
.edition-switch a:hover{background:var(--accent-soft);color:var(--accent);text-decoration:underline}
.print .edition-switch a{color:var(--ink-2)}
.print .edition-switch a[aria-current="page"]{color:var(--accent)}
.print-help{display:block;max-width:1280px;margin:16px auto 0;padding:0 24px;font-size:13px;color:var(--muted)}
}
@media screen and (max-width:860px){
.edition-inner{padding:8px 16px;gap:4px}.edition-switch .edition-label{flex-basis:100%;margin:0 0 2px}
.edition-switch a{flex:1;justify-content:center;padding:8px;font-size:13px}
}
"""

PRINT_CSS = """@page{size:A4 landscape;margin:20mm 16mm 15mm;
@top-left{content:%(running)s;font:8pt var(--sans);color:#3d4451;vertical-align:bottom;padding-bottom:1.5mm;border-bottom:.6pt solid #5f6775}
@top-center{content:"";border-bottom:.6pt solid #5f6775}
@top-right{content:%(marking)s;font:700 8pt var(--sans);color:#b42318;letter-spacing:.08em;vertical-align:bottom;padding-bottom:1.5mm;border-bottom:.6pt solid #5f6775}
@bottom-center{content:"- " counter(page) " -";font:8.5pt var(--sans);color:#3d4451}}
@page:first{@top-left{content:none;border:none}@top-center{content:none;border:none}@top-right{border:none}@bottom-center{content:none}}
body.print{background:#fff;color:#16191f;font-size:9.8pt;line-height:1.8;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.print main{padding:0;max-width:none}
.print section.doc{border:none;border-radius:0;padding:0;margin:0;break-before:page;background:none;box-shadow:none}
.print h2,.print section.doc>h2{font-size:20pt;line-height:1.25;letter-spacing:-.025em;margin:0 0 4mm;padding:0 0 2mm;border-bottom:1.4pt solid var(--accent);break-after:avoid}
.print h3{font-size:12pt;margin:4mm 0 2mm;padding-left:3mm;border-left:2pt solid var(--accent);break-after:avoid}
.print h4{font-size:10.5pt;margin:3mm 0 1.5mm;color:#16191f;break-after:avoid}
.print .doc>ul,.print .doc>ol,.print .doc>p{margin-block:1.5mm}
.print p,.print li{max-width:200mm}
.print .cover{min-height:172mm;display:flex;flex-direction:column;border-top:1mm solid var(--brand);padding-top:5mm}
.print .cover-top{display:flex;justify-content:space-between;align-items:flex-start;min-height:30mm}
.print .cover .logo{display:block;max-height:14mm;max-width:70mm}.print .cover .wordmark{font-size:15pt;font-weight:800;color:var(--brand)}
.print .stamps{border-collapse:collapse;width:auto;min-width:0;font-size:8.5pt;margin-left:auto}
.print .stamps td{border:.75pt solid #16191f;width:24mm;padding:1mm;text-align:center;font-weight:400;background:#fff}
.print .stamps tr:first-child td{background:#eef0f3}.print .stamps td.seal{height:22mm;vertical-align:bottom;font-size:8pt}
.print .cover-title{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);margin:5mm 0;min-height:65mm;background:var(--accent-soft);border-radius:3mm;overflow:hidden}
.print .cover-copy{align-self:center;padding:8mm;min-width:0}
.print .cover h1{font-size:29pt;letter-spacing:-.035em;margin:0;line-height:1.25;overflow-wrap:anywhere}
.print .cover .doctype{font-size:13pt;font-weight:700;letter-spacing:.08em;color:var(--accent);margin:0 0 3mm}
.print .cover-title p{max-width:none}.print .cover .subtitle{font-size:12pt;color:#3d4451;margin:3mm 0 0}.print .cover .subtitle:empty{display:none}
.print .cover dl{display:grid;grid-template-columns:38mm 1fr;margin:auto 0 0;font-size:9pt;border-top:.8pt solid var(--line-2)}
.print .cover dt,.print .cover dd{margin:0;padding:1mm 3mm;border-bottom:.6pt solid var(--line)}
.print .cover dt{color:var(--muted)}.print .cover dd{overflow-wrap:anywhere}
.print .control,.print .toc{break-before:page}
.print .toc ol{list-style:none;font-size:9.5pt;line-height:1.9;padding:0;margin:0;columns:2;column-gap:14mm}
.print .toc li{display:flex;align-items:baseline;max-width:none;margin:0;break-inside:avoid}
.print .toc li.l2{font-weight:700;margin-top:2mm;break-after:avoid}.print .toc li.l3{padding-left:7mm;color:#3d4451}
.print .toc a{color:inherit;text-decoration:none}
.print .toc .leader{flex:1;border-bottom:.6pt dotted #9aa2ae;margin:0 2mm;min-width:6mm}.print .toc .pg{font-variant-numeric:tabular-nums}
.print figure{break-inside:avoid;border:.6pt solid var(--line-2);border-radius:2mm;padding:2.5mm;margin:3mm 0 4mm;overflow:visible}
.print figcaption{color:var(--ink-2);font-size:8.5pt;font-weight:600;margin-top:1.5mm;padding-top:1mm}
.print .table{overflow:visible;border:none;border-radius:0;margin:2mm 0 3mm}
.print table{font-size:8.3pt;min-width:0;width:100%;line-height:1.55;border-collapse:collapse}
.print table:has(th:nth-child(5)) td:has(>.tag:nth-child(4)){max-width:62mm}
.print th,.print td{padding:1.4mm 2.4mm;border:.6pt solid var(--line-2)}
.print th{white-space:normal;font-size:7.8pt;background:var(--accent-soft);color:var(--ink);letter-spacing:0}
.print tbody tr:nth-child(even){background:var(--zebra)}.print .table tbody tr:last-child td{border-bottom:.6pt solid var(--line-2)}.print td:first-child{font-weight:400}
.print table.attrs{width:auto;min-width:120mm}.print table.attrs th{width:34mm}.print table.attrs ul{margin:0;padding-left:4mm}
.print table.attrs:has(ul){width:100%}.print table.attrs ul{columns:2;column-gap:9mm}.print table.attrs li{break-inside:avoid}
.print table.tally{table-layout:fixed;break-inside:avoid}.print table.tally th:first-child{width:24mm}
.print table.tally td{text-align:center;font-variant-numeric:tabular-nums}.print table.tally thead th:not(:first-child){text-align:center}
.print .swatch{display:inline-block;width:2.4mm;height:2.4mm;margin-right:2mm;background:var(--c);vertical-align:0}
.print .swatch.stated{--c:var(--stated)}.print .swatch.unrecorded{--c:var(--unrecorded)}.print .swatch.conflict{--c:var(--conflict)}.print .swatch.gap{--c:var(--gap)}
.print tr,.print .entry{break-inside:avoid}.print thead{display:table-header-group}
.print a{color:inherit;text-decoration:none}.print .tag{font-size:7pt;vertical-align:.5pt;border-radius:.6mm;padding:0 1.2mm}
.print code{font-size:8.3pt;overflow-wrap:anywhere}
.print figure.shot img{max-height:190mm;width:auto}
.print pre{white-space:pre-wrap;overflow:visible;overflow-wrap:anywhere}
.print ul.legend{font-size:9pt;gap:1.5mm;break-inside:avoid}
.print .entry{padding:2.5mm 4mm;border-radius:2mm;border-color:var(--line-2);margin:2.5mm 0}
.print .entry ul{padding-top:1.5mm;margin-top:1.5mm;font-size:9pt}
@media screen{
.print main{max-width:1280px;margin:auto;padding:clamp(12px,2vw,32px)}
.print .table,.print figure{overflow-x:auto}
body.print{background:var(--bg);font-size:15px}
.print .cover,.print .control,.print .toc,.print section.doc{min-width:0;min-height:0;padding:clamp(20px,3vw,40px);
margin:0 0 24px;border:1px solid var(--line);border-radius:12px;background:var(--panel);box-shadow:0 1px 2px #1018280a}
.print .cover{border-top:4px solid var(--brand)}
.print .cover-top{min-height:0;gap:16px;flex-wrap:wrap}
.print .cover-title{min-height:200px;margin:24px 0}
.print .cover dl{grid-template-columns:minmax(100px,25%) minmax(0,1fr);font-size:14px;margin:0}
.print .cover dd{overflow-wrap:anywhere}
.print .cover h1{font-size:clamp(28px,3.5vw,42px)}
.print h2,.print section.doc>h2{font-size:26px;margin:0 0 20px;padding-bottom:14px}
.print h3{font-size:19px;margin:24px 0 12px}.print h4{font-size:16px}
.print table{font-size:13.5px}.print th{font-size:12px}
.print code{font-size:13px}.print .tag{font-size:12px}
.print .entry{padding:16px 20px;margin:12px 0}.print .entry ul,.print ul.legend{font-size:14px}
.print .toc a{display:inline-block;min-height:36px;padding-block:5px}
.print main a{color:var(--accent);text-decoration:underline;text-underline-offset:3px}
.print main .tag{text-decoration:none}
.print .table{border:1px solid var(--line);border-radius:8px}
.print .unavailable{background:var(--zebra);border:1px dashed var(--line-2)}
}
@media screen and (max-width:650px){
.print main{padding:16px}
.print .cover,.print .control,.print .toc,.print section.doc{padding:18px 16px}
.print .cover-title{grid-template-columns:minmax(0,1fr);min-height:0}
.print .cover-copy{padding:20px}.print .cover-art{height:100px}
.print .cover dl{grid-template-columns:minmax(0,1fr);gap:0}
.print .cover dt{border:0;padding:8px 0 0;font-size:12px}.print .cover dd{padding:0 0 8px;border-bottom:1px solid var(--line)}
.print .toc ol,.print table.attrs ul{columns:1}
.print .toc .l3{padding-inline-start:12px}
.print table.attrs{min-width:0;width:100%}.print table.attrs th{width:30%}
.print .entry{padding:12px}
}"""
WIDE = 1140  # wider than this, a diagram's 12px text prints below 8pt on the A4 landscape page (1017px wide)

LEGEND = re.compile(r"`\[([CDG])-001(\?)?\]`\s*(.*)")


def legend(t):
    rows = []
    for line in t["legend_lines"]:
        m = LEGEND.match(line)
        kind = {"C": "unrecorded" if m[2] else "stated", "D": "conflict", "G": "gap"}[m[1]]
        rows.append(f'<li><span class="tag {kind}">{m[1]}-001{m[2] or ""}</span> {esc(m[3])}</li>')
    return '<ul class="legend">' + "".join(rows) + "</ul>"


def edition_nav(t, current):
    """The same local, offline links in every edition; omitted from printed pages."""
    editions = (("report", "report.html", t["report"]), ("slides", "slides.html", t["deck"]),
                ("print", "print.html", t["print_edition"]))
    links = "".join(f'<a href="{path}"' + (' aria-current="page"' if name == current else '')
                    + f'>{esc(label)}</a>' for name, path, label in editions)
    return (f'<nav class="edition-switch" aria-label="{esc(t["edition"])}"><div class="edition-inner">'
            f'<span class="edition-label">{esc(t["edition"])}</span>{links}</div></nav>')


def collection_limits(meta):
    recorded = meta.get("limitations") or []
    return [recorded] if isinstance(recorded, str) else recorded


def limitations_link(meta, t, target="#record-limits"):
    recorded = collection_limits(meta)
    return (f'<p class="record-limits-link"><a href="{esc(target)}">{esc(t["collection_limits"])} '
            f'({len(recorded)})</a></p>') if recorded else ""


def limitations_section(meta, t):
    recorded = collection_limits(meta)
    if not recorded:
        return ""
    return (f'<div class="record-limits" id="record-limits"><h3>{esc(t["collection_limits"])}</h3><ul>'
            + "".join(f'<li>{esc(item)}</li>' for item in recorded) + '</ul></div>')


SAFE_FONT = re.compile(r"^[\w\s\"',.\-]+$")


def brand_css(pal):
    """Overrides that dress a page in the documented product's colours and typeface; evidence colours stay."""
    if not pal:
        return ""
    css = ""
    if "accent" in pal:
        css = (f":root{{--brand:{pal['accent']};--brand-accent:{pal['secondary']};"
               f"--accent:{pal['accent_text']};--accent-soft:{pal['accent_soft']}}}"
               f"@media (prefers-color-scheme:dark){{:root:not([data-theme=\"light\"]){{--accent:{pal['accent_dark']};"
               f"--accent-soft:{pal['accent_dark_soft']}}}}}"
               f":root[data-theme=\"dark\"]{{--accent:{pal['accent_dark']};--accent-soft:{pal['accent_dark_soft']}}}")
    font = pal.get("font")
    if font and SAFE_FONT.match(font):
        css += f":root{{--sans:{font},-apple-system,BlinkMacSystemFont,\"Hiragino Sans\",\"Noto Sans JP\",\"Yu Gothic UI\",sans-serif}}"
    return css


def logo_html(logo, name, cls="logo"):
    if logo:
        return f'<img class="{esc(cls)}" src="{esc(logo)}" alt="{esc(name or "")}">'
    if name:
        return f'<span class="{esc(cls)} wordmark">{esc(name)}</span>'
    return ""


def css_string(text):
    escaped = str(text).replace("\\", "\\\\").replace('"', '\\"').replace("<", "\\3c ")
    return '"' + re.sub(r"[\x00-\x1f\x7f]", lambda m: f"\\{ord(m[0]):x} ", escaped) + '"'


def esc(value):
    return html.escape(str(value), quote=True)


class Context:
    def __init__(self, claims, conflicts, gaps, svgs, documents, t, images=None, document=None):
        self.claims, self.conflicts, self.gaps = claims, conflicts, gaps
        self.svgs, self.documents, self.t = svgs, documents, t
        self.images = images or {}
        self.document = document
        self.occurrences = {}

    def tag(self, m):
        return self.citation(f"{m[1]}-{m[2]}", bool(m[3]))

    def citation(self, tid, unsure=False):
        number = self.occurrences.get(tid, 0) + 1
        self.occurrences[tid] = number
        anchor = citation_id(self.document, tid, number) if self.document else None
        return self.badge(tid, unsure, anchor)

    def badge(self, tid, unsure=False, anchor=None, *, linked=True):
        if tid[0] == "C":
            entry = self.claims.get(tid, {})
            cls = "unrecorded" if unsure or entry.get("grade") in UNRECORDED else "stated"
            title = entry.get("statement", "")
        elif tid[0] == "D":
            cls, title = "conflict", self.conflicts.get(tid, {}).get("summary", "")
        else:
            cls, title = "gap", self.gaps.get(tid, {}).get("statement") or self.t["gap_limit"]
        label = esc(tid) + ("?" if unsure else "")
        if not linked:
            return f'<span class="tag {cls}">{label}</span>'
        location = f' id="{esc(anchor)}"' if anchor else ""
        meaning = self.t.get(f"legend_{cls}", cls)
        accessible = f'{tid}{"?" if unsure else ""}: {meaning}'
        return (f'<a class="tag {cls}" href="#{esc(tid)}" title="{esc(title)}" '
                f'aria-label="{esc(accessible)}"{location}>{label}</a>')


def citation_id(document, tid, number):
    return f"cite-{document}-{tid}-{number}"


def inline(text, ctx, *, label=False):
    # Parse only source text. Replacing patterns in already generated HTML also
    # rewrites badge tooltips and SVG labels, and can break their attributes.
    # Link labels allow text formatting only, never nested links or figures.
    out, end = [], 0
    for m in (LABEL_INLINE if label else INLINE).finditer(text):
        out.append(esc(text[end:m.start()]))
        token, kind = m[0], m.lastgroup
        if kind == "code":
            out.append(f"<code>{esc(token[1:-1])}</code>")
        elif kind == "image":
            image = IMAGE.fullmatch(token)
            out.append(figure(esc(image[1]), esc(image[2]), ctx))
        elif kind == "link":
            anchor = LINK.fullmatch(token)
            out.append(link(inline(anchor[1], ctx, label=True), esc(anchor[2]), ctx))
        elif kind == "tag":
            out.append(ctx.tag(TAG.fullmatch(token)))
        else:
            out.append(f"<strong>{inline(token[2:-2], ctx, label=label)}</strong>")
        end = m.end()
    out.append(esc(text[end:]))
    return "".join(out)


def figure(alt, target, ctx):
    raw = html.unescape(target)
    name = raw.rsplit("/", 1)[-1]
    shot = re.sub(r"^(\.\./)?", "", raw)
    if shot in ctx.images:
        return f'<figure class="shot"><img src="{esc(ctx.images[shot])}" alt="{alt}"><figcaption>{alt}</figcaption></figure>'
    svg = ctx.svgs.get(name)
    if svg is None:
        if not ctx.t.get("missing_figure"):
            return alt
        return (f'<figure class="unavailable"><strong>{esc(ctx.t["missing_figure"])}</strong>'
                f'<p>{esc(ctx.t["missing_figure_help"])}</p><figcaption>{alt}</figcaption></figure>')
    m = re.search(r'width="(\d+)"', svg)
    wide = ' class="wide"' if m and int(m.group(1)) > WIDE else ""
    label = f'{alt} · {esc(ctx.t.get("diagram_region", "Diagram"))}' if alt else esc(ctx.t.get("diagram_region", "Diagram"))
    return (f'<figure{wide} tabindex="0" role="region" aria-label="{label}">'
            f'{svg}<figcaption>{alt}</figcaption></figure>')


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
        # This branch always consumes a line, including ordinary text such as
        # "#123" or seven hashes which is not an ATX heading.
        para = [s]
        i += 1
        while i < len(lines):
            t = lines[i].strip()
            if not t or HEADING.match(t) or t.startswith(("|", ">", "```", "~~~", "<!--")) or ITEM.match(lines[i]):
                break
            para.append(t)
            i += 1
        body = inline(" ".join(para), ctx)
        out.append(body if body.startswith(("<figure>", "<figure ")) and body.endswith("</figure>") else f"<p>{body}</p>")
    return "\n".join(out)


def document_body(markdown):
    """The report replaces a document's leading H1 with its standard title."""
    return re.sub(r"^#\s+.*\n", "", markdown, count=1)


def chapter_outline(body, name, label, citation_sections):
    """Link top-level sections in a rendered chapter without repeating their evidence anchors."""
    parts = re.split(r"<h3>(.*?)</h3>", body, flags=re.S)
    if len(parts) < 5:
        return body
    links = []
    contents_id = f"contents-{esc(name)}"

    for i in range(1, len(parts), 2):
        number = len(links) + 1
        anchor = f"section-{esc(name)}-{number}"
        heading = parts[i]
        title = plain(heading) or html.unescape(re.sub(r"<[^>]+>", "", heading))
        for fragment in (heading, parts[i + 1]):
            for citation in re.findall(r' id="(cite-[^"]+)"', fragment):
                citation_sections[citation] = title
        links.append(f'<li><a href="#{anchor}">{esc(title)}</a></li>')
        parts[i] = (f'<div class="section-heading"><h3 id="{anchor}" tabindex="-1">{heading}</h3>'
                    f'<a href="#{contents_id}">{esc(label)}</a></div>')

    return (f'<details class="chapter-outline"><summary id="{contents_id}">{esc(label)}'
            f'<small>({len(links)})</small></summary><ul>{"".join(links)}</ul></details>{"".join(parts)}')


def tags_in(markdown):
    """Evidence tags that the Markdown renderer turns into badges, not literal examples or links."""
    found = []

    class Collector(Context):
        def tag(self, match):
            found.append((f"{match[1]}-{match[2]}", bool(match[3])))
            return ""

    # Reuse both block and inline parsing so fences, comments, code spans,
    # links and image labels have exactly the same meaning to the gate.
    to_html(document_body(markdown), Collector({}, {}, {}, {}, set(), {}))
    return iter(found)


def cells(row):
    parts = re.split(r"(?<!\\)\|", row.strip())
    return [c.strip().replace("\\|", "|") for c in parts[1:-1]] if row.strip().endswith("|") else [c.strip() for c in parts[1:]]


def table(rows, ctx):
    head = cells(rows[0]) if len(rows) > 1 and SEPARATOR.match(rows[1]) else None
    body = rows[2:] if head else rows
    label = esc(ctx.t.get("table_region", "Table"))
    out = [f'<div class="table" tabindex="0" role="region" aria-label="{label}"><table>']
    if head:
        out.append("<thead><tr>" + "".join(f'<th scope="col">{inline(c, ctx)}</th>' for c in head) + "</tr></thead>")

    def cell(value):
        rendered = inline(value, ctx)
        # Keep ledger IDs and short standalone code names readable as a unit.
        # Longer paths and ordinary descriptions must still be able to wrap.
        if re.fullmatch(r"(?:[A-Z]-\d{3,}|`[A-Za-z0-9_.:/-]{1,16}`)", value):
            rendered = f'<span class="identifier">{rendered}</span>'
        return f"<td>{rendered}</td>"

    out.append("<tbody>" + "".join("<tr>" + "".join(cell(c) for c in cells(r)) + "</tr>"
                                   for r in body) + "</tbody></table></div>")
    return "".join(out)


def change_list(ctx, titles):
    t = ctx.t
    rows = []
    for claim in ctx.claims.values():
        kind = claim.get("change")
        if not kind:
            continue
        source = ctx.citation(claim["id"], claim.get("grade") in UNRECORDED)
        doc = claim["doc"]
        chapter = f'<a href="#doc-{esc(doc)}">{esc(titles.get(doc, doc))}</a>' if doc in ctx.documents else ""
        entries = [(t["before"], claim["before"])] if claim.get("before") else []
        entries.append((t["this_version"], claim["statement"]))
        terms = "".join(f'<div><dt>{esc(label)}</dt><dd>{inline(value, ctx)}</dd></div>' for label, value in entries)
        rows.append(f'<li><div class="change-meta"><strong>{esc(t["changes"][kind])}</strong>{chapter}'
                    f'<span class="change-source">{esc(t["col_tags"])} {source}</span></div><dl>{terms}</dl></li>')
    return f'<h2>{esc(t["delta"])}</h2><ul class="changes" role="list">{"".join(rows)}</ul>'


def page(data, docs, svgs, t, titles, stamp, grade_order, edition="screen", issued=None, images=None, delta=None,
         pal=None, logo=None):
    """docs: [(name, markdown)] in reading order. edition "print" is the A4 client edition behind the PDF."""
    meta = data["meta"]
    claims = {c["id"]: c for c in data["claims"]}
    conflicts = {d["id"]: d for d in data["conflicts"]}
    gaps = {g["id"]: g for g in data["gaps"]}
    sources = {s["id"]: s for s in data["sources"]}
    ctx = Context(claims, conflicts, gaps, svgs, {n for n, _ in docs}, t, images)

    def cite(sid):
        s = sources.get(sid, {})
        return (f"<li><code>{esc(sid)}</code> {esc(s.get('kind'))} <code>{esc(source_ref(s, meta, t))}</code> "
                f"<span class=\"quote\">“{esc(' '.join(str(s.get('quote', '')).split()))}”</span></li>")

    cited, bodies = {}, {}
    for name, markdown in docs:
        doc_ctx = Context(claims, conflicts, gaps, svgs, ctx.documents, t, images,
                          document=name if edition == "screen" else None)
        bodies[name] = to_html(document_body(markdown), doc_ctx)
        for tid, count in doc_ctx.occurrences.items():
            cited.setdefault(tid, {})[name] = count

    def where_links(tid):
        return ", ".join(f'<a href="#doc-{esc(n)}">{esc(titles.get(n, n))}</a>' for n in cited.get(tid, []))

    def segments(mine):
        return "".join(f'<i class="g-{g}" style="flex:{n}" title="{esc(t["grade"][g])} {n}"></i>'
                       for g in grade_order for n in [sum(1 for c in mine if c.get("grade") == g)] if n)

    tally = [("unrecorded" if g in UNRECORDED else "stated", t["grade"][g],
              sum(1 for c in claims.values() if c.get("grade") == g)) for g in grade_order]
    tally += [("conflict", t["conflicts"], len(conflicts)), ("gap", t["gaps"], len(gaps))]
    sections, nav, citation_sections = [], [], {}
    context_svg = svgs.get("context.svg")
    context_figure = ""
    if context_svg and not any(context_svg in body for body in bodies.values()):
        context_figure = figure(esc(t["context"]), "diagrams/context.svg", ctx)
    if delta:
        nav.append(f'<a href="#delta">{esc(t["delta"])}</a>')
        if edition == "screen":
            delta_ctx = Context(claims, conflicts, gaps, svgs, ctx.documents, t, images, document="delta")
            content = change_list(delta_ctx, titles)
            for tid, count in delta_ctx.occurrences.items():
                cited.setdefault(tid, {})["delta"] = count
        else:
            content = to_html("\n".join(delta), ctx, shift=0)
        sections.append(f'<section class="doc" id="delta">{content}</section>')
    if docs:
        nav.append(f'<p>{esc(t["documents"])}</p>')
    for name, _ in docs:
        mine = [c for c in claims.values() if c.get("doc") == name]
        n_conflict = sum(1 for d in conflicts if name in cited.get(d, []))
        n_gap = sum(1 for g in gaps if name in cited.get(g, []))
        badge = "".join(f'<span class="open{cls}" title="{esc(label)}" role="img" aria-label="{esc(label)}: {count}">'
                        f'{symbol} {count}</span>'
                        for cls, label, symbol, count in (("", t["conflicts"], "≠", n_conflict),
                                                         (" g", t["gaps"], "?", n_gap)) if count)
        bar = f'<span class="mini" aria-hidden="true">{segments(mine)}</span>' if mine else ""
        nav.append(f'<a class="docl" href="#doc-{esc(name)}"><span>{esc(titles.get(name, name))}</span>{badge}{bar}</a>')
        body = bodies[name]
        if edition == "screen":
            body = chapter_outline(body, name, t["chapter_contents"], citation_sections)
        sections.append(f'<section class="doc" id="doc-{esc(name)}"><h2>{esc(titles.get(name, name))}</h2>'
                        f"{body}</section>")

    if edition == "screen":
        nav.append(f'<a href="#summary">{esc(t["notation"])}</a>')
        summary = [f'<section class="doc" id="summary"><h2>{esc(t["notation"])}</h2>', context_figure,
                   f'<h3>{esc(t["record_status"])}</h3><div class="counts">'
                   + "".join(f'<div class="stat {cls}"><b>{n}</b> {esc(label)}</div>' for cls, label, n in tally)
                   + "</div>", f"<h3>{esc(t['legend'])}</h3>{legend(t)}"]
        summary.append(limitations_section(meta, t))
        if excluded := meta.get("not_applicable"):
            summary.append(f"<h3>{esc(t['not_applicable'])}</h3><ul>"
                           + "".join(f"<li>{esc(titles.get(n, n))}: {esc(r)}</li>" for n, r in excluded.items()) + "</ul>")
        sections.append("".join(summary) + "</section>")

    def cited_li(tid):
        if tid not in cited:
            return ""
        if edition == "screen":
            items = []
            for name, count in cited[tid].items():
                title = esc(t["delta"] if name == "delta" else titles.get(name, name))
                for number in range(1, count + 1):
                    anchor = citation_id(name, tid, number)
                    place = f"{title} · {esc(citation_sections[anchor])}" if anchor in citation_sections else title
                    label = f"{place} ({number})" if count > 1 else title
                    items.append(f'<a href="#{esc(anchor)}">{label}</a>')
            links = '<ul class="citation-links">' + "".join(f"<li>{item}</li>" for item in items) + '</ul>'
        else:
            links = where_links(tid)
        return f'<li class="cited">{esc(t["cited_in"])}: {links}</li>'

    def entry_head(entry):
        focus = ' tabindex="-1"' if edition == "screen" else ""
        badge = ctx.badge(entry["id"], entry.get("grade") in UNRECORDED, linked=False)
        return f'<div class="entry" id="{esc(entry["id"])}"{focus}><div class="head">{badge} '

    oq = [f'<section class="doc" id="open-questions"><h2>{esc(t["questions"])}</h2><h3>{esc(t["conflicts"])}</h3>']
    oq += [entry_head(d) + f'{esc(d["summary"])}</div><ul><li>{esc(t["reading"])}: {esc(t["readings"].get(d["reading"], d["reading"]))}</li>'
           + "".join(cite(s).replace("<li>", f"<li>{esc(t['intent'])}: ", 1) for s in d.get("intent", []))
           + "".join(cite(s).replace("<li>", f"<li>{esc(t['actual'])}: ", 1) for s in d.get("actual", []))
           + cited_li(d["id"]) + "</ul></div>" for d in conflicts.values()] or [f'<p class="empty">{esc(t["no_conflicts"])}</p>']
    oq.append(f"<h3>{esc(t['gaps'])}</h3>")
    oq += [entry_head(g) + f'{esc(g.get("statement") or t["gap_limit"])}</div><ul><li>{esc(t["why"])}: {esc(g["why"])}</li>'
           + cited_li(g["id"]) + "</ul></div>"
           for g in gaps.values()] or [f'<p class="empty">{esc(t["no_gaps"])}</p>']
    oq.append("</section>")
    nav.append(f'<a href="#open-questions">{esc(t["questions"])}</a>')
    sections.append("".join(oq))

    ev = [f'<section class="doc" id="evidence"><h2>{esc(t["evidence"])}</h2>']
    if edition == "print":
        ev.append(f'<h3>{esc(t["notation"])}</h3>{legend(t)}'
                  f'<h4>{esc(t["record_status"])}</h4><div class="table"><table class="tally"><thead><tr>'
                  f'<th scope="col">{esc(t["col_category"])}</th>'
                  + "".join(f'<th scope="col"><span class="swatch {cls}"></span>{esc(name)}</th>' for cls, name, _ in tally)
                  + f'</tr></thead><tbody><tr><th scope="row">{esc(t["col_count"])}</th>'
                  + "".join(f'<td>{n}</td>' for _, _, n in tally) + '</tr></tbody></table></div>')
    if not claims:
        ev.append(f'<p class="empty">{esc(t["no_claims"])}</p>')
    for name, _ in docs:
        mine = [c for c in claims.values() if c.get("doc") == name]
        if not mine:
            continue
        ev.append(f"<h3>{esc(titles.get(name, name))}</h3>")
        for c in mine:
            ev.append(entry_head(c) + f'{esc(t["grade"].get(c.get("grade"), c.get("grade")))}'
                      f'</div><p>{esc(c.get("statement", ""))}</p><ul>'
                      + "".join(cite(s) for s in c.get("sources", []))
                      + (f"<li>{esc(t['reasoning'])}: {esc(c['reasoning'])}</li>" if c.get("reasoning") else "")
                      + cited_li(c["id"]) + "</ul></div>")
    ev.append("</section>")
    nav.append(f'<a href="#evidence">{esc(t["evidence"])}</a>')
    sections.append("".join(ev))

    if edition == "print":
        return print_page(meta, sections, t, titles, stamp, issued, pal, logo,
                          context_figure=context_figure)
    landmarks = ["summary", "open-questions", "evidence", *(f"doc-{name}" for name, _ in docs)]
    if delta:
        landmarks.append("delta")
    current = ",\n".join(f'body:has(#{sid}:target, #{sid} :target) #report-index a[href="#{sid}"]'
                         for sid in landmarks if re.fullmatch(r"[\w-]+", sid))
    current += "{background:var(--accent-soft);color:var(--accent);border-inline-start-color:currentColor;font-weight:700}"
    title = meta.get("title") or meta["scope"]
    control = meta.get("document") or {}
    metadata = [(t["scope"], meta["scope"] if title != meta["scope"] else None),
                (t["prepared_for"], meta.get("prepared_for")), (t["prepared_by"], meta.get("prepared_by")),
                (t["version"], control.get("version")),
                (t["issued"] if meta.get("issued") else t["generated_on"], meta.get("issued") or issued),
                (t["classification"], control.get("classification"))]
    details = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in metadata if v)
    revisions = "".join(f'<p class="meta">{esc(label)} <code>{esc(sha[:20])}<wbr>{esc(sha[20:])}</code></p>'
                        for label, sha in revision_rows(meta, t))
    if delta:
        start, start_label = "delta", t["delta"]
    elif docs:
        first = docs[0][0]
        start, start_label = f"doc-{first}", t["document_start"]
    else:
        start, start_label = "summary", t["notation"]
    reading_key = "".join(f'<li><span class="tag {kind}">{tag}</span>{esc(t["legend_" + kind])}</li>'
                          for kind, tag in (("stated", "C-001"), ("unrecorded", "C-001?"),
                                            ("conflict", "D-001"), ("gap", "G-001")))
    starter = ('<div class="reader-start">'
               + (f'<p class="empty">{esc(t["no_documents"])}</p>' if not docs else '')
               + '<div class="reader-actions">'
               f'<a class="primary" href="#{esc(start)}">{esc(t["start_reading"] if docs else t["scope_notation"])}</a>'
               f'<a href="#open-questions">{esc(t["review_action"])} ({len(conflicts) + len(gaps)})</a></div>'
               + limitations_link(meta, t) +
               f'<details class="reader-help"><summary>{esc(t["reading_help"])}</summary><p>{esc(t["reader_intro"])}</p>'
               f'<ul class="reading-key" aria-label="{esc(t["legend"])}">{reading_key}</ul>'
               f'<p>{esc(t["find_in_page"])}</p><a href="#summary">{esc(t["scope_notation"])}</a></details></div>')
    return (f'<!doctype html>\n<html lang="{esc(meta["lang"])}">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{esc(title)} {esc(t['title'])}</title>\n{stamp}\n<style>{CSS}{READER_CSS}{current}{brand_css(pal)}</style>\n</head>\n<body>\n"
            f'<a class="skip" href="#{esc(start)}">{esc(t["skip_content"])}</a>'
            + edition_nav(t, "report") +
            f'<header><div class="inner"><div class="masthead"><div class="identity">{logo_html(logo, brand_name(meta))}'
            f'<p class="kicker">{esc(t["title"])}</p><h1>{esc(title)}</h1>'
            + (f"<dl>{details}</dl>" if details else "") +
            f'{revisions}{starter}'
            f'</div>{COVER_ART}</div></div></header>\n'
            f'<div class="shortcuts" role="navigation" aria-label="{esc(t["report"])}"><a href="#report-index">{esc(t["contents"])}</a>'
            f'<a href="#{esc(start)}">{esc(start_label)}</a><a href="#open-questions">{esc(t["review_short"])}</a><a href="#evidence">{esc(t["evidence"])}</a></div>'
            f'<div class="layout"><nav id="report-index" tabindex="-1" aria-label="{esc(t["contents"])}">'
            f'<h2>{esc(t["contents"])}</h2>{"".join(nav)}</nav>\n<main>\n'
            + "\n".join(sections) + "\n</main></div>\n</body>\n</html>\n")


def brand_name(meta):
    return ((meta.get("brand") or {}).get("name") or {}).get("value")


TAG_LINK = re.compile(r'<a class="tag[^"]*"[^>]*>[^<]*</a>')
NUMBERED = re.compile(r"<(h3|h4)>(.*?)</\1>|<figcaption>(.*?)</figcaption>", re.S)


def plain(fragment):
    return html.unescape(re.sub(r"<[^>]+>", "", TAG_LINK.sub("", fragment))).strip()


def number_sections(sections, t):
    """Chapter, section and figure numbers for the client edition, and the contents lines that point at them."""
    out, toc, chapter, appendix = [], [], 0, 0
    for sec in sections:
        sid = re.search(r'<section class="doc" id="([\w-]+)"', sec)[1]
        if sid == "evidence":
            label = chr(ord("A") + appendix)
            appendix += 1
            head = f"{t['appendix']} {label}"
        else:
            chapter += 1
            label = str(chapter)
            head = f"{label}."
        h2 = re.search(r"<h2>(.*?)</h2>", sec)
        toc.append(("l2", sid, f"{head} {plain(h2[1])}"))
        sec = sec[:h2.start()] + f"<h2>{esc(head)} {h2[1]}</h2>" + sec[h2.end():]
        h3 = h4 = fig = 0

        def number(m):
            nonlocal h3, h4, fig
            if m[3] is not None:
                fig += 1
                return f"<figcaption>{esc(t['figure'])} {label}-{fig} {m[3]}</figcaption>"
            if m[1] == "h3":
                h3, h4 = h3 + 1, 0
                num, hid = f"{label}.{h3}", f"{sid}-{h3}"
                toc.append(("l3", hid, f"{num} {plain(m[2])}"))
                return f'<h3 id="{hid}">{num} {m[2]}</h3>'
            h4 += 1
            return f"<h4>{label}.{h3}.{h4} {m[2]}</h4>"
        out.append(NUMBERED.sub(number, sec))
    return out, toc


def print_page(meta, sections, t, titles, stamp, issued, pal=None, logo=None, context_figure=""):
    doc = meta.get("document") or {}
    title = meta.get("title") or meta["scope"]
    rows = [(t["prepared_for"], meta.get("prepared_for")), (t["prepared_by"], meta.get("prepared_by")),
            (t["version"], doc.get("version")), (t["issued"] if meta.get("issued") else t["generated_on"], meta.get("issued") or issued),
            (t["classification"], doc.get("classification")), (t["scope"], meta["scope"]), *revision_rows(meta, t)]
    dl = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in rows if v)
    stamps = ""
    if doc.get("approvals"):
        stamps = ('<table class="stamps" aria-label="' + esc(t["approvals"]) + '"><tbody><tr>'
                  + "".join(f"<td>{esc(a.get('role', ''))}</td>" for a in doc["approvals"]) + "</tr><tr>"
                  + "".join(f'<td class="seal">{esc(a.get("name", ""))}</td>' for a in doc["approvals"])
                  + "</tr></tbody></table>")
    cover = (f'<section class="cover"><div class="cover-top">{logo_html(logo, brand_name(meta))}{stamps}</div>'
             f'<div class="cover-title"><div class="cover-copy"><p class="doctype">{esc(t["title"])}</p><h1>{esc(title)}</h1>'
             f'<p class="subtitle">{esc(doc.get("version") and t["version"] + " " + doc["version"] or "")}</p></div>{COVER_ART}</div>'
             f"<dl>{dl}</dl></section>")
    control = ""
    if doc.get("history"):
        control = (f'<section class="control"><h2>{esc(t["revision_history"])}</h2><div class="table"><table><thead><tr>'
                   + "".join(f"<th>{esc(h)}</th>" for h in (t["col_version"], t["col_date"], t["col_author"], t["col_desc"]))
                   + "</tr></thead><tbody>"
                   + "".join(f"<tr><td>{esc(h.get('version', ''))}</td><td>{esc(h.get('date', ''))}</td>"
                             f"<td>{esc(h.get('author', ''))}</td><td>{esc(h.get('summary', ''))}</td></tr>"
                             for h in doc["history"]) + "</tbody></table></div></section>")
    na = meta.get("not_applicable") or {}
    scope_rows = [(t["scope"], esc(meta["scope"]))]
    scope_rows.extend((label, f"<code>{esc(sha)}</code>") for label, sha in revision_rows(meta, t))
    if na:
        scope_rows.append((t["not_applicable"], "<ul>" + "".join(
            f"<li>{esc(titles.get(n, n))}: {esc(r)}</li>" for n, r in na.items()) + "</ul>"))
    intro = (f'<section class="doc" id="intro"><h2>{esc(t["intro"])}</h2>'
             f'<h3>{esc(t["doc_purpose"])}</h3><p>{esc(t["about_change"] if meta.get("base_revision") else t["about"])}</p>'
             f'<h3>{esc(t["applicability"])}</h3><div class="table"><table class="attrs"><tbody>'
             + "".join(f"<tr><th>{esc(k)}</th><td>{v}</td></tr>" for k, v in scope_rows)
             + f"</tbody></table></div>{limitations_section(meta, t)}{context_figure}</section>")
    body, lines = number_sections([intro] + sections, t)
    toc = (f'<section class="toc"><h2>{esc(t["contents"])}</h2><ol>'
           + "".join(f'<li class="{lvl}"><a href="#{hid}">{esc(text)}</a></li>' for lvl, hid, text in lines)
           + "</ol></section>")
    label = f"{title} {t['title']}"
    if doc.get("version"):
        label += f"  {t['version']} {doc['version']}"
    running = css_string(label)
    marking = css_string(doc.get("classification") or "")
    return (f'<!doctype html>\n<html lang="{esc(meta["lang"])}" data-theme="light">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{esc(title)} {esc(t['title'])}</title>\n{stamp}\n"
            f"<style>{CSS}\n{PRINT_CSS.replace('%(running)s', running).replace('%(marking)s', marking)}{brand_css(pal)}</style>\n"
            f"</head>\n<body class=\"print\">\n" + edition_nav(t, "print") +
            f'<p class="print-help">{esc(t["print_help"])}</p>'
            f"<main>\n{cover}\n{control}\n{toc}\n" + "\n".join(body) + "\n</main>\n</body>\n</html>\n")
