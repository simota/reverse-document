#!/usr/bin/env python3
"""Optional independent PDF text extraction check; requires pdftotext on PATH."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from build import SUMMARIES
from support import write_json


def compact(text):
    # The reference writer emits standalone page-number footers. They can occur
    # between two pieces of a paragraph when extraction crosses a page boundary.
    without_footers = re.sub(r"(?m)^\s*\d+\s*/\s*\d+\s*$", "", text)
    return "".join(without_footers.split())


def main():
    root = Path(__file__).resolve().parent
    tool = shutil.which("pdftotext")
    if not tool:
        raise SystemExit("optional pdftotext executable is not available")
    results = []
    for case_id in ("E01", "E02", "E03", "E04"):
        facts = json.loads((root / "grading" / case_id / "facts.json").read_text())["facts"]
        for filename in ("specification.pdf", "summary-slides.pdf"):
            path = root / "grading" / case_id / "known-correct" / filename
            process = subprocess.run([tool, "-enc", "UTF-8", str(path), "-"], capture_output=True, text=True, check=False)
            expected = [item["statement"] for item in facts] if filename == "specification.pdf" else SUMMARIES[case_id].splitlines()
            matched = sum(compact(item) in compact(process.stdout) for item in expected)
            results.append({"fixture": case_id, "file": filename, "exit_code": process.returncode, "expected_text_segments": len(expected), "matched_text_segments": matched, "passed": process.returncode == 0 and matched == len(expected), "stderr": process.stderr})
    report = {
        "tool": tool,
        "checks": results,
        "all_passed": all(item["passed"] for item in results),
        "visual_rendering_assessed": False,
        "independent_semantic_judgment_assessed": False,
        "scope": "Independent parser recovered fixed reference statements. This checks PDF text encoding/extraction, not truth, document completeness, page layout, or arbitrary candidate outputs.",
    }
    write_json(root / "grading" / "reference-pdf-parse-check.json", report)
    print(json.dumps({"pdfs_checked": len(results), "all_passed": report["all_passed"], "segments_matched": sum(x["matched_text_segments"] for x in results), "segments_expected": sum(x["expected_text_segments"] for x in results)}, indent=2))
    if not report["all_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
