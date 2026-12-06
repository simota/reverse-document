"""Reconstruct two rejected intermediate designs; never edit the package."""
import argparse
import json
import sys
from types import SimpleNamespace
from unittest import mock

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--scripts', required=True)
args = parser.parse_args()
sys.path.insert(0, args.scripts)
import inventory
import model
import sqlnames


class Files:
    def paths(self):
        return ['schema.sql']

    def read_many(self, paths):
        yield 'schema.sql', 'CREATE TABLE a.summary AS SELECT * FROM a.source;\n'


old_rules = [(kind, sqlnames.CREATE if pattern is sqlnames.CREATE_NAME else pattern, build, extensions)
             for kind, pattern, build, extensions in inventory.RULES]
with mock.patch.object(inventory, 'RULES', old_rules):
    old_inventory = inventory.scan(Files())[0]
new_inventory = inventory.scan(Files())[0]
repo = SimpleNamespace(revision='0' * 40, file=lambda _: '__tablename__ = "Orders"\n')
with mock.patch.object(model, 'Path', return_value=SimpleNamespace(suffix='.sql')):
    old_location = model.located(repo, 'models.py:1', 'Orders')
new_location = model.located(repo, 'models.py:1', 'Orders')
print(json.dumps({
    'method': 'Reconstructed intermediate design by two isolated dependency substitutions; '
              'not a preserved historical snapshot or adoption trial.',
    'cases': [
        {'case': 'inventory_create_as_select',
         'input': 'CREATE TABLE a.summary AS SELECT * FROM a.source;',
         'prior_design': {'items': old_inventory, 'passes_requirement': len(old_inventory) == 1},
         'current': {'items': new_inventory, 'passes_requirement': len(new_inventory) == 1}},
        {'case': 'non_sql_quoted_name',
         'input': 'models.py: __tablename__ = "Orders"',
         'prior_design': {'location_problem': old_location, 'passes_requirement': old_location is None},
         'current': {'location_problem': new_location, 'passes_requirement': new_location is None}}
    ]}, indent=2))
