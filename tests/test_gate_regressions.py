"""The gate must reject corrupt outputs and malformed evidence without reading outside them."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest import mock

import fixture
import inventory
import ledger
import model
from gitio import GitError, Repo


class GateRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.addCleanup(self.tmp.cleanup)
        self.root, self.sha = fixture.make_repo(self.tmp.name)
        self.out = fixture.make_out(self.tmp.name, self.root, self.sha)
        self.data = fixture.with_model(json.loads((self.out / "ledger.json").read_text()))
        self.save()
        self.render()

    def save(self):
        fixture.write(self.out / "ledger.json", self.data)

    def render(self):
        with contextlib.redirect_stdout(io.StringIO()):
            ledger.render(self.out)

    def gate(self):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = ledger.main(["check", str(self.out)])
        return code, err.getvalue()

    def test_the_command_gate_requires_the_deck_script_and_both_pdfs(self):
        self.assertEqual(ledger.check(self.out)[0], [])
        code, err = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("MISS deck.md is missing", err)
        self.assertIn("MISS specification.pdf is missing; run pdf.py", err)
        self.assertIn("MISS slides.pdf is missing; run pdf.py --slides", err)

        fixture.deliver(self.out)
        self.assertEqual(self.gate(), (0, ""))

        for name in ("deck.md", "slides.pdf", "specification.pdf"):
            with self.subTest(removed=name):
                path = self.out / name
                kept = path.read_bytes()
                path.unlink()
                code, err = self.gate()
                self.assertEqual(code, 1)
                self.assertIn(f"MISS {name} is missing", err)
                path.write_bytes(kept)

    def test_generated_body_edits_are_rejected_even_with_the_original_digest(self):
        self.assertEqual(ledger.check(self.out)[0], [])
        for rel in ("spec/database.md", "evidence.md", "diagrams/er.svg", "report.html", "print.html", "slides.html"):
            with self.subTest(file=rel):
                path = self.out / rel
                original = path.read_text()
                path.write_text(original + "\n<!-- accidental edit -->\n")
                self.assertTrue(any(f"{rel} differs from the rendered content" in p
                                    for p in ledger.check(self.out)[0]))
                path.write_text(original)

    def test_manifest_is_required_and_must_list_every_generated_file(self):
        manifest = self.out / ledger.MANIFEST
        original = json.loads(manifest.read_text())
        del original["files"]["report.html"]
        fixture.write(manifest, original)
        self.assertTrue(any("does not describe" in p for p in ledger.check(self.out)[0]))
        manifest.unlink()
        self.assertTrue(any("missing or invalid" in p for p in ledger.check(self.out)[0]))

    def test_renderer_changes_invalidate_the_manifest(self):
        with mock.patch.object(ledger, "generator_digest", return_value="0" * 64):
            self.assertTrue(any("generated-manifest.json is stale" in p for p in ledger.check(self.out)[0]))

    def test_nested_assets_participate_in_the_input_digest(self):
        image = self.out / "screens" / "nested" / "order.png"
        fixture.write(image, "first")
        self.render()
        image.write_text("second")
        self.assertTrue(any("stale" in p for p in ledger.check(self.out)[0]))

    def test_hash_prefixed_body_is_not_exempt_from_traceability(self):
        path = self.out / "spec" / "rules.md"
        path.write_text(path.read_text() + "\n#123 has an untraced requirement.\n")
        self.render()
        self.assertTrue(any("no tag" in p for p in ledger.check(self.out)[0]))

    def test_duplicate_source_ids_do_not_make_an_inference(self):
        self.data["claims"][0].update(grade="inferred", sources=["S-001", "S-001"], reasoning="Repeated citation")
        self.save()
        self.render()
        self.assertTrue(any("inferred needs at least two sources" in p for p in ledger.check(self.out)[0]))

    def test_out_of_scope_requires_a_real_reason(self):
        for reason in (True, False, " "):
            with self.subTest(reason=reason):
                self.data["inventory"][0]["out_of_scope"] = reason
                self.save()
                self.render()
                self.assertTrue(any("out_of_scope must be a non-empty reason" in p for p in ledger.check(self.out)[0]))

    def test_invalid_shapes_and_json_are_reported_without_a_traceback(self):
        for data in ([], {"meta": []}, {"meta": self.data["meta"], "claims": [None]},
                     {"meta": self.data["meta"], "claims": [{"id": ["C-001"]}]}):
            with self.subTest(data=data):
                fixture.write(self.out / "ledger.json", data)
                self.assertTrue(ledger.check(self.out)[0])
        (self.out / "ledger.json").write_text("{")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(ledger.main(["check", str(self.out)]), 1)
        self.assertNotIn("Traceback", err.getvalue())

    def test_inline_review_comments_are_accepted_as_pr_evidence(self):
        pr = {"number": 12, "title": "Order intake", "body": "", "comments": [], "reviews": [],
              "reviewComments": [{"id": 42, "body": fixture.PR["body"], "in_reply_to_id": 41}]}
        fixture.write(self.out / "evidence" / "prs" / "12.json", pr)
        self.assertEqual(ledger.check(self.out)[0], [])

    def test_asset_traversal_and_symlinks_are_rejected_before_rendering(self):
        external = Path(self.tmp.name) / "secret.png"
        external.write_bytes(b"\x89PNG\r\n\x1a\nSECRET")
        (self.out / "screens").mkdir()
        (self.out / "screens" / "outside.png").symlink_to(external)
        for image in ("../secret.png", str(external), "screens/outside.png"):
            with self.subTest(image=image):
                self.data["screens"][0]["image"] = image
                self.save()
                with self.assertRaises(ValueError):
                    self.render()
                self.assertTrue(ledger.check(self.out)[0])
        self.assertNotIn("U0VDUkVU", (self.out / "report.html").read_text())

    def test_png_with_jpeg_extension_is_rejected(self):
        path = self.out / "screens" / "wrong.jpeg"
        path.parent.mkdir()
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        problems = []
        model.miss_image(problems.append, "V-001", "screens/wrong.jpeg", self.out)
        self.assertTrue(any("not a PNG or JPEG" in p for p in problems))

    def test_column_location_does_not_accept_a_substring_of_another_name(self):
        repo = mock.Mock(revision=self.sha)
        repo.file.return_value = "CREATE TABLE orders (uuid TEXT);\n"
        self.assertIsNotNone(model.located(repo, "schema.sql:1", "id"))
        self.assertIsNone(model.located(repo, "schema.sql:1", "uuid"))


class GitReadingRegression(unittest.TestCase):
    def test_only_commits_reachable_from_the_revision_are_read(self):
        with fixture.tmpdir() as tmp:
            root, first = fixture.make_repo(tmp)
            fixture.git(root, "commit", "-q", "--allow-empty", "-m", "Later")
            later = fixture.git(root, "rev-parse", "HEAD")
            old, new = Repo(root, first), Repo(root, later)
            self.assertIsNone(old.commit(later))
            self.assertEqual(old.commit(first[:10])[0], first)
            self.assertEqual(new.commit(first)[0], first)
            self.assertEqual(new.commit(later), (later, "Later\n\n"))

    def test_batch_file_reads_preserve_unrestricted_evidence_at_the_pinned_revision(self):
        with fixture.tmpdir() as tmp:
            root, _ = fixture.make_repo(tmp)
            name = "large\nsource.txt"
            raw = b"\x00first\r\n" + b"a" * 1_000_000 + b"\r\nlast\xff"
            (root / name).write_bytes(raw)
            fixture.git(root, "add", ".")
            fixture.git(root, "commit", "-qm", "Add large source")
            repo = Repo(root)
            (root / name).write_text("replacement")
            fixture.git(root, "commit", "-qam", "Change source")
            with repo.batch_files():
                self.assertEqual(repo.file(name), raw.decode("utf-8", "replace"))
                self.assertIsNone(repo.file("absent"))
                self.assertEqual(repo.file("README.md"), fixture.FILES["README.md"])

    def test_non_utf8_filename_is_reported_before_an_existing_output_is_opened(self):
        with fixture.tmpdir() as tmp:
            root, _ = fixture.make_repo(tmp)
            blob = fixture.git(root, "rev-parse", "HEAD:src/app.js").encode("ascii")
            subprocess.run(["git", "-C", root, "update-index", "-z", "--index-info"],
                           input=b"100644 " + blob + b"\tinvalid-\xff.js\0", env=fixture.GIT_ENV, check=True)
            fixture.git(root, "commit", "-qm", "Add a non-UTF-8 filename")
            output = Path(tmp) / "inventory.json"
            output.write_bytes(b'{"previous": "valid"}\n')
            with contextlib.redirect_stderr(io.StringIO()) as err:
                code = inventory.main([str(root), "--out", str(output)])
            self.assertEqual(code, 2)
            self.assertIn("filenames must be valid UTF-8", err.getvalue())
            self.assertEqual(output.read_bytes(), b'{"previous": "valid"}\n')

    def test_batch_reads_keep_unusual_filenames_and_skip_large_blobs_in_order(self):
        with fixture.tmpdir() as tmp:
            root, _ = fixture.make_repo(tmp)
            fixture.write(root / "line\nbreak.txt", "newline filename")
            fixture.write(root / "tab\tname.txt", "tab filename")
            fixture.write(root / "same\rname.txt", "carriage return filename")
            fixture.write(root / "same\nname.txt", "line feed filename")
            fixture.write(root / "large.txt", "x" * 150000)
            fixture.write(root / "last.txt", "last")
            fixture.git(root, "add", ".")
            fixture.git(root, "commit", "-qm", "Add unusual paths")
            repo = Repo(root)
            self.assertIn("line\nbreak.txt", repo.paths())
            self.assertEqual(repo.file("same\rname.txt"), "carriage return filename")
            self.assertEqual(repo.file("same\nname.txt"), "line feed filename")
            found = dict(repo.read_many(["line\nbreak.txt", "large.txt", "missing.txt", "tab\tname.txt", "last.txt"], 100))
            self.assertEqual(found, {"line\nbreak.txt": "newline filename", "tab\tname.txt": "tab filename", "last.txt": "last"})
            self.assertIsNone(repo.file("src"))
            with self.assertRaises(GitError):
                Repo(root, "--all")


if __name__ == "__main__":
    unittest.main()
