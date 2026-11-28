"""Boolean model fields must not turn strings or numbers into specification facts."""
import contextlib
import copy
import io
import json
from pathlib import Path
import unittest

import fixture
import ledger


class ModelBooleanRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = fixture.tmpdir()
        self.addCleanup(self.tmp.cleanup)
        root, sha = fixture.make_repo(self.tmp.name)
        self.out = fixture.make_out(self.tmp.name, root, sha)
        self.data = fixture.with_more(json.loads((self.out / "ledger.json").read_text()))
        fixture.write(self.out / "ledger.json", self.data)
        self.render()

    def render(self):
        with contextlib.redirect_stdout(io.StringIO()):
            ledger.render(self.out)

    def flags(self, data):
        column = data["entities"][0]["columns"][1]
        parameter = data["endpoints"][0]["request"][0]
        return ((column, "nullable", "entities[0].columns[1].nullable"),
                (column, "implicit", "entities[0].columns[1].implicit"),
                (parameter, "required", "endpoints[0].request[0].required"))

    def test_invalid_flags_fail_the_gate_and_preserve_rendered_outputs(self):
        before = {p.relative_to(self.out): p.read_bytes() for p in self.out.rglob("*")
                  if p.is_file() and p.name != "ledger.json"}
        for index in range(3):
            with self.subTest(field=index):
                data = copy.deepcopy(self.data)
                entry, field, where = self.flags(data)[index]
                entry[field] = "false"
                fixture.write(self.out / "ledger.json", data)
                self.assertIn(f"{where} must be a boolean or null", ledger.check(self.out)[0])
                with self.assertRaisesRegex(ValueError, "must be a boolean or null"):
                    self.render()
                self.assertEqual(before, {p.relative_to(self.out): p.read_bytes() for p in self.out.rglob("*")
                                         if p.is_file() and p.name != "ledger.json"})

    def test_merge_rejects_strings_numbers_and_containers_without_replacing_the_ledger(self):
        path = self.out / "ledger.json"
        before = path.read_bytes()
        fragment = Path(self.tmp.name) / "fragment.json"
        for index in range(3):
            for value in ("false", "true", 0, 1, [], {}):
                with self.subTest(field=index, value=value):
                    data = copy.deepcopy(self.data)
                    entry, field, _ = self.flags(data)[index]
                    entry[field] = value
                    key = "endpoints" if field == "required" else "entities"
                    fixture.write(fragment, {key: data[key]})
                    with self.assertRaisesRegex(ValueError, "must be a boolean or null"):
                        with contextlib.redirect_stdout(io.StringIO()):
                            ledger.merge(path, [fragment])
                    self.assertEqual(path.read_bytes(), before)

    def test_boolean_null_and_omitted_flags_keep_their_existing_meaning(self):
        omitted = object()
        for value in (True, False, None, omitted):
            with self.subTest(value=value):
                data = copy.deepcopy(self.data)
                for entry, field, _ in self.flags(data):
                    if value is omitted:
                        entry.pop(field, None)
                    else:
                        entry[field] = value
                fixture.write(self.out / "ledger.json", data)
                self.render()
                self.assertEqual(ledger.check(self.out)[0], [])
                nullable = "yes" if value is True else "no"
                required = "required" if value is True else "optional"
                self.assertIn(f"| 2 | `total` | `INTEGER` | {nullable} |",
                              (self.out / "spec/database.md").read_text())
                self.assertIn(f"| `total` | body | `integer` | {required} |",
                              (self.out / "spec/api.md").read_text())


if __name__ == "__main__":
    unittest.main()
