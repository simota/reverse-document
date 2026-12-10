import ast
import sys
import unittest

import fixture

SCRIPTS = fixture.SKILL / "scripts"
SIBLINGS = {p.stem for p in SCRIPTS.glob("*.py")}
PROCESS_RUNNERS = {"gitio", "output", "evidence", "pdf"}


def imported_modules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module.split(".")[0]


class Constraints(unittest.TestCase):
    def test_scripts_import_only_the_standard_library(self):
        for path in sorted(SCRIPTS.glob("*.py")):
            for top in imported_modules(path):
                with self.subTest(script=path.name, module=top):
                    self.assertTrue(top in sys.stdlib_module_names or top in SIBLINGS,
                                    f"{path.name} imports {top}; scripts use only the standard library")

    def test_only_the_process_modules_start_processes(self):
        for path in sorted(SCRIPTS.glob("*.py")):
            if path.stem in PROCESS_RUNNERS:
                continue
            with self.subTest(script=path.name):
                self.assertFalse("subprocess" in set(imported_modules(path)),
                                 f"{path.name} starts a process; read the target tree through gitio.Repo")


if __name__ == "__main__":
    unittest.main()
