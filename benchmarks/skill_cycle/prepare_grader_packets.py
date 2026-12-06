#!/usr/bin/env python3
"""Prepare anonymous fixture documents for independent grader calibration."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import shutil
import tarfile


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    source, out = args.assets.resolve(), args.out.resolve()
    if out.exists() or out.is_relative_to(source) or source.is_relative_to(out):
        raise SystemExit("--out must be new and separate")
    out.mkdir(parents=True)
    samples = [(case, label) for case in ("E01", "E02", "E03", "E04")
               for label in ("known-correct", "known-wrong-semantics")]
    random.Random(2026120601).shuffle(samples)
    mapping = {f"R{index:03d}": {"case": case, "source_label": label}
               for index, (case, label) in enumerate(samples, 1)}
    manifest = {"scope": "grader calibration only; no skill executors",
                "mapping": mapping, "readers": {}}
    for reader, seed in (("reader-one", 2026120602), ("reader-two", 2026120603)):
        target = out / reader
        target.mkdir()
        for case in ("E01", "E02", "E03", "E04"):
            input_dir = target / "inputs" / case
            input_dir.mkdir(parents=True)
            with tarfile.open(source / "archives" / f"{case}.tar.gz", "r:gz") as archive:
                for member in archive.getmembers():
                    if not (input_dir / member.name).resolve().is_relative_to(input_dir):
                        raise ValueError("archive path escapes packet")
                    if member.issym() or member.islnk():
                        raise ValueError("unexpected archive link")
                archive.extractall(input_dir, filter="data")
            shutil.copyfile(source / "grading" / case / "facts.json", input_dir / "facts.json")
            rubric = json.loads((source / "grading" / case / "rubric.json").read_text())
            rubric.pop("manual_calibration_status", None)
            (input_dir / "rubric.json").write_text(json.dumps(rubric, ensure_ascii=False, indent=2) + "\n")
        rows = []
        for sample, identity in mapping.items():
            submission = target / "submissions" / sample
            shutil.copytree(source / "grading" / identity["case"] / identity["source_label"], submission)
            rows.append({"id": sample, "requirements": f"inputs/{identity['case']}/request.md",
                         "input_root": f"inputs/{identity['case']}", "submission": f"submissions/{sample}"})
        random.Random(seed).shuffle(rows)
        (target / "order.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
        manifest["readers"][reader] = {"seed": seed, "order": [row["id"] for row in rows],
                                      "files": {p.relative_to(target).as_posix(): sha(p)
                                                for p in sorted(target.rglob("*")) if p.is_file()}}
    (out / "manager-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"packets": 2, "documents_per_packet": 8,
                      "manager_manifest_sha256": sha(out / "manager-manifest.json")}))


if __name__ == "__main__":
    main()
