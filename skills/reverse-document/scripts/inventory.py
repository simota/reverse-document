#!/usr/bin/env python3
"""List the candidate surface a restored specification must account for.

    inventory.py <checkout> [--rev REV] [--path PREFIX]... [--out FRAGMENT.json]

Scans the tracked files at REV (not the working tree) with regular expressions for
HTTP routes, screens (page files, router entries, rendered templates), CLI
commands and options, environment variables, scheduled jobs, published and
consumed messages, and persisted
entities (tables, models), and lists the existing documents and test files. The
result is a ledger fragment: merge it with `ledger.py merge`. It records the --path
prefixes in meta.inventory_paths, where `ledger.py check` repeats the scan. Every item is a
candidate; the agent confirms it, covers it with a claim, or records why it is
out of scope. A miss here is not proof the surface is absent: frameworks the
patterns do not know need a manual pass (reference/evidence.md).
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gitio import GitError, Repo  # noqa: E402
import output  # noqa: E402
import sqlnames  # noqa: E402

SKIP_DIR = re.compile(r"(^|/)(node_modules|vendor|third_party|dist|build|out|target|\.git|\.venv|venv|__pycache__|coverage)/")
TEST_PATH = re.compile(r"(^|/)(tests?|spec|specs|__tests__|e2e|fixtures?)/|(^|/)(test_[^/]*|[^/]*_test\.\w+|[^/]*\.(test|spec)\.\w+)$")
DOC_PATH = re.compile(r"(^|/)(README|CHANGELOG|CONTRIBUTING|ARCHITECTURE|DESIGN|SPEC)[^/]*$|(^|/)(docs?|adr|adrs|decisions|rfcs?)/.*\.(md|mdx|rst|txt|adoc)$", re.I)
CODE_EXT = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".py", ".rb", ".go", ".java",
            ".kt", ".rs", ".php", ".cs", ".sql", ".prisma", ".ex", ".exs", ".scala"}
SCANNED_EXT = CODE_EXT | {".vue", ".erb", ".haml", ".slim"}

JS = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"}
ENV = r"([A-Z][A-Z0-9_]{1,})"
# (kind, pattern, name builder, extensions or None for all code files)
RULES = [
    ("route", re.compile(r"\b\w+\s*\.\s*(get|post|put|patch|delete|head|options|all)\s*\(\s*['\"`](/[^'\"`]*)", re.I),
     lambda m: f"{m[1].upper()} {m[2]}", JS | {".go"}),
    ("route", re.compile(r"@\w+(?:\.\w+)*\.(route|get|post|put|patch|delete)\(\s*['\"](/[^'\"]*)"),
     lambda m: f"{'ANY' if m[1] == 'route' else m[1].upper()} {m[2]}", {".py"}),
    ("route", re.compile(r"@(Get|Post|Put|Patch|Delete|Request)Mapping\(\s*(?:(?:value|path)\s*=\s*)?\{?\s*\"(/[^\"]*)"),
     lambda m: f"{'ANY' if m[1] == 'Request' else m[1].upper()} {m[2]}", {".java", ".kt"}),
    ("route", re.compile(r"\bHandle(?:Func)?\(\s*\"((?:[A-Z]+ )?/[^\"]*)\""),
     lambda m: m[1] if " " in m[1] else f"ANY {m[1]}", {".go"}),
    ("route", re.compile(r"^\s*(get|post|put|patch|delete)\s+['\"]([^'\"]+)", re.M),
     lambda m: f"{m[1].upper()} {m[2]}", {".rb"}),
    ("route", re.compile(r"^\s*resources?\s+:(\w+)", re.M), lambda m: f"resources {m[1]}", {".rb"}),
    ("command", re.compile(r"add_parser\(\s*['\"]([\w-]+)"), lambda m: f"subcommand {m[1]}", {".py"}),
    ("option", re.compile(r"add_argument\(\s*['\"](--[\w-]+)"), lambda m: m[1], {".py"}),
    ("command", re.compile(r"@(?:\w+\.)*command\(\s*(?:name\s*=\s*)?['\"]([\w-]+)"), lambda m: f"command {m[1]}", {".py"}),
    ("option", re.compile(r"@(?:\w+\.)*option\(\s*['\"](?:-\w,\s*['\"])?(--[\w-]+)"), lambda m: m[1], {".py"}),
    ("command", re.compile(r"\bUse:\s*\"([\w-]+)"), lambda m: f"command {m[1]}", {".go"}),
    ("command", re.compile(r"\.command\(\s*['\"]([\w-]+)"), lambda m: f"command {m[1]}", JS),
    ("option", re.compile(r"\.option\(\s*['\"][^'\"]*?(--[\w-]+)"), lambda m: m[1], JS),
    ("config", re.compile(r"process\.env\.(?:" + ENV + r")|process\.env\[\s*['\"]" + ENV), lambda m: m[1] or m[2], JS),
    ("config", re.compile(r"import\.meta\.env\." + ENV), lambda m: m[1], JS),
    ("config", re.compile(r"os\.(?:environ\.get\(|environ\[|getenv\()\s*['\"]" + ENV), lambda m: m[1], {".py"}),
    ("config", re.compile(r"os\.(?:Getenv|LookupEnv)\(\s*\"" + ENV), lambda m: m[1], {".go"}),
    ("config", re.compile(r"ENV(?:\.fetch\(|\[)\s*['\"]" + ENV), lambda m: m[1], {".rb"}),
    ("config", re.compile(r"System\.getenv\(\s*\"" + ENV), lambda m: m[1], {".java", ".kt", ".scala"}),
    ("config", re.compile(r"env::var\(\s*\"" + ENV), lambda m: m[1], {".rs"}),
    ("job", re.compile(r"\bcron\.schedule\(\s*['\"`]([^'\"`]+)"), lambda m: f"cron {m[1]}", JS),
    ("job", re.compile(r"@Scheduled\(\s*(?:cron\s*=\s*\"([^\"]+)\"|(fixed\w+\s*=\s*[^,)]+))"),
     lambda m: f"scheduled {m[1] or m[2]}", {".java", ".kt"}),
    ("job", re.compile(r"^class\s+(\w+)\s*<\s*(?:ApplicationJob|ActiveJob::Base)", re.M), lambda m: f"job {m[1]}", {".rb"}),
    ("job", re.compile(r"^\s*include\s+Sidekiq::(?:Job|Worker)", re.M), lambda m: "sidekiq job", {".rb"}),
    ("job", re.compile(r"@(?:\w+\.)?(?:shared_task|task)\b[^\n]*\n\s*(?:async\s+)?def\s+(\w+)"), lambda m: f"task {m[1]}", {".py"}),
    ("event", re.compile(r"\.(publish|subscribe|consume|sendToQueue)\(\s*['\"`]([\w.:/-]+)"),
     lambda m: f"{'publish' if m[1] in ('publish', 'sendToQueue') else 'consume'} {m[2]}", JS | {".py", ".go", ".rb"}),
    ("event", re.compile(r"@(KafkaListener|RabbitListener|SqsListener)\(\s*(?:topics|queues|value)?\s*=?\s*\{?\s*\"([^\"]+)\""),
     lambda m: f"consume {m[2]}", {".java", ".kt"}),
    ("entity", sqlnames.CREATE_NAME, lambda m: f"table {sqlnames.display(m[1])}", None),
    ("entity", re.compile(r"^model\s+(\w+)\s*\{", re.M), lambda m: f"model {m[1]}", {".prisma"}),
    ("entity", re.compile(r"^class\s+(\w+)\((?:\w+\.)*Model\)", re.M), lambda m: f"model {m[1]}", {".py"}),
    ("entity", re.compile(r"__tablename__\s*=\s*['\"](\w+)"), lambda m: f"table {m[1]}", {".py"}),
    ("entity", re.compile(r"create_table\s+[:'\"](\w+)"), lambda m: f"table {m[1]}", {".rb"}),
    ("entity", re.compile(r"@Entity\b[^\n]*\n(?:\s*@[^\n]*\n)*\s*(?:export\s+)?(?:public\s+)?(?:abstract\s+)?class\s+(\w+)"),
     lambda m: f"entity {m[1]}", JS | {".java", ".kt"}),
]
SCREEN_RULES = [
    (re.compile(r"<Route\b[^>]*\bpath=[\"'{`]+([^\"'`}]+)"), JS, False),
    (re.compile(r"\bpath:\s*['\"`](/[^'\"`]*)['\"`]"), JS | {".vue"}, True),
    (re.compile(r"\bres\.render\(\s*['\"`]([\w/.-]+)"), JS, False),
    (re.compile(r"\brender\(\s*request,\s*['\"]([\w/.-]+\.html)"), {".py"}, False),
    (re.compile(r"\brender_template\(\s*['\"]([\w/.-]+)"), {".py"}, False),
]
ROUTER_FILE = re.compile(r"(?i)rout(er|es|ing)[^/]*$")
NEXT_PAGE = re.compile(r"(?:^|/)app/(?!api/)(.*?)/?page\.(?:tsx|jsx|ts|js)$")
NEXT_MDX_PAGE = re.compile(r"(?:^|/)app/(?!api/)((?:[^/]+/)*)page\.mdx$")
NEXT_INTERCEPT = re.compile(r"\(\.{1,3}\)")
PAGES_DIR = re.compile(r"(?:^|/)pages/(?!api/|_app|_document|_error)(.+?)\.(?:tsx|jsx|ts|js|vue)$")
VIEW_FILE = re.compile(r"(?:^|/)app/views/(?!layouts/)([\w/]+?)/([a-z]\w*)\.html\.\w+$")
NEXT_ROUTE = re.compile(r"(?:^|/)app/(.*?)/?route\.(?:ts|js|tsx|jsx|mjs)$")
NEXT_API = re.compile(r"(?:^|/)pages/api/(.*?)\.(?:ts|js|tsx|jsx)$")
ONCE = {"config", "entity", "option", "screen", "event"}


def scan(repo, prefixes=()):
    items, docs, tests = [], [], 0
    seen = set()
    paths = [p for p in repo.paths()
             if not SKIP_DIR.search(p) and (not prefixes or p.startswith(tuple(prefixes)))]
    code = []
    for p in paths:
        mdx_page = NEXT_MDX_PAGE.search(p)
        if mdx_page and not TEST_PATH.search(p):
            parts = mdx_page[1].strip("/").split("/")
            if any(part.startswith("_") or NEXT_INTERCEPT.match(part) for part in parts):
                continue
            route = "/".join(part for part in parts
                             if part and not part.startswith("@")
                             and not (part.startswith("(") and part.endswith(")")))
            add(items, seen, "screen", f"/{route}", f"{p}:1")
        elif DOC_PATH.search(p) and Path(p).suffix not in SCANNED_EXT:
            docs.append(p)
        elif TEST_PATH.search(p):
            tests += 1
        elif Path(p).suffix in SCANNED_EXT:
            code.append(p)
            for pattern in (NEXT_PAGE, PAGES_DIR):
                m = pattern.search(p)
                if m:
                    route = re.sub(r"(^|/)index$", "", m[1]).strip("/")
                    route = re.sub(r"\([^)/]*\)/?", "", route).strip("/")
                    add(items, seen, "screen", f"/{route}", f"{p}:1")
            m = VIEW_FILE.search(p)
            if m:
                add(items, seen, "screen", f"{m[1]}#{m[2]}", f"{p}:1")
            for pattern, base in ((NEXT_ROUTE, ""), (NEXT_API, "api/")):
                m = pattern.search(p)
                if m:
                    route = re.sub(r"(^|/)index$", "", base + m[1]).strip("/")
                    add(items, seen, "route", f"ANY /{route}", f"{p}:1")
    for path, text in repo.read_many(code):
        ext = Path(path).suffix
        for pattern, exts, router_only in SCREEN_RULES:
            if ext not in exts or (router_only and not ROUTER_FILE.search(path)):
                continue
            for m in pattern.finditer(text):
                add(items, seen, "screen", m[1], f"{path}:{text.count(chr(10), 0, m.start()) + 1}")
        for kind, pattern, build, exts in RULES:
            if exts is not None and ext not in exts:
                continue
            for m in pattern.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                add(items, seen, kind, build(m), f"{path}:{line}")
    for i, item in enumerate(items, 1):
        item["id"] = f"I-{i:03d}"
    return items, sorted(docs), tests


def identity(kind, name, where):
    return (kind, name) if kind in ONCE else (kind, name, where)


def tally(items):
    counts = {}
    for item in items:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    return ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))


def add(items, seen, kind, name, where):
    key = identity(kind, name, where)
    if key in seen:
        return
    seen.add(key)
    items.append({"id": None, "kind": kind, "name": name, "where": where, "out_of_scope": None})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo")
    parser.add_argument("--rev", default="HEAD")
    parser.add_argument("--path", action="append", default=[], help="only paths under this prefix")
    parser.add_argument("--out", help="write the fragment here instead of stdout")
    args = parser.parse_args(argv)
    try:
        repo = Repo(args.repo, args.rev)
        target = output.file(args.out, repo.root) if args.out else None
    except (GitError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    items, docs, tests = scan(repo, args.path)
    fragment = {"meta": {"existing_docs": docs, "test_files": tests, "inventory_paths": args.path}, "inventory": items}
    text = json.dumps(fragment, ensure_ascii=False, indent=2) + "\n"
    if target:
        target.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    summary = tally(items) or "no surface matched"
    print(f"{summary}; {len(docs)} documents, {tests} test files at {repo.revision[:12]}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
