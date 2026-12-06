#!/usr/bin/env python3
"""Read-only audit of reverse-document; all generated fixtures live beside this file."""
import argparse
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from unittest import mock

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
_bootstrap = argparse.ArgumentParser(add_help=False)
_bootstrap.add_argument("--repo", default=str(BASE.parent / "reverse-document"))
_input, _remaining = _bootstrap.parse_known_args()
REPO = Path(_input.repo).resolve()
SCRIPTS = REPO / "skills/reverse-document/scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(REPO / "tests"))
import evidence
import fixture
import inventory
import ledger
import pdf
import schema
from gitio import Repo

ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
       "TMPDIR": str(BASE.parent / "test-tmp"), **{k: v for k, v in fixture.GIT_ENV.items()
       if k.startswith("GIT_")}}
RUN = None
COMMANDS = []


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def command(args, cwd=None, label=None, timeout=60):
    result = subprocess.run([str(a) for a in args], cwd=cwd or RUN, env=ENV,
                            capture_output=True, text=True, timeout=timeout)
    record = {"label": label, "argv": [str(a) for a in args], "cwd": str(cwd or RUN),
              "environment": {k: ENV[k] for k in ("PYTHONDONTWRITEBYTECODE", "TMPDIR")},
              "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    COMMANDS.append(record)
    save(RUN / "commands.json", COMMANDS)
    return record


def git(root, *args):
    result = command(["git", "-C", root, *args], label="fixture git")
    if result["returncode"]:
        raise RuntimeError(result)
    return result["stdout"].strip()


def fixture_print(out, target, label):
    """Isolate the unrelated browser sandbox using the project's existing offline test double."""
    stdout, stderr = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            path, printed = pdf.make_pdf(out, browser=fixture.PrintingBrowser, target=target)
        result = {"returncode": 0, "path": str(path), "record": printed}
    except Exception as exc:
        result = {"returncode": 1, "error": f"{type(exc).__name__}: {exc}"}
    result.update(label=label, entrypoint="pdf.make_pdf", browser="tests.fixture.PrintingBrowser",
                  target=target, stdout=stdout.getvalue(), stderr=stderr.getvalue(),
                  limitation="Offline test double: PDF pagination/content not verified; real Chrome attempt recorded separately")
    COMMANDS.append(result)
    save(RUN / "commands.json", COMMANDS)
    return result


def source_tree(directory, files):
    root = directory / "source"
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    for name, text in files.items():
        save(root / name, text)
    git(root, "add", ".")
    git(root, "commit", "-qm", "Store customer and order information")
    return root, git(root, "rev-parse", "HEAD")


def schema_trial(name, ddl, print_pdfs=False):
    directory = RUN / name
    directory.mkdir()
    root, sha = source_tree(directory, {"db/schema.sql": ddl})
    out = directory / "out"
    out.mkdir()
    scan = command([sys.executable, SCRIPTS / "inventory.py", root, "--rev", sha,
                    "--out", directory / "inventory.json"], label=name + " inventory")
    extract = command([sys.executable, SCRIPTS / "schema.py", root, "--rev", sha,
                       "--out", directory / "schema.json"], label=name + " schema")
    mapped = json.loads((directory / "schema.json").read_text())
    surface = json.loads((directory / "inventory.json").read_text())
    # A normal RESTORE fragment adds descriptions and evidence to the extractor output.
    # It does not invent covers, remove inventory items or edit extracted relations.
    sources, claims = [], []
    for index, entity in enumerate(mapped["entities"], 1):
        sid, cid = f"S-{index:03d}", f"C-{index:03d}"
        line_number = int(entity["ref"].rsplit(":", 1)[1])
        quote = ddl.splitlines()[line_number - 1]
        sources.append({"id": sid, "kind": "migration", "ref": entity["ref"], "quote": quote})
        claims.append({"id": cid, "doc": "database", "statement": f"`{entity['name']}` の情報を保存する。",
                       "grade": "implemented", "sources": [sid]})
        entity.update(label=entity["name"], description="定義された列を持つデータ。", tags=[cid])
    initial = {"meta": {"repo": str(root), "revision": sha, "lang": "ja", "mode": "system",
                        "scope": "顧客と注文の保存仕様", "documents": ["database"],
                        "not_applicable": {d: "今回はデータベース設計のみ依頼されたため" for d in ledger.DOCS if d != "database"}},
               "sources": sources, "claims": claims, "gaps": [], "conflicts": []}
    save(directory / "scope-and-evidence.json", initial)
    save(directory / "reviewed-model.json", mapped)
    merged = command([sys.executable, SCRIPTS / "ledger.py", "merge", out / "ledger.json",
                      directory / "scope-and-evidence.json", directory / "inventory.json",
                      directory / "reviewed-model.json"], label=name + " merge")
    tags = " ".join(f"[{c['id']}?]" for c in claims)
    save(out / "deck.md", "# 保存仕様\n\n## 定義された情報を保存する\n\n定義された列を保存する。 " + tags + "\n")
    rendered = command([sys.executable, SCRIPTS / "ledger.py", "render", out], label=name + " render")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        semantic_problems, counts = ledger.check(out)
    printed = []
    if print_pdfs and not semantic_problems:
        for extra in ([], ["--slides"]):
            printed.append(command([sys.executable, SCRIPTS / "pdf.py", out, "--timeout", "15", *extra],
                                   label=name + " print " + " ".join(extra), timeout=60))
            if printed[-1]["returncode"]:
                target = "slides.pdf" if extra else "specification.pdf"
                printed.append(fixture_print(out, target, name + " isolate browser " + target))
    checked = command([sys.executable, SCRIPTS / "ledger.py", "check", out], label=name + " check")
    summary = {"case": name, "source_revision": sha, "ddl": ddl, "extracted_model": mapped,
               "inventory": surface, "extract_rc": extract["returncode"], "extract_stderr": extract["stderr"],
               "merge_rc": merged["returncode"], "render_rc": rendered["returncode"],
               "semantic_gate_problems": semantic_problems, "print": printed,
               "command_gate": checked, "out": str(out)}
    save(directory / "result.json", summary)
    return summary


def partial_reharvest():
    name = "partial-reharvest"
    directory = RUN / name
    directory.mkdir()
    root, sha = fixture.make_repo(directory)
    out = fixture.make_out(directory, root, sha)
    extra_quote = "The credit limit is evaluated before accepting payment."
    data = json.loads((out / "ledger.json").read_text())
    data["sources"].append({"id": "S-006", "kind": "pr", "ref": "#12", "quote": extra_quote})
    data["claims"].append({"id": "C-004", "doc": "rules", "statement": extra_quote,
                           "grade": "stated", "sources": ["S-006"]})
    save(directory / "claim-fragment.json", {"sources": [data["sources"][-1]], "claims": [data["claims"][-1]]})
    command([sys.executable, SCRIPTS / "ledger.py", "merge", out / "ledger.json",
             directory / "claim-fragment.json"], label=name + " add cited review")
    rules = out / "spec/rules.md"
    save(rules, rules.read_text() + "\n" + extra_quote + " [C-004]\n")
    calls = []
    phase = "complete"

    def github(args, cwd):
        calls.append({"phase": phase, "argv": args, "cwd": str(cwd)})
        if args == ["--version"]:
            return "gh version 2.0 (controlled offline fixture)", None
        if args[:2] == ["pr", "view"]:
            return json.dumps({**fixture.PR, "url": "https://example.invalid/shop/pull/12",
                               "comments": [], "reviews": [], "closingIssuesReferences": []}), None
        if args[:2] == ["pr", "diff"]:
            return "diff --git a/src/app.js b/src/app.js\n", None
        if args[:2] == ["api", "--paginate"]:
            if phase == "partial" and "/pulls/12/comments?" in args[-1]:
                return None, "HTTP 503 Service Unavailable (controlled offline fixture)"
            if "/pulls/12/comments?" in args[-1]:
                return json.dumps([{"id": 7001, "body": extra_quote}]), None
            return "[]", None
        raise AssertionError(args)

    harvest_args = ["harvest", str(out), "--repo", str(root), "--rev", sha, "--pr", "12"]
    harvest_results = []
    for label in ("complete", "partial"):
        phase = label
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(evidence, "gh", side_effect=github), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = evidence.main(harvest_args)
        harvest_results.append({"phase": phase, "entrypoint": "evidence.main", "argv": harvest_args,
                                "github_transport": "mocked only gh response; production harvest/fs/merge/render/check unchanged",
                                "returncode": code, "stdout": stdout.getvalue(), "stderr": stderr.getvalue()})
        shutil.copytree(out / "evidence", directory / (label + "-archive"))
        if label == "complete":
            save(out / "deck.md", "# Summary\n\n## Credit rules\n\nOrders above the credit limit are refused. [C-001]\n")
            command([sys.executable, SCRIPTS / "ledger.py", "render", out], label=name + " initial render")
            for extra in ([], ["--slides"]):
                printed = command([sys.executable, SCRIPTS / "pdf.py", out, "--timeout", "15", *extra],
                                  label=name + " initial print", timeout=60)
                if printed["returncode"]:
                    fixture_print(out, "slides.pdf" if extra else "specification.pdf", name + " isolate browser")
            before = command([sys.executable, SCRIPTS / "ledger.py", "check", out], label=name + " before")
        else:
            after = command([sys.executable, SCRIPTS / "ledger.py", "check", out], label=name + " after")
    before_json = json.loads((directory / "complete-archive/prs/12.json").read_text())
    after_json = json.loads((directory / "partial-archive/prs/12.json").read_text())
    result = {"case": name, "source_revision": sha, "harvests": harvest_results, "github_calls": calls,
              "cited_quote": extra_quote, "before_gate": before, "after_gate": after,
              "before_comment": before_json.get("reviewComments"), "after_comment": after_json.get("reviewComments"),
              "after_meta": json.loads((out / "evidence/meta.json").read_text()), "out": str(out)}
    save(directory / "result.json", result)
    return result


def snapshot(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file() and ".git" not in p.relative_to(root).parts}


def main():
    global RUN
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default=str(REPO), help="対象checkout（そのscriptsとtests/fixture.pyを使用する）")
    parser.add_argument("--run", default="trial-1")
    args = parser.parse_args()
    RUN = BASE / args.run
    RUN.mkdir()
    original = snapshot(REPO)
    save(RUN / "target-before.json", original)
    results = []
    # Namespace loss: both explicit qualification cases are controls, not asserted gate escapes.
    results.append(schema_trial("qualified-tables", "CREATE TABLE billing.accounts (id INTEGER PRIMARY KEY, balance INTEGER NOT NULL);\n"
                                "CREATE TABLE shipping.accounts (id INTEGER PRIMARY KEY, address TEXT NOT NULL);\n"))
    results.append(schema_trial("quoted-qualified-tables", 'CREATE TABLE "billing"."accounts" (id INTEGER PRIMARY KEY, balance INTEGER NOT NULL);\n'
                                'CREATE TABLE "shipping"."accounts" (id INTEGER PRIMARY KEY, address TEXT NOT NULL);\n'))
    results.append(schema_trial("qualified-foreign-key", "CREATE TABLE billing.accounts (id INTEGER PRIMARY KEY, balance INTEGER NOT NULL);\n"
                                "CREATE TABLE shipping.accounts (id INTEGER PRIMARY KEY, address TEXT NOT NULL);\n"
                                "CREATE TABLE billing.invoices (id INTEGER PRIMARY KEY, account_id INTEGER REFERENCES billing.accounts(id));\n"))
    # Supported CREATE and DROP COLUMN DDL: removing a referenced column must remove its FK.
    results.append(schema_trial("drop-referenced-column", "CREATE TABLE customers (id INTEGER PRIMARY KEY, email TEXT NOT NULL);\n"
                                "CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id));\n"
                                "ALTER TABLE customers DROP COLUMN id CASCADE;\n", print_pdfs=True))
    results.append(partial_reharvest())
    final = snapshot(REPO)
    save(RUN / "target-after.json", final)
    save(RUN / "results.json", {"target_tree_unchanged": original == final, "results": results})
    print(json.dumps({"run": str(RUN), "target_tree_unchanged": original == final,
                      "results": [{"case": r["case"], "gate": r.get("command_gate", r.get("after_gate"))["returncode"]}
                                  for r in results]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
