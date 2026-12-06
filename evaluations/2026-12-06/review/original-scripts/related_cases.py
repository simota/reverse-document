#!/usr/bin/env python3
"""Additional cases restricted to the same quoted-parenthesis lexing cause."""
from pathlib import Path
import review_cases

review_cases.HERE = Path(__file__).resolve().parent / "related"
review_cases.HERE.mkdir(exist_ok=True)
review_cases.CASES = {
    "quoted-local-column": 'CREATE TABLE parent (id INTEGER PRIMARY KEY);\nCREATE TABLE child ("ref)name" INTEGER, FOREIGN KEY ("ref)name") REFERENCES parent(id));\n',
    "quoted-constraint-name": 'CREATE TABLE parent (id INTEGER PRIMARY KEY);\nCREATE TABLE child (ref INTEGER, CONSTRAINT "fk(legacy)" FOREIGN KEY (ref) REFERENCES parent(id));\n',
}
review_cases.main()
