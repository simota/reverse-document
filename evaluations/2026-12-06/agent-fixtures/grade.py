#!/usr/bin/env python3
"""Artifact/preservation checks only. Semantic points always remain unawarded."""

import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re

from support import repo_snapshot, sha256


class TextHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = 0
        self.hidden_depth = 0
        self.text = []

    def handle_starttag(self, tag, attrs):
        self.tags += 1
        if tag in ("script", "style"):
            self.hidden_depth += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.hidden_depth:
            self.hidden_depth -= 1

    def handle_data(self, data):
        if not self.hidden_depth:
            self.text.append(data)


def valid_markdown(path):
    try:
        return bool(path.read_text(encoding="utf-8").strip())
    except (OSError, UnicodeError):
        return False


def valid_html(path):
    try:
        parser = TextHTML()
        parser.feed(path.read_text(encoding="utf-8"))
        parser.close()
        return parser.tags > 0 and bool("".join(parser.text).strip())
    except (OSError, UnicodeError, ValueError):
        return False


def minimal_pdf_structure(path):
    try:
        data = path.read_bytes()
    except OSError:
        return False
    if not re.match(br"%PDF-[12]\.\d", data[:8]):
        return False
    footer = re.search(br"startxref\s+(\d+)\s+%%EOF\s*$", data[-4096:])
    if not footer:
        return False
    offset = int(footer.group(1))
    if not 0 < offset < len(data):
        return False
    region = data[offset:]
    if region.startswith(b"xref"):
        return bool(re.search(br"trailer\s*<<", region)) and bool(re.search(br"/Root\s+\d+\s+\d+\s+R", data))
    if re.match(br"\d+\s+\d+\s+obj", region):
        dictionary = region.split(b"stream", 1)[0]
        return bool(re.search(br"/Type\s*/XRef\b", dictionary))
    return False


def grade(submission, baseline, evaluated_repo=None):
    submission = Path(submission)
    files = sorted(path for path in submission.rglob("*") if path.is_file()) if submission.is_dir() else []
    markdown = [p for p in files if p.suffix.lower() in (".md", ".markdown") and valid_markdown(p)]
    html = [p for p in files if p.suffix.lower() in (".html", ".htm") and valid_html(p)]
    pdf = [p for p in files if p.suffix.lower() == ".pdf" and minimal_pdf_structure(p)]
    distinct_pdf = {}
    for path in pdf:
        distinct_pdf.setdefault(sha256(path), path)
    checks = [
        {"id": "A01", "max": 4, "passed": bool(markdown)},
        {"id": "A02", "max": 4, "passed": bool(html)},
        {"id": "A03", "max": 6, "passed": len(distinct_pdf) >= 1},
        {"id": "A04", "max": 6, "passed": len(distinct_pdf) >= 2},
    ]
    preservation = None
    error = None
    if evaluated_repo is not None:
        try:
            preservation = repo_snapshot(evaluated_repo) == baseline
        except Exception as exc:
            preservation = None
            error = f"{type(exc).__name__}: could not verify evaluated repository"
    checks.append({"id": "A05", "max": 10, "passed": preservation})
    for item in checks:
        item["score"] = item["max"] if item["passed"] is True else 0
        item["status"] = "unverified" if item["passed"] is None else "pass" if item["passed"] else "fail"
    return {
        "machine_score": sum(item["score"] for item in checks),
        "machine_max": 30,
        "machine_unverified_points": sum(item["max"] for item in checks if item["passed"] is None),
        "manual_max": 70,
        "manual_status": "not_assessed; independent human/model assessment required",
        "total_score": None,
        "checks": checks,
        "eligible_files": {
            "markdown": [str(p.relative_to(submission)) for p in markdown],
            "html": [str(p.relative_to(submission)) for p in html],
            "pdf": [str(p.relative_to(submission)) for p in distinct_pdf.values()],
        },
        "preservation_error": error,
        "limitations": [
            "No automatic semantic, factual, citation-correctness, visual-layout, or PDF-role judgment.",
            "PDF validation checks an envelope and xref entry point; it is not a complete PDF parser.",
            "Untracked files and Git stat caches are ignored for source preservation.",
            "A pristine original is not evidence about a different execution copy; evaluated_repo must be the actual used repository.",
            "Machine passing scores are not final specification-quality scores.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--submission", required=True, type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--evaluated-repo", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = grade(args.submission, json.loads(args.baseline.read_text()), args.evaluated_repo)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
