#!/usr/bin/env python3
"""Prepare, but do not execute or install, the registered body-ablation variants."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    source, out = args.skill.resolve(), args.out.resolve()
    if out.exists() or out.is_relative_to(source) or source.is_relative_to(out):
        raise SystemExit("--out must be new and separate from the skill")
    original = (source / "SKILL.md").read_text(encoding="utf-8")
    if not original.startswith("---\n") or "\n---\n" not in original[4:]:
        raise SystemExit("expected YAML frontmatter")
    boundary = original.index("\n---\n", 4) + len("\n---\n")
    metadata = original[:boundary]
    short = Path(__file__).with_name("judgments-body.md").read_text(encoding="utf-8")
    common_entry = ("The assigned skill directory contains scripts/. Each command prints its interface with --help: "
                    "inventory.py, schema.py, apispec.py, evidence.py, ledger.py, brand.py, compare.py, pdf.py. "
                    "Run commands by their absolute paths. This entry description is identical in all text conditions.\n")
    out.mkdir(parents=True)
    (out / "common-entry.txt").write_text(common_entry, encoding="utf-8")
    bodies = {"full": original, "judgments_only": metadata + "\n" + short, "no_body": metadata}
    result = {"study_status": "prepared; no model trials executed", "common_entry_sha256": digest(out / "common-entry.txt"),
              "variants": {}}
    for label, text in bodies.items():
        target = out / label / "reverse-document"
        shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (target / "SKILL.md").write_text(text, encoding="utf-8")
        shared = {p.relative_to(target).as_posix(): digest(p) for p in sorted(target.rglob("*"))
                  if p.is_file() and p.name != "SKILL.md"}
        result["variants"][label] = {"skill_md_bytes": len(text.encode("utf-8")),
                                      "skill_md_sha256": digest(target / "SKILL.md"), "shared_assets": shared}
    if len({json.dumps(v["shared_assets"], sort_keys=True) for v in result["variants"].values()}) != 1:
        raise SystemExit("shared asset mismatch")
    (out / "manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["study_status"], "variants": {
        key: {k: v for k, v in value.items() if k != "shared_assets"} for key, value in result["variants"].items()}}, indent=2))


if __name__ == "__main__":
    main()
