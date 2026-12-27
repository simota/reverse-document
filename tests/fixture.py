"""A small repository and a valid restoration of it, for the offline tests."""
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / "skills" / "reverse-document"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}

FILES = {
    "src/app.js": (
        "const express = require('express')\n"
        "const app = express()\n"
        "const LIMIT = Number(process.env.CREDIT_LIMIT || 500)\n"
        "app.post('/orders', (req, res) => {\n"
        "  if (req.body.total > LIMIT) return res.status(422).json({ error: 'over_limit' })\n"
        "  res.status(201).end()\n"
        "})\n"
    ),
    "db/schema.sql": "CREATE TABLE orders (id INTEGER PRIMARY KEY, total INTEGER NOT NULL);\n",
    "tests/app.test.js": (
        "test('rejects orders over the credit limit', () => {\n"
        "  app.get('/debug', () => {})\n"
        "})\n"
    ),
    "README.md": "# Shop\n",
    "web/orders.html": "<form><input name=\"total\"><button>Place order</button></form>\n",
    "src/jobs.js": "cron.schedule('0 3 * * *', purgeOld)\nbus.publish('order.placed', { id })\n",
}


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                          text=True, env=GIT_ENV).stdout.strip()


@functools.cache
def _template():
    """The shop repository, built by git once per process; make_repo copies it."""
    holder = tempfile.TemporaryDirectory()
    root = Path(holder.name) / "shop"
    root.mkdir()
    git(root, "init", "-q", "-b", "main", "--template=")  # The sample hooks double the files to copy.
    for rel, text in FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "Add order intake (#12)\n\nOrders above the customer's credit limit are refused.")
    return holder, root, git(root, "rev-parse", "HEAD")


def make_repo(base):
    """A repository of its own for each caller: tests commit to it, edit it and delete from it."""
    _, template, sha = _template()
    root = Path(base) / "shop"
    shutil.copytree(template, root, symlinks=True)
    return root, sha


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def ledger(root, sha):
    return {
        "meta": {"repo": str(root), "revision": sha, "lang": "en", "mode": "system",
                 "review_skipped": "the requester asked for the specification alone",
                 "scope": "the shop", "documents": ["rules", "interfaces"],
                 "not_applicable": {d: "not requested" for d in
                                    ("overview", "glossary", "requirements", "features", "screens", "flows", "data-model", "database", "api", "events", "jobs",
                                     "non-functional", "decisions", "history")}},
        "inventory": [
            {"id": "I-001", "kind": "route", "name": "POST /orders", "where": "src/app.js:4", "out_of_scope": None},
            {"id": "I-002", "kind": "config", "name": "CREDIT_LIMIT", "where": "src/app.js:3", "out_of_scope": None},
            {"id": "I-003", "kind": "entity", "name": "table orders", "where": "db/schema.sql:1",
             "out_of_scope": "not requested"},
            {"id": "I-004", "kind": "job", "name": "cron 0 3 * * *", "where": "src/jobs.js:1",
             "out_of_scope": "not requested"},
            {"id": "I-005", "kind": "event", "name": "publish order.placed", "where": "src/jobs.js:2",
             "out_of_scope": "not requested"},
        ],
        "sources": [
            {"id": "S-001", "kind": "pr", "ref": "#12", "quote": "Orders above the credit limit must be refused"},
            {"id": "S-002", "kind": "test", "ref": "tests/app.test.js:1", "quote": "rejects orders over the credit limit"},
            {"id": "S-003", "kind": "code", "ref": "src/app.js:5", "quote": "res.status(422).json({ error: 'over_limit' })"},
            {"id": "S-004", "kind": "config", "ref": "src/app.js:3", "quote": "process.env.CREDIT_LIMIT || 500"},
            {"id": "S-005", "kind": "commit", "ref": sha[:10], "quote": "Orders above the customer's credit limit are refused."},
        ],
        "claims": [
            {"id": "C-001", "doc": "rules", "statement": "An order above the credit limit is refused.",
             "grade": "stated", "sources": ["S-001", "S-002", "S-005"], "covers": []},
            {"id": "C-002", "doc": "interfaces", "statement": "POST /orders answers 422 over_limit when refused.",
             "grade": "implemented", "sources": ["S-003"], "covers": ["I-001"]},
            {"id": "C-003", "doc": "rules", "statement": "The limit defaults to 500 and is set by CREDIT_LIMIT.",
             "grade": "implemented", "sources": ["S-004"], "covers": ["I-002"]},
        ],
        "conflicts": [],
        "gaps": [
            {"id": "G-001", "doc": "rules", "question": "Which currency is the limit in?",
             "why": "the rule cannot be applied without it", "ask": "the product owner"},
        ],
    }


SPEC = {
    "rules": (
        "# Business rules\n\n"
        "<!-- context -->\nThis document lists the rules an order must satisfy.\n\n"
        "## Credit limit\n\n"
        "An order whose total is above the customer's credit limit is refused [C-001].\n"
        "The limit is 500 unless the operator sets another [C-003?]; its currency is not recorded [G-001].\n"
    ),
    "interfaces": (
        "# Interfaces\n\n"
        "| Endpoint | Refusal |\n|---|---|\n"
        "| `POST /orders` | `422` with `over_limit` [C-002?] |\n"
    ),
}

PR = {"number": 12, "title": "Add order intake",
      "body": "Orders above the credit limit must be refused.", "comments": [], "reviews": []}


def with_model(data):
    """The same restoration with a model: one table, one screen, a state machine and an actor."""
    meta = data["meta"]
    meta["documents"] += ["database", "screens"]
    for doc in ("database", "screens"):
        del meta["not_applicable"][doc]
    data["inventory"][2]["out_of_scope"] = None
    data["sources"] += [
        {"id": "S-006", "kind": "migration", "ref": "db/schema.sql:1", "quote": "total INTEGER NOT NULL"},
        {"id": "S-007", "kind": "ui", "ref": "web/orders.html:1", "quote": "<button>Place order</button>"},
    ]
    data["claims"] += [
        {"id": "C-004", "doc": "database", "statement": "An order records its total.", "grade": "implemented",
         "sources": ["S-006"]},
        {"id": "C-005", "doc": "screens", "statement": "The order form places an order.", "grade": "implemented",
         "sources": ["S-007"]},
    ]
    data["entities"] = [{"id": "E-001", "name": "orders", "label": "Order <draft>", "description": "One order.",
                         "ref": "db/schema.sql:1", "tags": ["C-004"], "covers": [], "columns": [
                             {"name": "id", "type": "INTEGER", "nullable": False, "key": "PK", "ref": "db/schema.sql:1"},
                             {"name": "total", "type": "INTEGER", "nullable": False, "key": "", "ref": "db/schema.sql:1",
                              "meaning": "Order total", "tags": ["C-004"]}]}]
    data["relations"] = []
    data["screens"] = [{"id": "V-001", "name": "Order form", "route": "/orders/new", "purpose": "Place an order",
                        "sources": ["S-007"], "tags": ["C-005"], "covers": [],
                        "items": [{"name": "Place order", "kind": "action", "spec": "Submits the order", "tags": ["C-005"]}]}]
    data["transitions"] = [{"id": "T-001", "from": None, "to": "V-001", "trigger": "open", "tags": ["C-005"]}]
    data["machines"] = [{"id": "M-001", "name": "Order", "entity": "E-001",
                         "states": [{"name": "placed", "tags": ["C-001"]}, {"name": "void", "tags": ["G-001"]}],
                         "transitions": [{"from": "[*]", "to": "placed", "event": "place", "tags": ["C-001"]},
                                         {"from": "placed", "to": "void", "event": "?", "tags": ["G-001"]}]}]
    data["actors"] = [{"id": "A-001", "name": "Customer", "kind": "person", "interaction": "places orders",
                       "tags": ["C-001"]}]
    return data


def with_review(data):
    """The same restoration with its implementation review: a pass per lens and one finding."""
    import review

    del data["meta"]["review_skipped"]
    items = [i["id"] for i in data["inventory"] if i["out_of_scope"] is None]
    data["reviews"] = [{"id": f"L-{n:03d}", "lens": lens, "examined": f"Read the order handler for {lens}.",
                        "covers": items} for n, lens in enumerate(review.LENSES, 1)]
    data["findings"] = [{
        "id": "R-001", "title": "An order without a total bypasses the limit", "kind": "implementation",
        "lens": "correctness", "severity": "high", "confidence": "confirmed",
        "problem": "The handler compares the total without checking that one was sent, against [C-001].",
        "scenario": "`POST /orders` with an empty object: the comparison is false and the answer is 201.",
        "impact": "Orders of unknown value are accepted.",
        "refutation": "Read the handler and the test; neither validates the body.",
        "proposal": "Refuse a total that is not a finite number.",
        "concerns": ["C-001", "G-001"], "sources": ["S-003"]}]
    return data


def make_out(base, root, sha):
    out = Path(base) / "out"
    write(out / "ledger.json", ledger(root, sha))
    write(out / "evidence" / "prs" / "12.json", PR)
    for name, text in SPEC.items():
        write(out / "spec" / f"{name}.md", text)
    return out


def tmpdir():
    return tempfile.TemporaryDirectory()


class PrintingBrowser:
    small_slides = []

    def __init__(self, timeout):
        self.version = "FixtureChrome/1"

    def print_pdf(self, url):
        return b"%PDF-1.4\n%%EOF\n"

    def close(self):
        pass


def deliver(out):
    """Write a one-slide deck script and print both PDFs, as every finished restoration does."""
    import contextlib
    import io

    import ledger
    import pdf

    out = Path(out)
    claim = sorted(c["id"] for c in json.loads((out / "ledger.json").read_text(encoding="utf-8"))["claims"])[0]
    (out / ledger.DECK).write_text(f"# Summary\n\n## Summary\n\nWhat the change does. [{claim}]\n", encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        ledger.render(out)
        if ledger.check(out)[0]:
            return
        for target in ledger.PRINTED:
            pdf.make_pdf(out, browser=PrintingBrowser, target=target)


def with_more(data):
    """with_model plus a feature, a permission, a sequence, an endpoint, an event, a job and document control."""
    data = with_model(data)
    meta = data["meta"]
    meta["documents"] += ["features", "flows", "api", "events", "jobs"]
    for doc in ("features", "flows", "api", "events", "jobs"):
        del meta["not_applicable"][doc]
    for item in data["inventory"][3:5]:
        item["out_of_scope"] = None
    meta["document"] = {"version": "2.0", "classification": "Confidential",
                        "history": [{"version": "2.0", "date": "2026-12-01", "summary": "Second edition"}],
                        "approvals": [{"role": "Approver"}]}
    data["features"] = [{"id": "F-001", "name": "Place an order", "screens": ["V-001"], "endpoints": ["N-001"],
                         "crud": {"E-001": "CR"}, "tags": ["C-001"]}]
    data["permissions"] = [{"id": "P-001", "role": "A-001", "target": "F-001", "access": "allow", "tags": ["C-001"]}]
    data["sequences"] = [{"id": "Q-001", "name": "Ordering", "participants": ["Customer", "API"],
                          "steps": [{"from": "Customer", "to": "API", "message": "POST /orders", "tags": ["C-002"]},
                                    {"from": "API", "to": "Customer", "message": "422 over_limit", "kind": "return",
                                     "tags": ["C-002"]}]}]
    data["endpoints"] = [{"id": "N-001", "method": "POST", "path": "/orders", "summary": "Place an order",
                          "request": [{"name": "total", "in": "body", "type": "integer", "required": True}],
                          "responses": [{"status": "422", "meaning": "over_limit"}],
                          "ref": "src/app.js:4", "tags": ["C-002"], "covers": []}]
    data["events"] = [{"id": "B-001", "name": "order.placed", "direction": "publish", "channel": "order.placed",
                       "ref": "src/jobs.js:2", "tags": ["G-001"], "covers": ["I-005"]}]
    data["jobs"] = [{"id": "J-001", "name": "purgeOld", "schedule": "0 3 * * *", "purpose": "Purge old orders",
                     "ref": "src/jobs.js:1", "tags": ["G-001"], "covers": ["I-004"]}]
    return data


def with_many(data, out, n=36):
    """with_more plus n synthetic statements read only from the code, to see long lists page and fold.

    Synthetic test data: the statements are numbered placeholders, not a restoration of anything."""
    data = with_more(data)
    lines = []
    for i in range(1, n + 1):
        cid = f"C-{100 + i:03d}"
        data["claims"].append({"id": cid, "doc": "rules", "grade": "implemented", "sources": ["S-003"],
                               "statement": f"Synthetic statement {i} read only from the code (test data)."})
        lines.append(f"- Synthetic statement {i} read only from the code (test data) [{cid}?]")
    rules = out / "spec" / "rules.md"
    rules.write_text(rules.read_text(encoding="utf-8") + "\n## Synthetic statements\n\n" + "\n".join(lines) + "\n",
                     encoding="utf-8")
    return data
