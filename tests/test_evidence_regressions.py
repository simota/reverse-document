"""Paginated conversations, inline code reviews and partial harvests."""
import contextlib
import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import fixture
import evidence


class EvidenceRegression(unittest.TestCase):
    def test_history_preserves_utf8_and_whitespace_in_changed_paths(self):
        names = [" leading.py", "trailing.py ", "日本語.sql", "tab\tname.py",
                 "line\nname.py", "\nfirst.py", "carriage\rreturn.py",
                 "record\x1eseparator.py", "unit\x1fseparator.py", "a" * 40]
        with fixture.tmpdir() as tmp:
            root, _ = fixture.make_repo(tmp)
            for name in names:
                fixture.write(root / name, "example\n")
            fixture.git(root, "add", ".")
            fixture.git(root, "commit", "-qm", "Track unusual paths")
            records = list(evidence.log(evidence.Repo(root), None, [], 1))
        self.assertEqual(len(records), 1)
        self.assertCountEqual(records[0]["files"], names)

    def test_history_message_separators_do_not_split_records_or_fields(self):
        subject = "Keep record \x1e and field \x1f separators (#23)"
        body = "Intent includes \x1e and \x1f verbatim. Closes #17."
        with fixture.tmpdir() as tmp:
            root, first = fixture.make_repo(tmp)
            fixture.git(root, "commit", "--allow-empty", "-qm", subject + "\n\n" + body)
            last = fixture.git(root, "rev-parse", "HEAD")
            records = list(evidence.log(evidence.Repo(root), None, [], 10))
        self.assertEqual([r["sha"] for r in records], [last, first])
        self.assertEqual(records[0]["subject"], subject)
        self.assertEqual(records[0]["body"], body)
        self.assertEqual(records[0]["refs"], [17, 23])
        self.assertEqual(records[0]["pr"], 23)
        self.assertEqual(records[0]["files"], [])
        self.assertIn("src/app.js", records[1]["files"])

    def test_history_keeps_merge_and_empty_commits_separate(self):
        with fixture.tmpdir() as tmp:
            root, first = fixture.make_repo(tmp)
            fixture.git(root, "checkout", "-qb", "feature")
            fixture.write(root / "feature.py", "feature\n")
            fixture.git(root, "add", ".")
            fixture.git(root, "commit", "-qm", "Feature")
            feature = fixture.git(root, "rev-parse", "HEAD")
            fixture.git(root, "checkout", "-q", "main")
            fixture.git(root, "commit", "--allow-empty", "-qm", "Empty main change")
            empty = fixture.git(root, "rev-parse", "HEAD")
            fixture.git(root, "merge", "--no-ff", "-qm", "Merge feature", "feature")
            merged = fixture.git(root, "rev-parse", "HEAD")
            records = {r["sha"]: r for r in evidence.log(evidence.Repo(root), None, [], 10)}
        self.assertEqual(set(records), {first, feature, empty, merged})
        self.assertEqual(records[merged]["parents"], [empty, feature])
        self.assertEqual(records[merged]["files"], [])
        self.assertEqual(records[empty]["files"], [])
        self.assertEqual(records[feature]["files"], ["feature.py"])
        self.assertEqual(records[first]["parents"], [])

    def test_history_path_filter_keeps_literal_newlines(self):
        name = "src/filtered\nfile.py"
        with fixture.tmpdir() as tmp:
            root, first = fixture.make_repo(tmp)
            fixture.write(root / name, "one\n")
            fixture.write(root / "other.py", "other\n")
            fixture.git(root, "add", ".")
            fixture.git(root, "commit", "-qm", "Filtered paths")
            last = fixture.git(root, "rev-parse", "HEAD")
            records = list(evidence.log(evidence.Repo(root), f"{first}..{last}", [name], 10))
        self.assertEqual([r["sha"] for r in records], [last])
        self.assertEqual(records[0]["files"], [name])

    def test_history_ignores_signature_display_configuration(self):
        with fixture.tmpdir() as tmp:
            root, first = fixture.make_repo(tmp)
            raw = subprocess.check_output(["git", "-C", str(root), "cat-file", "commit", first])
            header, message = raw.split(b"\n\n", 1)
            # Signature validity is not under test. A signature header makes
            # Git print verification diagnostics when log.showSignature is on.
            raw = (header + b"\ngpgsig -----BEGIN PGP SIGNATURE-----\n "
                   b"\n invalid test signature\n -----END PGP SIGNATURE-----\n\n" + message)
            signed = subprocess.check_output(
                ["git", "-C", str(root), "hash-object", "-t", "commit", "-w", "--stdin"], input=raw
            ).decode("ascii").strip()
            fixture.git(root, "update-ref", "refs/heads/main", signed)
            fixture.git(root, "config", "log.showSignature", "false")
            expected = list(evidence.log(evidence.Repo(root), None, [], 10))
            fixture.git(root, "config", "log.showSignature", "true")
            self.assertEqual(list(evidence.log(evidence.Repo(root), None, [], 10)), expected)
            self.assertEqual(expected[0]["sha"], signed)
            self.assertIn("src/app.js", expected[0]["files"])

    def test_range_cannot_inject_a_git_option_that_writes_to_the_checkout(self):
        with fixture.tmpdir() as tmp:
            root, _ = fixture.make_repo(tmp)
            target = root / "src/app.js"
            original = target.read_bytes()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
                code = evidence.main(["harvest", str(Path(tmp) / "out"), "--repo", str(root),
                                      "--range=--output=src/app.js"])
            self.assertEqual(code, 2)
            self.assertIn("--range must be a commit range", err.getvalue())
            self.assertEqual(target.read_bytes(), original)

    def test_range_is_resolved_and_cannot_include_commits_after_the_revision(self):
        with fixture.tmpdir() as tmp:
            root, original = fixture.make_repo(tmp)
            fixture.write(root / "later.txt", "later")
            fixture.git(root, "add", ".")
            fixture.git(root, "commit", "-qm", "Later")
            current = fixture.git(root, "rev-parse", "HEAD")
            pinned = evidence.Repo(root, original)
            with self.assertRaisesRegex(evidence.GitError, "not reachable"):
                list(evidence.log(pinned, f"{original}..{current}", [], 10))
            entries = list(evidence.log(evidence.Repo(root), "HEAD~1..HEAD", [], 10))
            self.assertEqual([entry["sha"] for entry in entries], [current])
            out = Path(tmp) / "out"
            self.assertEqual(evidence.main(["harvest", str(out), "--repo", str(root),
                                            "--range", "HEAD~1..HEAD"]), 0)
            meta = json.loads((out / "evidence/meta.json").read_text())
            self.assertEqual((meta["range_start"], meta["range_end"]), (original, current))

    def test_collection_reads_all_concatenated_json_pages(self):
        pages = '[{"id": 1, "body": "first"}]\n[{"id": 2, "body": "reply"}]\n[]\n'
        with mock.patch.object(evidence, "gh", return_value=(pages, None)) as gh:
            result, error = evidence.collection("repos/{owner}/{repo}/pulls/12/comments?per_page=100", "/repo")
        self.assertIsNone(error)
        self.assertEqual([x["id"] for x in result], [1, 2])
        self.assertIn("--paginate", gh.call_args.args[0])

    def test_bad_collection_is_reported_instead_of_accepted_as_empty(self):
        for text in ("", "{}", '[1]', '[{"id": 1}]broken'):
            with self.subTest(text=text), mock.patch.object(evidence, "gh", return_value=(text, None)):
                result, error = evidence.collection("endpoint", "/repo")
                self.assertIsNone(result)
                self.assertTrue(error)

    def test_pr_collects_inline_replies_and_all_other_conversation_pages(self):
        def gh(args, cwd):
            if args[:2] == ["pr", "view"]:
                return json.dumps({"number": 12, "title": "Title", "body": "Body"}), None
            endpoint = args[-1]
            if "/pulls/12/comments" in endpoint:
                return '[{"id":10,"body":"Rule","path":"a.py","commit_id":"abc"}]\n' \
                       '[{"id":11,"body":"Agreed","in_reply_to_id":10}]', None
            return '[{"body":"A"}]\n[{"body":"B"}]', None

        with fixture.tmpdir() as tmp, mock.patch.object(evidence, "gh", side_effect=gh):
            warnings = []
            self.assertEqual(evidence.fetch(12, tmp, Path(tmp), kind="pr", incomplete=warnings), ("pr", None))
            data = json.loads((Path(tmp) / "prs/12.json").read_text())
        self.assertEqual(warnings, [])
        self.assertEqual([x["id"] for x in data["reviewComments"]], [10, 11])
        self.assertEqual(data["reviewComments"][1]["in_reply_to_id"], 10)
        self.assertEqual(len(data["comments"]), 2)
        self.assertEqual(len(data["reviews"]), 2)
        self.assertIn("harvestedAt", data)

    def test_partial_harvest_keeps_the_description_and_records_missing_sections(self):
        def gh(args, cwd):
            if args[:2] == ["pr", "view"]:
                return json.dumps({"number": 12, "title": "Title", "body": "Body"}), None
            return None, "service unavailable"

        with fixture.tmpdir() as tmp, mock.patch.object(evidence, "gh", side_effect=gh):
            warnings = []
            self.assertEqual(evidence.fetch(12, tmp, Path(tmp), kind="pr", want_diff=True, incomplete=warnings), ("pr", None))
            self.assertEqual(json.loads((Path(tmp) / "prs/12.json").read_text())["body"], "Body")
        self.assertEqual({x["part"] for x in warnings}, {"comments", "reviews", "reviewComments", "diff"})

    def test_timeout_is_reported_as_unavailable(self):
        with mock.patch.object(evidence.subprocess, "run", side_effect=subprocess.TimeoutExpired("gh", 60)):
            result, error = evidence.gh(["api", "endpoint"], "/repo")
        self.assertIsNone(result)
        self.assertIn("timed out", error)

    def test_invalid_view_response_is_not_saved(self):
        for text in ("not-json", "[]", '{"number":13}'):
            with self.subTest(text=text), fixture.tmpdir() as tmp, \
                    mock.patch.object(evidence, "gh", return_value=(text, None)):
                kind, error = evidence.fetch(12, tmp, Path(tmp), kind="pr")
                self.assertIsNone(kind)
                self.assertTrue(error)
                self.assertFalse((Path(tmp) / "prs/12.json").exists())


if __name__ == "__main__":
    unittest.main()
