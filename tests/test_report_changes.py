import unittest

import fixture
import generated
import ledger
import report
from labels import TEXT, TITLES


class ReportChanges(unittest.TestCase):
    def test_each_change_preserves_order_and_links_back_from_its_specific_evidence(self):
        data = fixture.ledger(".", "0123456789abcdef")
        added, changed, removed = data["claims"]
        for claim, kind in zip(data["claims"], ("added", "changed", "removed")):
            claim["change"] = kind
        changed["before"] = "Orders above the cap returned `200`."
        removed.update(before="The operator could set `CREDIT_LIMIT`.", statement="The override was removed.")
        for lang in ("en", "ja"):
            with self.subTest(lang=lang):
                data["meta"].update(mode="change", lang=lang)
                t = TEXT[lang]
                claims = {c["id"]: c for c in data["claims"]}
                page = report.page(data, list(fixture.SPEC.items()), {}, t, TITLES[lang], "", ledger.GRADES,
                                   delta=generated.delta_md(data, claims, t))
                delta = page.split('id="delta">', 1)[1].split("</section>", 1)[0]
                rows = delta.split('<li><div class="change-meta">')[1:]
                self.assertEqual(len(rows), 3)
                for claim, row in zip((added, changed, removed), rows):
                    self.assertIn(t["changes"][claim["change"]], row)
                    self.assertIn(f'<dt>{t["this_version"]}</dt>', row)
                    if claim["change"] == "added":
                        self.assertNotIn(f'<dt>{t["before"]}</dt>', row)
                    else:
                        self.assertLess(row.index(f'<dt>{t["before"]}</dt>'), row.index(f'<dt>{t["this_version"]}</dt>'))
                        self.assertIn("<code>", row)
                    tid = claim["id"]
                    self.assertIn(f'href="#{tid}"', row)
                    self.assertIn(f'id="cite-delta-{tid}-1"', row)
                    entry = page.split(f'class="entry" id="{tid}"')[1].split("</ul>")[0]
                    self.assertIn(f'href="#cite-delta-{tid}-1"', entry)
                    self.assertIn(f'href="#cite-{claim["doc"]}-{tid}-1"', entry)
