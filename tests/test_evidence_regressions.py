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
