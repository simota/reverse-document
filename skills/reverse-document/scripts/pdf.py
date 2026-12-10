#!/usr/bin/env python3
"""Print the client edition (print.html) to <out>/specification.pdf, or the summary deck
(slides.html, 16:9) to <out>/slides.pdf.

    pdf.py <out> [--slides] [--timeout SECONDS]

Refuses unless `ledger.py check <out>` passes and print.html carries no local
path, since the PDF travels alone. Drives headless Chrome or Chromium ($CHROME
names the binary) over --remote-debugging-pipe and prints A4 with the page's own
page sizes (wide diagrams on landscape pages), page numbers, and a bookmark per
heading. Writes specification.pdf.json beside it with the digests the gate uses
to tell a stale PDF. Standard library only; needs a POSIX host.
"""
import argparse
import base64
import html
import json
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger  # noqa: E402
import output  # noqa: E402
from labels import TEXT  # noqa: E402

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
]


class PrintError(Exception):
    pass


SLIDE_WIDTH_PT = 960
SLIDE_TEXT_PT = 7


COMMIT_ID = re.compile(r"(?<![0-9A-Za-z])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{7,40}(?![0-9A-Za-z])")
DECK_JARGON = ledger.CODE_LIKE + [
    re.compile(r"(?<![A-Za-z0-9])(?:backend|frontend|API|DB|SQL|JSON|React|Vue|ECS|EC2|S3|CDN|CloudFront|ALB|ELB|"
               r"SMTP|SES|SQS|DLQ|AWS|GCP|Azure|Lambda|Redis|Docker|Kubernetes|HTTP|SDK|CSRF|JWT|OAuth|[Ww]ebhook|[Cc]ookie)"
               r"(?![A-Za-z0-9])"),
    re.compile(r"(?<![A-Za-z0-9-])X(?:-[A-Z][A-Za-z]+)+(?![A-Za-z0-9-])|(?<![A-Za-z0-9-])(?:Content|Set|User|Cache|Access)"
               r"(?:-[A-Z][A-Za-z]+)+(?![A-Za-z0-9-])"),
    re.compile(r"バックエンド|フロントエンド|エンドポイント|マニフェスト|エスケープ|キュー|セッション|マイグレーション|デプロイ|リポジトリ|ペイロード"
               r"|環境変数|テーブル|キャッシュ|ドロワー|モーダル"),
    re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b"),
    re.compile(r"[\w./-]+\.(?:c|cs|css|go|html|java|js|json|jsx|kt|md|php|py|rb|rs|scss|sql|swift|toml|ts|tsx|vue|yaml|yml)\b"),
    COMMIT_ID,
]
# In a Japanese deck a word in lower-case Latin letters is a value, a key or a setting, not a word the reader uses.
DECK_JARGON_JA = [re.compile(r"(?<![A-Za-z0-9_.-])[a-z][a-z0-9]*(?:-[a-z0-9]+)*(?![A-Za-z0-9_.-])")]
STATUS_CODE = re.compile(r"(?<![\d,.])(?:200|201|204|301|302|304|400|401|403|404|409|422|429|500|502|503|504)"
                         r"(?!\d|[,.]\d|\s*(?:円|件|文字|名|人|個|日|分|秒|時間|px|%|万))")
STATUS_PREFIX = re.compile(r"(?:\bHTTP|\bstatus(?: code)?|\b(?:responds?|fails?|rejects?)(?: (?:it|requests?))? with"
                           r"|ステータス(?:コード)?)\s*[:：]?\s*$", re.I)
STATUS_SUFFIX = re.compile(r"\s*(?:response\b|status\b|error\b|応答|エラー|を返)", re.I)


def find_chrome():
    named = os.environ.get("CHROME")
    for candidate in [named] if named else CHROME_CANDIDATES:
        exe = candidate if os.path.isabs(candidate) and os.path.exists(candidate) else shutil.which(candidate)
        if exe:
            return exe
    raise PrintError("no Chrome or Chromium found; set CHROME to its binary")


class Browser:
    """Headless Chrome driven over --remote-debugging-pipe (NUL-separated JSON)."""

    def __init__(self, timeout):
        if os.name != "posix":
            raise PrintError("pdf.py drives Chrome over a pipe and needs a POSIX host")
        executable = find_chrome()
        self.timeout = timeout
        self.profile = tempfile.mkdtemp(prefix="reverse-document-chrome-")
        self.proc, self.to_child, self.from_child = None, None, None
        self.buffer, self.next_id, self.events = b"", 0, []
        to_child_r = from_child_w = None

        def wire():
            # Chrome reads commands on fd 3 and answers on fd 4. Park the
            # pipe ends above both first so neither dup2 clobbers the other.
            a, b = os.dup(to_child_r), os.dup(from_child_w)
            while a in (3, 4) or b in (3, 4):
                a, b = os.dup(a), os.dup(b)
            os.dup2(a, 3)
            os.dup2(b, 4)

        root = ["--no-sandbox"] if os.geteuid() == 0 else []
        try:
            to_child_r, self.to_child = os.pipe()
            self.from_child, from_child_w = os.pipe()
            self.proc = subprocess.Popen(
                [executable, "--headless=new", "--remote-debugging-pipe", "--disable-gpu", "--no-first-run",
                 "--no-default-browser-check", f"--user-data-dir={self.profile}", *root, "about:blank"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                preexec_fn=wire, pass_fds=(3, 4), close_fds=True)
            os.close(to_child_r)
            os.close(from_child_w)
            to_child_r = from_child_w = None
            self.version = self.call("Browser.getVersion").get("product", "")
            target = self.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            self.session = self.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            self.call("Page.enable", session=True)
        except BaseException as exc:
            # A failed handshake must not leave a Chrome process, profile or
            # pipe behind. Do not wait for another handshake during cleanup.
            self.close(graceful=False)
            if isinstance(exc, OSError):
                raise PrintError(f"cannot start the browser: {exc}") from exc
            raise
        finally:
            for fd in (to_child_r, from_child_w):
                if fd is not None:
                    os.close(fd)

    def _read(self, deadline):
        while b"\0" not in self.buffer:
            left = deadline - time.monotonic()
            if left <= 0 or self.proc.poll() is not None:
                raise PrintError("the browser stopped answering" if left > 0 else "the browser timed out")
            if select.select([self.from_child], [], [], min(left, 0.5))[0]:
                chunk = os.read(self.from_child, 1 << 20)
                if not chunk:
                    raise PrintError("the browser closed its pipe (it may need to run outside a sandbox)")
                self.buffer += chunk
        raw, self.buffer = self.buffer.split(b"\0", 1)
        return json.loads(raw)

    def call(self, method, params=None, session=False):
        self.next_id += 1
        message = {"id": self.next_id, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = self.session
        os.write(self.to_child, json.dumps(message).encode() + b"\0")
        deadline = time.monotonic() + self.timeout
        while True:
            reply = self._read(deadline)
            if reply.get("id") == self.next_id:
                if "error" in reply:
                    raise PrintError(f"{method}: {reply['error'].get('message')}")
                return reply.get("result", {})
            self.events.append(reply)

    def wait_event(self, name):
        deadline = time.monotonic() + self.timeout
        while True:
            for i, event in enumerate(self.events):
                if event.get("method") == name:
                    del self.events[:i + 1]
                    return
            self.events.append(self._read(deadline))

    def print_pdf(self, url):
        self.events.clear()
        self.call("Emulation.setEmulatedMedia", {"media": "print"}, session=True)
        result = self.call("Page.navigate", {"url": url}, session=True)
        if result.get("errorText"):
            raise PrintError(f"cannot load {url}: {result['errorText']}")
        self.wait_event("Page.loadEventFired")
        self.call("Runtime.evaluate", {"expression": "document.fonts.ready.then(() => true)", "awaitPromise": True},
                  session=True)
        layout = self.call("Runtime.evaluate", {"expression": """(() => {
            if (!document.body.classList.contains('deck')) return {overflow: [], small: []};
            const slides = [...document.querySelectorAll('.slide')];
            const overflow = slides.flatMap((slide, index) => {
                const boxes = [...slide.querySelectorAll('.in, .body')];
                return boxes.some(box => box.scrollHeight > box.clientHeight + 2 ||
                                         box.scrollWidth > box.clientWidth + 2) ? [index + 1] : [];
            });
            const small = slides.flatMap((slide, index) => [...slide.querySelectorAll('svg')].flatMap(svg => {
                const box = svg.viewBox.baseVal, wide = box && box.width || svg.width.baseVal.value;
                const sizes = [...svg.querySelectorAll('text')].map(t => parseFloat(getComputedStyle(t).fontSize));
                if (!wide || !sizes.length) return [];
                const pt = Math.min(...sizes) * svg.getBoundingClientRect().width / wide * %s / slide.clientWidth;
                return pt < %s ? [[index + 1, Math.floor(pt * 10) / 10]] : [];
            }));
            return {overflow, small};
        })()""" % (SLIDE_WIDTH_PT, SLIDE_TEXT_PT), "returnByValue": True}, session=True)
        found = layout.get("result", {}).get("value")
        if "exceptionDetails" in layout or not isinstance(found, dict):
            raise PrintError("cannot verify the slide layout before printing")
        overflow, self.small_slides = found["overflow"], found["small"]
        if overflow:
            raise PrintError("content overflows slide(s) " + ", ".join(map(str, overflow))
                             + "; split long statements, feature descriptions or screen items before printing")
        result = self.call("Page.printToPDF", {
            "printBackground": True, "preferCSSPageSize": True, "displayHeaderFooter": False,
            "generateDocumentOutline": True, "generateTaggedPDF": True,
            "marginTop": 0, "marginBottom": 0, "marginLeft": 0, "marginRight": 0,
        }, session=True)
        return base64.b64decode(result["data"])

    def close(self, graceful=True):
        if self.proc is not None and self.proc.poll() is None:
            if graceful:
                try:
                    self.call("Browser.close")
                except (PrintError, OSError, ValueError):
                    pass
            else:
                self.proc.kill()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        for name in ("to_child", "from_child"):
            fd = getattr(self, name, None)
            if fd is not None:
                os.close(fd)
                setattr(self, name, None)
        shutil.rmtree(self.profile, ignore_errors=True)


def page_count(data):
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))


OBJ = re.compile(rb"(\d+) 0 obj\s*(.*?)endobj", re.S)
REF = rb"(\d+) 0 R"


def pdf_text(raw):
    if raw.startswith(b"<"):
        data = bytes.fromhex(raw[1:-1].decode("ascii"))
    else:
        data = re.sub(rb"\\([()\\])", rb"\1", raw[1:-1])
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be", "replace")
    return data.decode("latin-1")


def page_locations(data):
    """Resolve Chrome's outline and named evidence destinations against the same printed page tree."""
    objs = {int(m.group(1)): m.group(2) for m in OBJ.finditer(data)}
    catalog = next((b for b in objs.values() if re.search(rb"/Type\s*/Catalog", b)), None)
    pages = re.search(rb"/Pages\s+" + REF, catalog or b"")
    if not pages:
        return [], {}
    order, stack = [], [int(pages.group(1))]
    while stack:
        n = stack.pop()
        body = objs.get(n, b"")
        kids = re.search(rb"/Kids\s*\[([^\]]*)\]", body)
        if kids and re.search(rb"/Type\s*/Pages", body):
            stack += [int(k) for k in reversed(re.findall(REF, kids.group(1)))]
        else:
            order.append(n)
    number = {n: i for i, n in enumerate(order, 1)}
    dests = re.search(rb"/Dests\s+" + REF, catalog)
    destinations = objs.get(int(dests.group(1)), b"") if dests else b""
    evidence = {tag.decode("ascii"): number[int(ref)] for tag, ref in
                re.findall(rb"/([CDG]-\d+)\s*\[\s*" + REF, destinations) if int(ref) in number}
    outlines = re.search(rb"/Outlines\s+" + REF, catalog)
    root = objs.get(int(outlines.group(1)), b"") if outlines else b""
    found, pending = [], []
    first = re.search(rb"/First\s+" + REF, root)
    node = int(first.group(1)) if first else None
    while node is not None or pending:
        if node is None:
            node = pending.pop()
            continue
        body = objs.get(node, b"")
        title = re.search(rb"/Title\s*(<[0-9A-Fa-f]*>|\((?:\\.|[^\\)])*\))", body)
        dest = re.search(rb"/Dest\s*\[\s*" + REF, body)
        if title and dest:
            found.append((pdf_text(title.group(1)), number.get(int(dest.group(1)))))
        nxt = re.search(rb"/Next\s+" + REF, body)
        child = re.search(rb"/First\s+" + REF, body)
        if nxt:
            pending.append(int(nxt.group(1)))
        node = int(child.group(1)) if child else None
    return found, evidence


def outline(data):
    return page_locations(data)[0]


def number_contents(page_html, marks):
    """Add each section's page to its line in the contents."""
    pages = {}
    for title, page in marks:
        pages.setdefault(title, page)
    def add(m):
        page = pages.get(html.unescape(m.group(2)))
        if page is None:
            return m.group(0)
        return f'{m.group(1)}{m.group(2)}</a><span class="leader"></span><span class="pg">{page}</span></li>'
    toc = re.search(r'<section class="toc"><h2>[^<]*</h2><ol>.*?</ol>', page_html, re.S)
    if not toc:
        return page_html
    numbered = re.sub(r'(<li[^>]*><a href="#[\w-]+">)([^<]*)</a></li>', add, toc.group(0))
    return page_html[:toc.start()] + numbered + page_html[toc.end():]


def numbered_specification(page_html, marks, destinations, lang):
    numbered = number_contents(page_html, marks)

    def citation(match):
        page = destinations.get(match[2])
        if page is None:
            return match[0]
        label = TEXT[lang]["page_ref"].format(page=page)
        return f'{match[1]}{match[3]} · {label}</a>'

    return re.sub(r'(<a class="tag [\w-]+" href="#([CDG]-\d+)"[^>]*>)([CDG]-\d+\??)</a>', citation, numbered)


def small_text(page_html):
    """Captions of diagrams too wide to print their smallest text at 8pt or more."""
    return [html.unescape(m.group(1)) for m in
            re.finditer(r'<figure\b[^>]*\bclass="(?:[^"\s]+\s+)*wide(?:\s+[^"\s]+)*"[^>]*>.*?<figcaption>(.*?)</figcaption>',
                        page_html, re.S)]


def jargon(page_html):
    """Words on the slides, diagrams included, that read as code, a setting, a file name or a system part; a screen's
    route, a box's second line, a diagram's legend and the cover's document details are left out."""
    patterns = DECK_JARGON + (DECK_JARGON_JA if re.search(r'<html lang="ja"', page_html) else [])
    text = re.sub(r"<head\b.*?</head>|<style\b.*?</style>|<text class=\"(?:sub|legend)\"[^>]*>.*?</text>"
                  r"|<code class=\"route\">.*?</code>|<dl class=\"cover-meta\">.*?</dl>", " ", page_html, flags=re.S)
    spans = {html.unescape(m) for m in re.findall(r"<code>(.*?)</code>", text, flags=re.S)}
    text = html.unescape(re.sub(r"<code>.*?</code>|<[^>]+>", " ", text, flags=re.S))
    codes = {m.group() for m in STATUS_CODE.finditer(text)
             if STATUS_PREFIX.search(text[max(0, m.start() - 32):m.start()]) or STATUS_SUFFIX.match(text, m.end())}
    return sorted(spans | codes | {m.group(0) for pattern in patterns for m in pattern.finditer(text)})


def make_pdf(out, timeout=120.0, browser=Browser, target=ledger.PDF):
    out = Path(out)
    printed = tuple(f"{name} is stale" for name in ledger.PRINTED)
    problems = [p for p in ledger.check(out)[0] if not p.startswith(printed)]
    if problems:
        raise PrintError("the gate does not pass; fix these first:\n" + "\n".join(f"MISS {p}" for p in problems))
    meta = ledger.load(out / "ledger.json")["meta"]
    try:
        out = output.directory(out, meta.get("repo"))
        pdf = output.file(out / target)
        sidecar = output.file(out / f"{target}.json")
    except (OSError, ValueError) as exc:
        raise PrintError(f"unsafe output: {exc}") from exc
    source = out / ledger.PRINTED[target]
    found = ledger.leaks(source.read_text(encoding="utf-8"), meta, out)
    if found:
        raise PrintError(f"{source.name} contains {', '.join(found)}")
    chrome = browser(timeout)
    work = tempfile.mkdtemp(prefix="reverse-document-print-")
    try:
        data = chrome.print_pdf(source.as_uri())
        marks = []
        if target == ledger.PDF:
            original = source.read_text(encoding="utf-8")
            current = original
            for attempt in range(5):
                marks, destinations = page_locations(data)
                numbered = numbered_specification(original, marks, destinations, meta["lang"])
                if numbered == current:
                    break
                if attempt == 4:
                    raise PrintError("the specification's page references did not stabilize after pagination")
                current = numbered
                numbered_path = Path(work) / f"numbered-{attempt}.html"
                numbered_path.write_text(numbered, encoding="utf-8")
                data = chrome.print_pdf(numbered_path.as_uri())
        version = chrome.version
        small = chrome.small_slides
    finally:
        chrome.close()
        shutil.rmtree(work, ignore_errors=True)
    if not data.startswith(b"%PDF"):
        raise PrintError("the browser did not return a PDF")
    pdf.write_bytes(data)
    record = {"source": source.name, "source_sha256": ledger.file_sha(source), "pdf_sha256": ledger.file_sha(pdf),
              "pages": page_count(data), "contents_numbered": bool(marks), "browser": version,
              "small_text_diagrams": small_text(source.read_text(encoding="utf-8"))}
    if target == "slides.pdf":
        record["jargon"] = jargon(source.read_text(encoding="utf-8"))
        record["small_text_slides"] = small
    sidecar.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return pdf, record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out")
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--slides", action="store_true", help="print the summary deck to slides.pdf instead")
    args = parser.parse_args(argv)
    try:
        pdf, record = make_pdf(args.out, args.timeout, target="slides.pdf" if args.slides else ledger.PDF)
    except PrintError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {pdf} ({record['pages']} pages, {record['browser']})")
    for caption in record["small_text_diagrams"]:
        print(f"warning: {caption} is too wide to print its text at 8pt; split it (a feature-mode restoration) "
              "or check it in report.html", file=sys.stderr)
    for n, pt in record.get("small_text_slides", []):
        print(f"warning: the diagram on slide {n} prints its smallest text at {pt}pt (under {SLIDE_TEXT_PT}pt); "
              "shorten its labels and box names in the model or split the elements apart", file=sys.stderr)
    if record.get("jargon"):
        print("warning: the slides show words a business reader cannot act on: " + ", ".join(record["jargon"])
              + "; describe the behaviour in business terms in the statement or model text "
              "(file and setting names stay in the sources)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
