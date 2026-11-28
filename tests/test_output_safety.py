"""Output paths must never turn a read-only restoration into a checkout edit."""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest import mock

import fixture
import apispec
import brand
import compare
import evidence
import inventory
import ledger
import output
import pdf
import schema
from gitio import Repo


def quiet(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return function(*args, **kwargs)


def snapshot(root):
    result = {}
    for path in Path(root).rglob("*"):
        relative = path.relative_to(root)
        if ".git" in relative.parts:
            continue
        if path.is_symlink():
            result[str(relative)] = ("link", os.readlink(path))
        elif path.is_file():
            result[str(relative)] = ("file", path.read_bytes())
        elif path.is_dir():
            result[str(relative)] = ("directory",)
    return result


class OutputSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root, self.sha = fixture.make_repo(self.base)
        fixture.write(self.root / "public/logo.svg", '<svg xmlns="http://www.w3.org/2000/svg"/>\n')
        fixture.git(self.root, "add", ".")
        fixture.git(self.root, "commit", "--amend", "--no-edit", "-q")
        self.sha = fixture.git(self.root, "rev-parse", "HEAD")
        self.out = fixture.make_out(self.base, self.root, self.sha)
        self.data = fixture.with_more(fixture.ledger(self.root, self.sha))
        fixture.write(self.out / "ledger.json", self.data)
        quiet(ledger.render, self.out)

    def rejected_without_changes(self, function, *args, **kwargs):
        before = snapshot(self.base)
        with self.assertRaises(ValueError):
            quiet(function, *args, **kwargs)
        self.assertEqual(snapshot(self.base), before)

    def test_render_refuses_a_root_inside_the_documented_checkout(self):
        target = self.root / "restored"
        shutil.copytree(self.out, target)
        self.rejected_without_changes(ledger.render, target)

    def test_render_refuses_a_linked_output_root(self):
        target = self.base / "output-link"
        target.symlink_to(self.out, target_is_directory=True)
        self.rejected_without_changes(ledger.render, target)

    def test_ancestor_aliases_like_macos_tmp_remain_usable(self):
        alias = self.base / "ancestor-alias"
        alias.symlink_to(self.base, target_is_directory=True)
        source_before = snapshot(self.root)
        quiet(ledger.render, alias / self.out.name)
        self.assertEqual(ledger.check(alias / self.out.name)[0], [])
        target = alias / "inventory.json"
        self.assertEqual(quiet(inventory.main, [str(self.root), "--out", str(target)]), 0)
        self.assertIn("inventory", json.loads(target.read_text()))
        self.assertEqual(snapshot(self.root), source_before)

    def test_checkout_subdirectory_does_not_shrink_the_read_only_boundary(self):
        before = snapshot(self.base)
        code = quiet(inventory.main, [str(self.root / "src"), "--out", str(self.root / "README.md")])
        self.assertEqual(code, 2)
        self.assertEqual(snapshot(self.base), before)

    def test_directory_in_place_of_a_generated_file_is_rejected_before_writes(self):
        target = self.out / "print.html"
        target.unlink()
        target.mkdir()
        self.data["meta"]["scope"] = "changed title"
        fixture.write(self.out / "ledger.json", self.data)
        self.rejected_without_changes(ledger.render, self.out)

    def test_render_checks_every_destination_before_writing_any_file(self):
        victim = self.root / "README.md"
        original_victim = victim.read_bytes()
        for relative in ("index.md", "spec/screens.md", "diagrams/er.svg",
                         "print.html", ledger.MANIFEST):
            with self.subTest(relative=relative):
                target = self.out / relative
                original = target.read_bytes()
                target.unlink()
                target.symlink_to(victim)
                try:
                    self.rejected_without_changes(ledger.render, self.out)
                    self.assertTrue(ledger.check(self.out)[0])
                finally:
                    target.unlink(missing_ok=True)
                    target.write_bytes(original)
                    victim.write_bytes(original_victim)

    def test_diagram_directory_links_cannot_overwrite_or_delete_source_files(self):
        source = self.root / "diagrams"
        fixture.write(source / "state-M-001.svg", "original state diagram")
        fixture.write(source / "user-design.svg", "keep this design")
        shutil.rmtree(self.out / "diagrams")
        (self.out / "diagrams").symlink_to(source, target_is_directory=True)
        self.rejected_without_changes(ledger.render, self.out)

    def test_hardlinked_outputs_do_not_mutate_the_source_inode(self):
        target = self.out / "index.md"
        target.unlink()
        os.link(self.root / "README.md", target)
        self.rejected_without_changes(ledger.render, self.out)

    def test_unsafe_diagram_ids_fail_before_any_output_is_created(self):
        for array, identifier, prefix in (("machines", "M-001/../../../escaped", "state-M-001"),
                                          ("sequences", "Q-001/../../../escaped", "sequence-Q-001")):
            with self.subTest(array=array):
                data = copy.deepcopy(self.data)
                data[array][0]["id"] = identifier
                fixture.write(self.out / "ledger.json", data)
                (self.out / "diagrams" / prefix).mkdir(exist_ok=True)
                fixture.write(self.base / "escaped.svg", "keep this file")
                self.rejected_without_changes(ledger.render, self.out)

    def test_brand_copy_refuses_linked_directories_and_files(self):
        source = self.root / "public/logo.svg"
        source.write_text("uncommitted local logo edits", encoding="utf-8")
        selected = {"logo": {"ref": "public/logo.svg"}}
        target = self.out / "brand"
        target.symlink_to(source.parent, target_is_directory=True)
        self.rejected_without_changes(brand.copy_logo, Repo(self.root), copy.deepcopy(selected), self.out)
        target.unlink()
        target.mkdir()
        (target / source.name).symlink_to(source)
        self.rejected_without_changes(brand.copy_logo, Repo(self.root), copy.deepcopy(selected), self.out)

    def test_brand_validates_its_fragment_before_copying_a_logo(self):
        before = snapshot(self.base)
        code = quiet(brand.main, [str(self.root), "--out", str(self.out),
                                  "--fragment", str(self.root / "README.md")])
        self.assertEqual(code, 2)
        self.assertEqual(snapshot(self.base), before)

    def test_brand_cli_reports_an_unsafe_logo_leaf_without_a_traceback(self):
        (self.out / "brand/logo.svg").mkdir(parents=True)
        before = snapshot(self.base)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as error:
            code = brand.main([str(self.root), "--out", str(self.out)])
        self.assertEqual(code, 2)
        self.assertTrue(error.getvalue().startswith("error: "))
        self.assertNotIn("Traceback", error.getvalue())
        self.assertEqual(snapshot(self.base), before)

    def test_extractors_refuse_direct_linked_and_hardlinked_checkout_destinations(self):
        for module in (inventory, schema, apispec):
            for kind in ("direct", "directory", "symlink", "hardlink"):
                with self.subTest(module=module.__name__, kind=kind):
                    victim = self.root / "README.md"
                    original = victim.read_bytes()
                    target = self.base / "fragment.json"
                    directory = self.base / "fragment-dir"
                    if kind == "direct":
                        target = victim
                    elif kind == "directory":
                        directory.symlink_to(self.root, target_is_directory=True)
                        target = directory / victim.name
                    elif kind == "symlink":
                        target.symlink_to(victim)
                    else:
                        os.link(victim, target)
                    try:
                        before = snapshot(self.base)
                        code = quiet(module.main, [str(self.root), "--out", str(target)])
                        self.assertEqual(code, 2)
                        self.assertEqual(snapshot(self.base), before)
                    finally:
                        if target != victim and kind != "directory":
                            target.unlink(missing_ok=True)
                        directory.unlink(missing_ok=True)
                        victim.write_bytes(original)

    def test_merge_refuses_checkout_and_linked_ledger_destinations(self):
        source = self.root / "restoration.json"
        fixture.write(source, self.data)
        fragment = self.base / "change.json"
        fixture.write(fragment, {"meta": {"scope": "changed"}})
        self.rejected_without_changes(ledger.merge, source, [fragment])
        target = self.out / "ledger.json"
        target.unlink()
        target.symlink_to(source)
        self.rejected_without_changes(ledger.merge, target, [fragment])

    def test_harvest_checks_nested_paths_before_replacing_existing_history(self):
        fixture.write(self.out / "evidence/commits.jsonl", "previous history\n")
        target = self.out / "evidence/prs"
        shutil.rmtree(target)
        target.symlink_to(self.root, target_is_directory=True)
        before = snapshot(self.base)
        with mock.patch.object(evidence, "gh", return_value=(None, "not available")) as gh:
            code = quiet(evidence.main, ["harvest", str(self.out), "--repo", str(self.root), "--pr", "12"])
        self.assertEqual(code, 2)
        self.assertEqual(snapshot(self.base), before)
        gh.assert_not_called()

    def test_harvest_checks_destination_types_before_replacing_history(self):
        cases = (("meta.json", "directory", []),
                 ("commits.jsonl", "directory", []),
                 ("prs", "file", ["--pr", "12"]),
                 ("issues", "file", ["--issue", "34"]),
                 ("prs/12.json", "directory", ["--pr", "12"]),
                 ("prs/12.diff", "directory", ["--pr", "12"]),
                 ("issues/34.json", "directory", ["--issue", "34"]),
                 ("issues/35.json", "directory", ["--pr", "12"]))
        for relative, kind, options in cases:
            with self.subTest(relative=relative):
                destination = self.base / "harvest-test"
                archive = destination / "evidence"
                fixture.write(archive / "commits.jsonl", "previous history\n")
                fixture.write(archive / "meta.json", {"previous": "metadata"})
                target = archive / relative
                if target.exists():
                    target.unlink()
                target.parent.mkdir(parents=True, exist_ok=True)
                if kind == "directory":
                    target.mkdir()
                else:
                    target.write_text("not a directory", encoding="utf-8")
                try:
                    before = snapshot(self.base)
                    with mock.patch.object(evidence, "gh", return_value=(None, "not available")) as gh:
                        code = quiet(evidence.main, ["harvest", str(destination), "--repo", str(self.root), *options])
                    self.assertEqual(code, 2)
                    self.assertEqual(snapshot(self.base), before)
                    gh.assert_not_called()
                finally:
                    shutil.rmtree(destination)

    def test_fetch_refuses_unsafe_paths_before_contacting_github(self):
        target = self.out / "evidence/prs"
        shutil.rmtree(target)
        target.symlink_to(self.root, target_is_directory=True)
        with mock.patch.object(evidence, "gh", return_value=(None, "not available")) as gh:
            self.rejected_without_changes(evidence.fetch, 12, self.root, self.out / "evidence", kind="pr")
        gh.assert_not_called()

    def test_direct_fetch_discovers_the_checkout_from_its_working_directory(self):
        archive = self.root / "evidence"
        source = archive / "prs/12.json"
        fixture.write(source, {"old": "source content"})
        fixture.git(self.root, "add", ".")
        fixture.git(self.root, "commit", "-qm", "Keep source evidence")
        for cwd in (self.root, self.root / "src"):
            with self.subTest(cwd=cwd):
                with mock.patch.object(evidence, "gh", return_value=(json.dumps({"number": 12}), None)) as gh:
                    self.rejected_without_changes(evidence.fetch, 12, cwd, archive, kind="pr")
                gh.assert_not_called()

    def test_harvest_does_not_rescan_the_archive_for_every_pull_request(self):
        def gh(args, cwd):
            if args == ["--version"]:
                return "gh test", None
            if args[:2] == ["pr", "view"]:
                return json.dumps({"number": int(args[2])}), None
            if args[:2] == ["pr", "diff"]:
                return "diff", None
            return "[]", None

        walks = []
        for count in (1, 6):
            destination = self.base / f"harvest-{count}"
            fixture.write(destination / "evidence/prs/cached.json", {"cached": True})
            options = [value for number in range(1, count + 1) for value in ("--pr", str(number))]
            with mock.patch.object(evidence, "gh", side_effect=gh), \
                    mock.patch.object(output.os, "walk", wraps=os.walk) as walk:
                self.assertEqual(quiet(evidence.main, ["harvest", str(destination), "--repo", str(self.root), *options]), 0)
                walks.append(walk.call_count)
        self.assertEqual(walks[0], walks[1], "archive scans must not grow with the number of fetched pull requests")

    def test_compare_cannot_write_into_either_documented_checkout(self):
        newer = self.base / "new"
        newer.mkdir()
        fixture.write(newer / "ledger.json", self.data)
        before = snapshot(self.base)
        code = quiet(compare.main, [str(self.out), str(newer), "--out", str(self.root / "README.md")])
        self.assertEqual(code, 2)
        self.assertEqual(snapshot(self.base), before)

    def test_pdf_rejects_linked_destination_before_starting_the_browser(self):
        (self.out / "specification.pdf").symlink_to(self.root / "README.md")
        before = snapshot(self.base)
        browser = mock.Mock()
        browser.return_value.print_pdf.return_value = b"%PDF-1.7\n%%EOF\n"
        browser.return_value.version = "FakeChrome/1"
        with self.assertRaises(pdf.PrintError):
            pdf.make_pdf(self.out, browser=browser)
        browser.assert_not_called()
        self.assertEqual(snapshot(self.base), before)

    def test_pdf_checks_the_sidecar_before_creating_a_pdf_or_starting_a_browser(self):
        for name in ("specification.pdf", "slides.pdf"):
            with self.subTest(name=name):
                sidecar = self.out / f"{name}.json"
                sidecar.mkdir()
                browser = mock.Mock()
                browser.return_value.print_pdf.return_value = b"%PDF-1.7\n%%EOF\n"
                browser.return_value.version = "FakeChrome/1"
                try:
                    before = snapshot(self.base)
                    with self.assertRaises(pdf.PrintError):
                        pdf.make_pdf(self.out, browser=browser, target=name)
                    browser.assert_not_called()
                    self.assertEqual(snapshot(self.base), before)
                finally:
                    (self.out / name).unlink(missing_ok=True)
                    sidecar.rmdir()

    def test_pdf_preserves_the_supplied_root_for_safety_checks(self):
        alias = self.base / "pdf-output-link"
        alias.symlink_to(self.out, target_is_directory=True)
        browser = mock.Mock()
        browser.return_value.print_pdf.return_value = b"%PDF-1.7\n%%EOF\n"
        browser.return_value.version = "FakeChrome/1"
        before = snapshot(self.base)
        with self.assertRaises(pdf.PrintError):
            pdf.make_pdf(alias, browser=browser)
        browser.assert_not_called()
        self.assertEqual(snapshot(self.base), before)

    def test_read_only_check_accepts_a_checkout_copy_but_pdf_cannot_write_there(self):
        target = self.root / "restored"
        shutil.copytree(self.out, target)
        before = snapshot(self.base)
        self.assertEqual(ledger.check(target)[0], [])
        browser = mock.Mock()
        with self.assertRaises(pdf.PrintError):
            pdf.make_pdf(target, browser=browser)
        browser.assert_not_called()
        self.assertEqual(snapshot(self.base), before)


if __name__ == "__main__":
    unittest.main()
