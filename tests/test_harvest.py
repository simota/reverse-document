import contextlib
import io
import json
import os
import stat
import unittest
from pathlib import Path
from unittest import mock

import fixture  # Adds the scripts directory even when this module runs alone.
import evidence
import inventory
from gitio import Repo

FAKE_GH = """#!/bin/sh
case "$1 $2" in
  "--version "*) echo "gh fake" ;;
  "pr view") [ "$3" = 12 ] && echo '{"number":12,"title":"Add order intake","body":"b","closingIssuesReferences":[{"number":7}]}' || exit 1 ;;
  "pr diff") echo "diff --git a b" ;;
  "issue view") [ "$3" = 7 ] && echo '{"number":7,"title":"Credit limit","body":"limit"}' || exit 1 ;;
  *) exit 1 ;;
esac
"""


def run(fn, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(argv)
    return code, out.getvalue(), err.getvalue()


class Harvest(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.root, self.sha = fixture.make_repo(self.tmp.name)
        self.out = Path(self.tmp.name) / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def test_commits_and_refs(self):
        with mock.patch.dict(os.environ, {"REVERSE_DOCUMENT_GH": "/nonexistent/gh"}):
            code, _, err = run(evidence.main, ["harvest", str(self.out), "--repo", str(self.root), "--prs"])
        self.assertEqual(code, 0)
        commits = [json.loads(l) for l in (self.out / "evidence" / "commits.jsonl").read_text().splitlines()]
        self.assertEqual(commits[0]["sha"], self.sha)
        self.assertEqual(commits[0]["refs"], [12])
        self.assertEqual(commits[0]["pr"], 12)
        self.assertIn("src/app.js", commits[0]["files"])
        meta = json.loads((self.out / "evidence" / "meta.json").read_text())
        self.assertTrue(meta["gh"].startswith("unavailable"))
        self.assertIn("wrote commits only", err)

    def test_fetches_prs_and_linked_issues(self):
        gh = Path(self.tmp.name) / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        with mock.patch.dict(os.environ, {"REVERSE_DOCUMENT_GH": str(gh)}):
            code, _, _ = run(evidence.main, ["harvest", str(self.out), "--repo", str(self.root), "--pr", "12"])
        self.assertEqual(code, 0)
        ev = self.out / "evidence"
        self.assertEqual(json.loads((ev / "prs" / "12.json").read_text())["title"], "Add order intake")
        self.assertTrue((ev / "prs" / "12.diff").exists())
        self.assertEqual(json.loads((ev / "issues" / "7.json").read_text())["number"], 7)
        meta = json.loads((ev / "meta.json").read_text())
        self.assertEqual(meta["fetched"], {"prs": [12], "issues": [7]})

    def test_reports_what_could_not_be_fetched(self):
        gh = Path(self.tmp.name) / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        with mock.patch.dict(os.environ, {"REVERSE_DOCUMENT_GH": str(gh)}):
            code, _, err = run(evidence.main, ["harvest", str(self.out), "--repo", str(self.root), "--pr", "99"])
        self.assertEqual(code, 0)
        self.assertIn("warning: #99 not fetched", err)
        meta = json.loads((self.out / "evidence" / "meta.json").read_text())
        self.assertEqual(meta["not_found"][0]["number"], 99)

    def harvest(self, *args):
        with mock.patch.dict(os.environ, {"REVERSE_DOCUMENT_GH": "/nonexistent/gh"}):
            code, out, err = run(evidence.main, ["harvest", str(self.out), "--repo", str(self.root), *args])
        self.assertEqual(code, 0)
        ev = self.out / "evidence"
        commits = [json.loads(line) for line in (ev / "commits.jsonl").read_text().splitlines()]
        return commits, json.loads((ev / "meta.json").read_text()), err

    def test_a_history_cut_at_max_is_reported(self):
        for n in (1, 2):
            fixture.git(self.root, "commit", "-q", "--allow-empty", "-m", f"Later change {n}")
        commits, meta, err = self.harvest("--max", "2")
        self.assertEqual([c["subject"] for c in commits], ["Later change 2", "Later change 1"])
        self.assertEqual(meta["commits"], 2)
        why = "stopped at --max 2; older commits were not read"
        self.assertEqual(meta["incomplete"], [{"part": "commits", "error": why}])
        self.assertIn(f"warning: commits incomplete: {why}", err)

    def test_a_history_of_exactly_max_commits_is_complete(self):
        fixture.git(self.root, "commit", "-q", "--allow-empty", "-m", "Later change")
        for args, count in ((("--max", "2"), 2), (("--max", "1", "--range", "HEAD~1..HEAD"), 1),
                            (("--max", "1", "--path", "src/"), 1),
                            (("--max", str(2**31 - 1)), 2), ((), 2)):
            with self.subTest(args=args):
                commits, meta, err = self.harvest(*args)
                self.assertEqual((len(commits), meta["incomplete"], err), (count, [], ""))

    def test_prs_without_a_reference_is_not_recorded_as_not_requested(self):
        fixture.git(self.root, "commit", "-q", "--allow-empty", "-m", "Later change")
        _, meta, err = self.harvest("--prs", "--range", "HEAD~1..HEAD")
        self.assertEqual(meta["gh"], "not used; the commits read mention no #N")
        self.assertEqual(err, "")
        _, meta, _ = self.harvest()
        self.assertEqual(meta["gh"], "not requested")

    def test_refuses_output_inside_checkout(self):
        code, _, err = run(evidence.main, ["harvest", str(self.root / "out"), "--repo", str(self.root)])
        self.assertEqual(code, 2)
        self.assertIn("inside the checkout", err)


class Inventory(unittest.TestCase):
    def test_surface_from_the_revision(self):
        with fixture.tmpdir() as tmp:
            root, sha = fixture.make_repo(tmp)
            (root / "src" / "app.js").write_text("// changed after commit\n")
            items, docs, tests = inventory.scan(Repo(root, sha))
        names = {(i["kind"], i["name"]) for i in items}
        self.assertIn(("route", "POST /orders"), names)
        self.assertIn(("config", "CREDIT_LIMIT"), names)
        self.assertIn(("entity", "table orders"), names)
        self.assertNotIn(("route", "GET /debug"), names)  # test files are not surface
        self.assertEqual(docs, ["README.md"])
        self.assertEqual(tests, 1)
        self.assertEqual([i["id"] for i in items], [f"I-{n:03d}" for n in range(1, len(items) + 1)])

    def test_code_named_like_a_document_is_inventoried_as_code(self):
        code = {"src/special_offers.py": "SPECIAL_KEY", "src/specs_api.py": "SPECS_KEY", "designs.py": "DESIGNS_KEY",
                "src/SPEC.py": "SPEC_KEY", "docs/readme_server.py": "README_KEY"}
        pages = ["ARCHITECTURE", "CHANGELOG-2025.md", "DESIGN.txt", "README", "README.ja.md", "SPEC.rst",
                 "design-notes.md", "docs/guide.md", "docs/special_offers.md", "specification.md"]
        with fixture.tmpdir() as tmp:
            root = Path(tmp) / "r"
            root.mkdir()
            fixture.git(root, "init", "-q")
            for rel, key in code.items():
                fixture.write(root / rel, f"@app.route('/{key}')\ndef view():\n    return os.getenv('{key}')\n")
            fixture.write(root / "app/views/offers/special.html.erb", "<h1>Offers</h1>\n")
            fixture.write(root / "src/spec_helper.test.js", "app.get('/debug', f)\n")
            for rel in pages:
                fixture.write(root / rel, "Text\n")
            fixture.git(root, "add", ".")
            fixture.git(root, "commit", "-q", "-m", "x")
            items, docs, tests = inventory.scan(Repo(root))
        self.assertEqual({(i["kind"], i["name"]) for i in items},
                         {("route", f"ANY /{key}") for key in code.values()}
                         | {("config", key) for key in code.values()} | {("screen", "offers#special")})
        self.assertEqual(docs, sorted(pages))
        self.assertEqual(tests, 1)

    def test_patterns(self):
        cases = {
            "a.py": ("@app.route('/health')\nos.getenv('DB_URL')\np.add_parser('sync')\n"
                     "class Invoice(models.Model):\n    pass\n__tablename__ = 'lines'\n"),
            "b.go": 'mux.HandleFunc("GET /items", h)\nos.Getenv("PORT")\n',
            "c.rb": "resources :users\npost '/login'\ncreate_table :accounts\n",
            "d.java": '@GetMapping("/api/x")\nSystem.getenv("TOKEN")\n',
            "schema.prisma": "model Order {\n}\n",
            "app/api/users/route.ts": "export const GET = () => 1\n",
            "app/orders/[id]/page.tsx": "export default function Page() {}\n",
            "app/(shop)/cart/page.tsx": "export default function Page() {}\n",
            "src/router.js": "export default [{ path: '/settings', component: S }]\n",
            "src/App.jsx": '<Route path="/login" element={<Login />} />\n',
            "app/views/invoices/index.html.erb": "<h1>Invoices</h1>\n",
            "src/Report.java": '@Scheduled(cron = "0 0 1 * * *")\npublic void nightly() {}\n'
                               '@KafkaListener(topics = "orders.created")\npublic void on(String m) {}\n',
            "app/jobs/purge_job.rb": "class PurgeJob < ApplicationJob\nend\n",
            "app/workers/mail_worker.rb": "class MailWorker\n  include Sidekiq::Job\nend\n",
            "tasks.py": "@shared_task\ndef rebuild_index():\n    pass\n",
            "src/bus.js": "channel.consume('payments', handle)\nbus.subscribe('order.paid', h)\n",
        }
        with fixture.tmpdir() as tmp:
            root = Path(tmp) / "r"
            root.mkdir()
            fixture.git(root, "init", "-q")
            for rel, text in cases.items():
                fixture.write(root / rel, text)
            fixture.git(root, "add", ".")
            fixture.git(root, "commit", "-q", "-m", "x")
            names = {(i["kind"], i["name"]) for i in inventory.scan(Repo(root))[0]}
        for want in [("route", "ANY /health"), ("config", "DB_URL"), ("command", "subcommand sync"),
                     ("entity", "model Invoice"), ("entity", "table lines"), ("route", "GET /items"),
                     ("config", "PORT"), ("route", "resources users"), ("route", "POST /login"),
                     ("entity", "table accounts"), ("route", "GET /api/x"), ("config", "TOKEN"),
                     ("entity", "model Order"), ("route", "ANY /api/users"), ("screen", "/orders/[id]"),
                     ("screen", "/cart"), ("screen", "/settings"), ("screen", "/login"), ("screen", "invoices#index"),
                     ("job", "scheduled 0 0 1 * * *"), ("event", "consume orders.created"), ("job", "job PurgeJob"),
                     ("job", "sidekiq job"), ("job", "task rebuild_index"), ("event", "consume payments"),
                     ("event", "consume order.paid")]:
            self.assertIn(want, names)

    def test_fragment_merges_into_a_ledger(self):
        with fixture.tmpdir() as tmp:
            root, _ = fixture.make_repo(tmp)
            frag = Path(tmp) / "inv.json"
            code, _, err = run(inventory.main, [str(root), "--out", str(frag)])
            self.assertEqual(code, 0)
            self.assertIn("1 route", err)
            data = json.loads(frag.read_text())
            self.assertEqual(data["meta"]["test_files"], 1)
            self.assertEqual(data["meta"]["inventory_paths"], [])
            run(inventory.main, [str(root), "--path", "src/", "--path", "db/", "--out", str(frag)])
            self.assertEqual(json.loads(frag.read_text())["meta"]["inventory_paths"], ["src/", "db/"])
            self.assertTrue(all(i["out_of_scope"] is None for i in data["inventory"]))


if __name__ == "__main__":
    unittest.main()
