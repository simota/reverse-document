#!/usr/bin/env python3
"""Rerun exactly the saved review inputs after the candidate's lexer fix."""
import json
from pathlib import Path
import review_cases

root = Path(__file__).resolve().parent
previous = json.loads((root / "results.json").read_text())["results"]
previous += json.loads((root / "related/results.json").read_text())["results"]
review_cases.CASES = {entry["name"]: entry["ddl"] for entry in previous}
review_cases.HERE = root / "fixed"
review_cases.HERE.mkdir(exist_ok=True)
review_cases.main()
