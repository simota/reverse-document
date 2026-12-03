"""Verify before/after evidence against real Git objects through the public CLI."""
import copy
import json
import subprocess
import sys
import unittest

import fixture


class ChangeRevisions(unittest.TestCase):
    def setUp(self):
        tmp = fixture.tmpdir()
        self.addCleanup(tmp.cleanup)
        self.root, original = fixture.make_repo(tmp.name)
        self.out = fixture.make_out(tmp.name, self.root, original)
        fixture.write(self.root / "limits.cfg", "other=200\nlimit=100\n")
        fixture.write(self.root / "old-name.cfg", "group=orders\n")
        fixture.write(self.root / "retired.cfg", "override=enabled\n")
        fixture.git(self.root, "add", ".")
        fixture.git(self.root, "commit", "-qm", "Introduce order settings")
        self.base = fixture.git(self.root, "rev-parse", "HEAD")
        fixture.git(self.root, "mv", "old-name.cfg", "new-name.cfg")
        fixture.git(self.root, "rm", "retired.cfg")
        fixture.write(self.root / "limits.cfg", "other=100\nlimit=200\n")
        fixture.write(self.root / "receipts.cfg", "receipts=email\n")
        fixture.git(self.root, "add", ".")
        fixture.git(self.root, "commit", "-qm", "Change order settings")
        self.target = fixture.git(self.root, "rev-parse", "HEAD")

        self.data = json.loads((self.out / "ledger.json").read_text())
        self.data["meta"].update(mode="change", revision=self.target, base_revision=self.base)
        for sid, ref, quote, side in (
            ("S-006", "limits.cfg:2", "limit=100", "base"),
            ("S-007", "limits.cfg:2", "limit=200", "target"),
            ("S-008", "old-name.cfg:1", "group=orders", "base"),
            ("S-009", "new-name.cfg:1", "group=orders", "target"),
            ("S-010", "retired.cfg:1", "override=enabled", "base"),
        ):
            self.data["sources"].append(dict(id=sid, kind="config", ref=ref, quote=quote, side=side))
        self.data["sources"].append(dict(id="S-011", kind="config", ref="receipts.cfg:1", quote="receipts=email"))
        self.data["claims"].extend([
            dict(id="C-004", doc="rules", change="changed", grade="implemented", sources=["S-006", "S-007"],
                 before="The configured limit was 100.", statement="The configured limit is 200."),
            dict(id="C-005", doc="rules", change="changed", grade="implemented", sources=["S-008", "S-009"],
                 before="Order settings were in old-name.cfg.", statement="Order settings are in new-name.cfg."),
            dict(id="C-006", doc="rules", change="removed", grade="implemented", sources=["S-010"],
                 before="The override was enabled.", statement="The override setting was removed."),
            dict(id="C-007", doc="rules", change="added", grade="implemented", sources=["S-011"],
                 statement="The receipt channel is email."),
        ])
        with (self.out / "spec" / "rules.md").open("a", encoding="utf-8") as rules:
            for claim in self.data["claims"][-4:]:
                rules.write(f"\n{claim['statement']} [{claim['id']}?]\n")

    def cli(self, command):
        return subprocess.run([sys.executable, str(fixture.SCRIPTS / "ledger.py"), command, str(self.out)],
                              capture_output=True, text=True, env=fixture.GIT_ENV)

    def render_and_check(self, data):
        fixture.write(self.out / "ledger.json", data)
        rendered = self.cli("render")
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        fixture.deliver(self.out)
        return self.cli("check")

    def test_deleted_renamed_and_changed_lines_resolve_at_the_declared_commits(self):
        fixture.write(self.root / "limits.cfg", "dirty=1\nlimit=900\n")
        fixture.write(self.root / "retired.cfg", "dirty=1\n")
        (self.root / "new-name.cfg").unlink()
        before_status = fixture.git(self.root, "status", "--porcelain")
        result = self.render_and_check(self.data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("check ok", result.stdout)
        self.assertEqual(fixture.git(self.root, "status", "--porcelain"), before_status)

    def test_a_quote_in_the_other_commit_or_on_another_line_does_not_verify(self):
        for sid, quote, ref in (
            ("S-006", "limit=200", "limits.cfg:2"),
            ("S-007", "limit=100", "limits.cfg:2"),
            ("S-006", "other=200", "limits.cfg:2"),
            ("S-011", "receipts=post", "receipts.cfg:1"),
        ):
            with self.subTest(source=sid, quote=quote):
                data = copy.deepcopy(self.data)
                next(s for s in data["sources"] if s["id"] == sid).update(quote=quote, ref=ref)
                result = self.render_and_check(data)
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stderr, rf"{sid}[^\n]*quote")

    def test_each_change_claim_needs_located_sources_on_its_required_sides(self):
        for cid, sources, side in (
            ("C-004", ["S-007"], "base"), ("C-004", ["S-006", "S-005"], "target"),
            ("C-006", ["S-007"], "base"), ("C-007", ["S-006"], "target"),
        ):
            with self.subTest(claim=cid, missing=side):
                data = copy.deepcopy(self.data)
                next(c for c in data["claims"] if c["id"] == cid)["sources"] = sources
                result = self.render_and_check(data)
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stderr, rf"{cid}[^\n]*{side}")

    def test_base_is_a_full_commit_strictly_before_the_target(self):
        fixture.git(self.root, "checkout", "-qb", "sibling", self.base)
        fixture.git(self.root, "commit", "--allow-empty", "-qm", "Different change")
        sibling = fixture.git(self.root, "rev-parse", "HEAD")
        for base in (self.base[:12], self.target, sibling):
            with self.subTest(base=base):
                data = copy.deepcopy(self.data)
                data["meta"]["base_revision"] = base
                result = self.render_and_check(data)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("base_revision", result.stderr)

    def test_historical_sources_do_not_establish_the_grade_of_current_behavior(self):
        data = copy.deepcopy(self.data)
        data["sources"].append(dict(id="S-012", kind="test", side="base", ref="tests/app.test.js:1",
                                    quote="rejects orders over the credit limit"))
        change = next(c for c in data["claims"] if c["id"] == "C-004")
        change.update(grade="pinned", sources=["S-012", "S-007"])
        path = self.out / "spec/rules.md"
        fixture.write(path, path.read_text().replace("[C-004?]", "[C-004]"))
        result = self.render_and_check(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, r"C-004[^\n]*pinned")

    def test_base_sources_need_a_base_revision_and_nonlocated_sources_have_no_side(self):
        data = copy.deepcopy(self.data)
        del data["meta"]["base_revision"]
        result = self.render_and_check(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, r"S-006[^\n]*base_revision")
        next(s for s in self.data["sources"] if s["kind"] == "pr")["side"] = "target"
        result = self.render_and_check(self.data)
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, r"S-001[^\n]*side")

    def test_an_existing_change_ledger_with_no_base_keeps_its_single_revision_behavior(self):
        data = fixture.ledger(self.root, self.target)
        data["sources"][4] = self.data["sources"][4]
        data["meta"]["mode"] = "change"
        data["claims"][1].update(change="changed", before="Orders previously returned a different code.")
        fixture.write(self.out / "spec" / "rules.md", fixture.SPEC["rules"])
        result = self.render_and_check(data)
        self.assertEqual(result.returncode, 0, result.stderr)
