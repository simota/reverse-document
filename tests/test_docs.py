import re
import unittest

import fixture
import ledger

SKILL_MD = (fixture.SKILL / "SKILL.md").read_text(encoding="utf-8")
DOCS = [fixture.REPO / "README.md", fixture.SKILL / "SKILL.md", *sorted((fixture.SKILL / "reference").glob("*.md"))]


class Docs(unittest.TestCase):
    def test_frontmatter(self):
        self.assertTrue(SKILL_MD.startswith("---\nname: reverse-document\n"))
        description = re.search(r"^description: (.*)$", SKILL_MD, re.M).group(1)
        self.assertLessEqual(len(description), 400)

    def test_every_reference_is_cited_and_headed(self):
        refs = sorted((fixture.SKILL / "reference").glob("*.md"))
        self.assertTrue(refs)
        for path in refs:
            self.assertIn(f"reference/{path.name}", SKILL_MD)
            self.assertIn("**Read when:**", path.read_text(encoding="utf-8")[:300])

    def test_cited_paths_exist(self):
        cited = re.compile(r"`((?:reference|scripts)/[\w.-]+)`")
        for doc in DOCS:
            for ref in set(cited.findall(doc.read_text(encoding="utf-8"))):
                base = fixture.SKILL if (fixture.SKILL / ref).exists() else fixture.REPO
                self.assertTrue((base / ref).exists(), f"{doc.name} cites missing {ref}")

    def test_document_set_matches_the_reference(self):
        text = (fixture.SKILL / "reference" / "documents.md").read_text(encoding="utf-8")
        listed = re.findall(r"^\| `([a-z-]+)` \|", text, re.M)
        self.assertEqual(tuple(listed), ledger.DOCS)

    def test_label_sets_match(self):
        self.assertEqual(set(ledger.TEXT["ja"]), set(ledger.TEXT["en"]))
        self.assertEqual(set(ledger.TITLES["ja"]), set(ledger.TITLES["en"]))
        self.assertEqual(set(ledger.TEXT["en"]["grade"]), set(ledger.GRADES))


if __name__ == "__main__":
    unittest.main()
