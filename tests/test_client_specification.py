import contextlib
import io
import unittest

import fixture
import ledger


class ClientSpecification(unittest.TestCase):
    def test_changed_behaviour_and_evidence_limits_reach_the_deliverables(self):
        with fixture.tmpdir() as base:
            repo, revision = fixture.make_repo(base)
            out = fixture.make_out(base, repo, revision)
            data = fixture.ledger(repo, revision)
            data["meta"]["mode"] = "change"
            claim = data["claims"][0]
            claim.update(change="changed", before="Orders above the limit went to manual review.")
            gap = data["gaps"][0]
            gap.update(plain="Please tell us which currency to use.", statement="The limit currency is not recorded.")
            for lang in ("ja", "en"):
                with self.subTest(lang=lang):
                    data["meta"]["lang"] = lang
                    fixture.write(out / "ledger.json", data)
                    with contextlib.redirect_stdout(io.StringIO()):
                        ledger.render(out)
                    self.assertEqual(ledger.check(out)[0], [])
                    for file in ("slides.html", "print.html", "report.html", "spec/open-questions.md", "index.md"):
                        page = (out / file).read_text(encoding="utf-8")
                        for internal in (gap["question"], gap["plain"], gap["ask"], 'contenteditable=', '#review-sheet'):
                            self.assertNotIn(internal, page, file)
                        if file != "spec/open-questions.md":
                            self.assertIn(claim["before"], page, file)
                            self.assertIn(claim["statement"], page, file)
                        if file in ("print.html", "report.html", "spec/open-questions.md"):
                            self.assertIn(gap["statement"], page, file)
