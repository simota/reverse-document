import unittest

import fixture
import ledger


class ClientContext(unittest.TestCase):
    def test_each_edition_includes_the_system_boundary_once(self):
        with fixture.tmpdir() as base:
            root, revision = fixture.make_repo(base)
            out = fixture.make_out(base, root, revision)
            fixture.write(out / "ledger.json", fixture.with_model(fixture.ledger(root, revision)))
            for reference, embedded in (("`diagrams/context.svg`", False),
                                        ("![System boundary](../diagrams/context.svg)", True)):
                with self.subTest(reference=reference):
                    fixture.write(out / "spec/rules.md", fixture.SPEC["rules"] + "\n" + reference + "\n")
                    ledger.render(out)
                    for edition in ("report.html", "print.html"):
                        content = (out / edition).read_text(encoding="utf-8")
                        self.assertEqual(content.count('aria-label="Context diagram"'), 1)
                        chapter = content.split('id="doc-rules">', 1)[1].split("</section>", 1)[0]
                        self.assertEqual('aria-label="Context diagram"' in chapter, embedded)
