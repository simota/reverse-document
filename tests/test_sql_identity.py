"""SQL object identity and dependency regressions with independent SQLite state."""
import contextlib
import io
import json
import random
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace

import fixture
import inventory
import ledger
import model
import schema
import sqlnames
from gitio import Repo


class Files:
    def __init__(self, text):
        self.text = text

    def paths(self):
        return ["schema.sql"]

    def read_many(self, paths):
        yield "schema.sql", self.text


def extract(text):
    entities, relations = schema.extract(Files(text))
    names = {e["id"]: e["name"] for e in entities}
    return ({e["name"]: {c["name"]: c for c in e["columns"]} for e in entities},
            {(names[r["from"]], r["via"], names[r["to"]]) for r in relations})


class SqlIdentity(unittest.TestCase):
    def test_independent_namespaces_match_sqlite_after_ddl(self):
        for quote in (lambda x: x, lambda x: '"' + x + '"', lambda x: '`' + x + '`', lambda x: '[' + x + ']'):
            with self.subTest(quote=quote("name")):
                name = lambda ns, table: quote(ns) + "." + quote(table)
                ddl = (f"CREATE TABLE {name('billing', 'accounts')} (id INT, balance INT);\n"
                       f"CREATE TABLE {name('shipping', 'accounts')} (id INT, address TEXT);\n"
                       f"CREATE TABLE IF NOT EXISTS {name('billing', 'accounts')} (replacement INT);\n"
                       f"ALTER TABLE {name('billing', 'accounts')} ADD COLUMN memo TEXT;\n"
                       f"ALTER TABLE {name('shipping', 'accounts')} DROP COLUMN address;\n"
                       f"CREATE TABLE {name('billing', 'temporary')} (id INT);\n"
                       f"DROP TABLE {name('billing', 'temporary')};\n")
                with contextlib.closing(sqlite3.connect(":memory:")) as db:
                    for ns in ("billing", "shipping"):
                        db.execute(f"ATTACH DATABASE ':memory:' AS {ns}")
                    db.executescript(ddl)
                    expected = {}
                    for ns in ("billing", "shipping"):
                        for (table,) in db.execute(f"SELECT name FROM {ns}.sqlite_schema WHERE type='table'"):
                            expected[f"{ns}.{table}"] = {row[1] for row in db.execute(f"PRAGMA {ns}.table_info({table})")}
                actual, _ = extract(ddl)
                self.assertEqual({name: set(cols) for name, cols in actual.items()}, expected)

    def test_qualification_is_not_a_dot_in_one_identifier(self):
        ddl = ('CREATE TABLE a.items (id INT);\n'
               'CREATE TABLE "a.items" (literal INT);\n'
               'CREATE TABLE "A"."items" (case_sensitive INT);\n'
               'CREATE TABLE "a""b"."items" (escaped INT);\n')
        tables, _ = extract(ddl)
        self.assertEqual(set(tables), {"a.items", '"a.items"', '"A".items', '"a""b".items'})
        self.assertNotEqual(sqlnames.key("a.items"), sqlnames.key('"a.items"'))
        self.assertTrue(sqlnames.mentions('CREATE TABLE [a].[items] (id INT);', 'a.items'))
        self.assertFalse(sqlnames.mentions('CREATE TABLE [a.items] (id INT);', 'a.items'))

    def test_non_sql_source_strings_keep_the_existing_location_contract(self):
        repo = SimpleNamespace(revision='0' * 40, file=lambda _: '__tablename__ = "Orders"\n')
        self.assertIsNone(model.located(repo, 'models.py:1', 'Orders'))
        self.assertIsNotNone(model.located(repo, 'models.py:1', 'Order'))

    def test_qualified_foreign_keys_keep_both_endpoints(self):
        tables, links = extract('CREATE TABLE a.people (id INT PRIMARY KEY);\n'
                                'CREATE TABLE b.people (id INT PRIMARY KEY);\n'
                                'CREATE TABLE a.orders (buyer INT REFERENCES a.people(id));\n'
                                'CREATE TABLE b.orders (buyer INT, FOREIGN KEY (buyer) REFERENCES b.people(id));\n')
        self.assertEqual(set(tables), {'a.people', 'b.people', 'a.orders', 'b.orders'})
        self.assertEqual(links, {('a.orders', 'buyer', 'a.people'), ('b.orders', 'buyer', 'b.people')})

    def test_quoted_delimiters_in_foreign_key_lists_match_sqlite(self):
        quote = lambda value: '"' + value.replace('"', '""') + '"'
        for target in ('item)id', 'item(id', 'item,id', 'item"id'):
            for local in ('ref)id', 'ref,id'):
                for inline in (True, False):
                    with self.subTest(target=target, local=local, inline=inline):
                        column = f'{quote(local)} INTEGER'
                        clause = f'REFERENCES parent({quote(target)})'
                        child = column + ' ' + clause if inline else column + f', FOREIGN KEY ({quote(local)}) ' + clause
                        ddl = (f'CREATE TABLE parent ({quote(target)} INTEGER, PRIMARY KEY ({quote(target)}));\n'
                               f'CREATE TABLE child ({child});\n')
                        with contextlib.closing(sqlite3.connect(':memory:')) as db:
                            db.executescript(ddl)
                            fk = db.execute('PRAGMA foreign_key_list(child)').fetchone()
                            self.assertEqual((fk[2], fk[3], fk[4]), ('parent', local, target))
                        stderr = io.StringIO()
                        with contextlib.redirect_stderr(stderr):
                            tables, links = extract(ddl)
                        self.assertEqual(stderr.getvalue(), '')
                        self.assertEqual(links, {('child', quote(local), 'parent')})
                        self.assertEqual(tables['parent'][quote(target)]['key'], 'PK')
                        self.assertEqual(tables['child'][quote(local)]['key'], 'FK')

    def test_cascade_removes_dependencies_with_quoted_delimiters(self):
        for target, local in (('"item)id"', '"ref)id"'), ('"item,id"', '"ref,id"')):
            for inline in (True, False):
                with self.subTest(target=target, local=local, inline=inline):
                    column = f'{local} INTEGER'
                    clause = f'REFERENCES parent({target})'
                    child = column + ' ' + clause if inline else column + f', FOREIGN KEY ({local}) ' + clause
                    ddl = (f'CREATE TABLE parent ({target} INTEGER PRIMARY KEY, kept TEXT);\n'
                           f'CREATE TABLE child ({child});\n'
                           f'ALTER TABLE parent DROP COLUMN {target} CASCADE;\n')
                    stderr = io.StringIO()
                    with contextlib.redirect_stderr(stderr):
                        tables, links = extract(ddl)
                    self.assertEqual(stderr.getvalue(), '')
                    self.assertEqual(links, set())
                    self.assertEqual(set(tables['parent']), {'kept'})
                    self.assertEqual(tables['child'][local]['key'], '')

    def test_constraint_words_in_quoted_target_names_are_not_column_constraints(self):
        for name in ('PRIMARY KEY', 'NOT NULL', 'UNIQUE', 'DEFAULT 7', 'REFERENCES ghost(id)', 'CHECK (id > 0)'):
            with self.subTest(name=name):
                quoted = '"' + name + '"'
                ddl = (f'CREATE TABLE parent ({quoted} INTEGER PRIMARY KEY);\n'
                       f'CREATE TABLE child (ref INTEGER REFERENCES parent({quoted}));\n')
                with contextlib.closing(sqlite3.connect(':memory:')) as db:
                    db.executescript(ddl)
                    child = db.execute('PRAGMA table_info(child)').fetchone()
                    self.assertEqual((child[3], child[4], child[5]), (0, None, 0))
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    tables, links = extract(ddl)
                self.assertEqual(stderr.getvalue(), '')
                self.assertEqual(links, {('child', 'ref', 'parent')})
                column = tables['child']['ref']
                self.assertEqual((column['nullable'], column['default'], column['key'], column['constraint']),
                                 (True, None, 'FK', None))

    def test_references_in_quoted_table_and_constraint_names_do_not_change_the_target(self):
        ddl = ('CREATE TABLE "REFERENCES ghost(id)" (id INTEGER PRIMARY KEY);\n'
               'CREATE TABLE child (ref INT CONSTRAINT "REFERENCES phantom(id) PRIMARY KEY" '
               'references "REFERENCES ghost(id)"(id));\n'
               'CREATE TABLE other (ref INT, CONSTRAINT "REFERENCES phantom(id)" '
               'FOREIGN KEY (ref) REFERENCES "REFERENCES ghost(id)"(id));\n')
        with contextlib.closing(sqlite3.connect(':memory:')) as db:
            db.executescript(ddl)
            self.assertEqual(db.execute('PRAGMA foreign_key_list(child)').fetchone()[2], 'REFERENCES ghost(id)')
            self.assertEqual(db.execute('PRAGMA foreign_key_list(other)').fetchone()[2], 'REFERENCES ghost(id)')
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            tables, links = extract(ddl)
        self.assertEqual(stderr.getvalue(), '')
        self.assertEqual(links, {('child', 'ref', '"REFERENCES ghost(id)"'),
                                 ('other', 'ref', '"REFERENCES ghost(id)"')})
        for name in ('child', 'other'):
            self.assertEqual(tables[name]['ref']['key'], 'FK')
            self.assertTrue(tables[name]['ref']['nullable'])

    def test_literals_and_check_expressions_do_not_become_column_flags(self):
        ddl = ('CREATE TABLE settings (value TEXT DEFAULT \'PRIMARY KEY UNIQUE NOT NULL REFERENCES ghost(id)\', '
               'observed TEXT CHECK (observed IS NOT NULL));\n')
        with contextlib.closing(sqlite3.connect(':memory:')) as db:
            db.executescript(ddl)
            expected = {row[1]: (row[3], row[4], row[5]) for row in db.execute('PRAGMA table_info(settings)')}
        tables, links = extract(ddl)
        self.assertEqual(links, set())
        for name, column in tables['settings'].items():
            self.assertEqual((not column['nullable'], column['default'], 'PK' in column['key']), expected[name])
            self.assertEqual(column['key'], '')

    def test_unqualified_target_is_not_guessed_from_a_schema(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            _, links = extract('CREATE TABLE a.people (id INT PRIMARY KEY);\n'
                               'CREATE TABLE b.people (id INT PRIMARY KEY);\n'
                               'CREATE TABLE a.orders (buyer INT REFERENCES people(id));\n')
        self.assertEqual(links, set())
        self.assertIn('no exact table', stderr.getvalue())
        self.assertIn('search_path', stderr.getvalue())

    def test_missing_target_column_warns_without_drawing_a_relation(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            _, links = extract('CREATE TABLE people (id INT PRIMARY KEY);\n'
                               'CREATE TABLE orders (buyer INT REFERENCES people(missing));\n')
        self.assertEqual(links, set())
        self.assertIn('unavailable target column', stderr.getvalue())

    def test_inventory_still_surfaces_table_statements_the_extractor_cannot_expand(self):
        ddl = 'CREATE TABLE a.summary AS SELECT * FROM a.source;\n'
        items, _, _ = inventory.scan(Files(ddl))
        self.assertEqual([item['name'] for item in items], ['table a.summary'])
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            tables, _ = extract(ddl)
        self.assertEqual(tables, {})
        self.assertIn('unsupported table statement', stderr.getvalue())

    def test_drop_cascade_removes_only_dependent_foreign_keys(self):
        tables, links = extract('CREATE TABLE a.people (id INT PRIMARY KEY, code INT UNIQUE);\n'
                                'CREATE TABLE b.people (id INT PRIMARY KEY);\n'
                                'CREATE TABLE orders (buyer INT UNIQUE REFERENCES a.people(id),\n'
                                '  other_buyer INT REFERENCES b.people(id), code INT REFERENCES a.people(code));\n'
                                'ALTER TABLE a.people DROP COLUMN id CASCADE;\n')
        self.assertEqual(set(tables['a.people']), {'code'})
        self.assertEqual(tables['orders']['buyer']['key'], 'UK')
        self.assertEqual(tables['orders']['other_buyer']['key'], 'FK')
        self.assertEqual(links, {('orders', 'other_buyer', 'b.people'), ('orders', 'code', 'a.people')})

    def test_cascade_resolves_an_omitted_target_column_from_its_primary_key(self):
        tables, links = extract('CREATE TABLE people (id INT PRIMARY KEY, name TEXT);\n'
                                'CREATE TABLE orders (buyer INT REFERENCES people);\n'
                                'ALTER TABLE people DROP COLUMN id CASCADE;\n')
        self.assertEqual(links, set())
        self.assertEqual(tables['orders']['buyer']['key'], '')

    def test_drop_without_cascade_does_not_claim_a_dependent_drop_succeeded(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            tables, links = extract('CREATE TABLE people (id INT PRIMARY KEY);\n'
                                    'CREATE TABLE orders (buyer INT REFERENCES people(id));\n'
                                    'ALTER TABLE people DROP COLUMN id RESTRICT;\n')
        self.assertIn('id', tables['people'])
        self.assertEqual(links, {('orders', 'buyer', 'people')})
        self.assertIn('statement not applied', stderr.getvalue())

    def test_cascade_removes_a_composite_dependency_without_inventing_a_relation(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            tables, links = extract('CREATE TABLE parent (a INT, b INT, PRIMARY KEY (a, b));\n'
                                    'CREATE TABLE child (a INT, b INT, FOREIGN KEY (a, b) REFERENCES parent(a, b));\n'
                                    'ALTER TABLE parent DROP COLUMN b CASCADE;\n')
        self.assertEqual(links, set())
        self.assertEqual(tables['parent']['a']['key'], '')
        for col in tables['child'].values():
            self.assertEqual(col['key'], '')
            self.assertIsNone(col['constraint'])
        self.assertIn('composite foreign key', stderr.getvalue())

    def test_malformed_table_name_does_not_drop_a_matching_prefix(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            tables, _ = extract('CREATE TABLE a (id INT);\nDROP TABLE a-b;\n')
        self.assertEqual(set(tables), {'a'})
        self.assertIn('unsupported table statement', stderr.getvalue())

    def test_ddl_words_in_a_quoted_name_do_not_create_extra_tables(self):
        tables, _ = extract('CREATE TABLE "CREATE TABLE ghost (id INT)" (id INT);\n')
        self.assertEqual(set(tables), {'"CREATE TABLE ghost (id INT)"'})

    def test_generated_operation_sequences_match_sqlite(self):
        # Each stream independently exercises creates, retries, mutations,
        # drops and recreates on like-named objects in different databases.
        for seed in range(16):
            rng = random.Random(seed)
            with self.subTest(seed=seed), contextlib.closing(sqlite3.connect(":memory:")) as db:
                for ns in ('west', 'east'):
                    db.execute(f"ATTACH DATABASE ':memory:' AS {ns}")
                state, statements = {}, []
                for step in range(30):
                    name = rng.choice(('west.records', 'east.records', 'west.events', 'east.events'))
                    if name not in state:
                        sql = f"CREATE TABLE {name} (id INT);"
                        state[name] = ['id']
                    else:
                        action = rng.choice(('add', 'drop_column', 'drop_table', 'retry'))
                        if action == 'drop_table':
                            sql = f"DROP TABLE {name};"
                            del state[name]
                        elif action == 'drop_column' and len(state[name]) > 1:
                            col = rng.choice(state[name][1:])
                            sql = f"ALTER TABLE {name} DROP COLUMN {col};"
                            state[name].remove(col)
                        elif action == 'retry':
                            sql = f"CREATE TABLE IF NOT EXISTS {name} (replacement INT);"
                        else:
                            col = f'field_{step}'
                            sql = f"ALTER TABLE {name} ADD COLUMN {col} TEXT;"
                            state[name].append(col)
                    db.execute(sql)
                    statements.append(sql)
                expected = {}
                for ns in ('west', 'east'):
                    for (table,) in db.execute(f"SELECT name FROM {ns}.sqlite_schema WHERE type='table'"):
                        expected[f'{ns}.{table}'] = {row[1] for row in db.execute(f"PRAGMA {ns}.table_info({table})")}
                tables, _ = extract('\n'.join(statements))
                self.assertEqual({name: set(cols) for name, cols in tables.items()}, expected)

    def test_inventory_schema_merge_render_and_gate_agree(self):
        ddl = ('CREATE TABLE "billing" . "accounts" (id INT PRIMARY KEY, balance INT);\n'
               'CREATE TABLE [shipping].[accounts] (id INT PRIMARY KEY, address TEXT);\n'
               'CREATE TABLE "literal.name" (id INT);\n'
               'CREATE TABLE billing.\n  invoices (id INT);\n')
        with fixture.tmpdir() as tmp:
            root = Path(tmp) / 'app'
            root.mkdir()
            fixture.git(root, 'init', '-q', '-b', 'main')
            fixture.write(root / 'schema.sql', ddl)
            fixture.git(root, 'add', '.')
            fixture.git(root, 'commit', '-qm', 'Define storage')
            before = fixture.git(root, 'status', '--porcelain')
            sha = fixture.git(root, 'rev-parse', 'HEAD')
            repo = Repo(root, sha)
            items, _, _ = inventory.scan(repo)
            entities, relations = schema.extract(repo)
            for entity in entities:
                entity.update(label=entity['name'], description='Recorded table.', tags=['C-001'])
            data = ledger.empty()
            data['meta'] = {'repo': str(root), 'revision': sha, 'lang': 'en', 'mode': 'system',
                            'scope': 'Storage', 'documents': ['database'],
                            'not_applicable': {d: 'Not requested' for d in ledger.DOCS if d != 'database'}}
            data['sources'] = [{'id': 'S-001', 'kind': 'migration', 'ref': 'schema.sql:1-5', 'quote': ddl.strip()}]
            data['claims'] = [{'id': 'C-001', 'doc': 'database', 'grade': 'implemented',
                              'statement': 'The schema defines the recorded tables.', 'sources': ['S-001']}]
            data.update(inventory=items, entities=entities, relations=relations)
            fragment = Path(tmp) / 'fragment.json'
            fixture.write(fragment, data)
            out = Path(tmp) / 'out'
            with contextlib.redirect_stdout(io.StringIO()):
                ledger.merge(out / 'ledger.json', [fragment])
                ledger.render(out)
            self.assertEqual(ledger.check(out)[0], [])
            # This is the pre-print gate, not a claim that real PDFs were made.
            self.assertEqual(fixture.git(root, 'status', '--porcelain'), before)
            text = (out / 'spec/database.md').read_text()
            for entity in entities:
                self.assertIn(entity['name'], text)
            self.assertIsNotNone(model.located(repo, 'schema.sql:2', 'billing.accounts'))
            self.assertIsNotNone(model.located(repo, 'schema.sql:3', 'literal.name'))


if __name__ == '__main__':
    unittest.main()
