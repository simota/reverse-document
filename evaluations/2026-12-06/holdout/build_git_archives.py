#!/usr/bin/env python3
"""Package preserved evaluation bytes as Git-trackable archives, without review."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive(destination, files):
    destination.parent.mkdir(parents=True, exist_ok=True)
    assert len(files) == len({name for name, _ in files})
    with destination.open("xb") as stream:
        with gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as package:
                for name, source in sorted(files):
                    if source.is_symlink() or not source.is_file():
                        raise ValueError(f"Expected regular file: {source}")
                    data = source.read_bytes()
                    metadata = tarfile.TarInfo(name)
                    metadata.size, metadata.mode = len(data), source.stat().st_mode & 0o777
                    metadata.mtime = source.stat().st_mtime_ns // 1_000_000_000
                    metadata.pax_headers = {"codex.mtime_ns": str(source.stat().st_mtime_ns)}
                    metadata.uid, metadata.gid = 0, 0
                    metadata.uname = metadata.gname = ""
                    package.addfile(metadata, io.BytesIO(data))
    return {"filename": destination.name, "sha256": sha(destination),
            "bytes": destination.stat().st_size, "member_count": len(files)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", default=str(Path(__file__).resolve().parent))
    parser.add_argument("--packages-dir", required=True)
    args = parser.parse_args()
    root, packages = Path(args.source_root).resolve(), Path(args.packages_dir).resolve()
    assets = root / "replay-assets"
    assets.mkdir(exist_ok=False)
    run = root / "runs/anonymous-eval-20261206"
    seal = json.loads((root / "FREEZE.json").read_text())
    for name, expected in seal["files_sha256"].items():
        assert sha(root / name) == expected, name
    archives = []
    input_files = [(p.relative_to(root).as_posix(), p) for p in sorted((root / "cases").rglob("*")) if p.is_file()]
    item = archive(assets / "input-repositories.tar.gz", input_files)
    item["purpose"] = "12 original Git input histories, fixed commits, dirty/untracked worktree state and public requests"
    archives.append(item)
    package_files = [("packages/" + name + "/" + p.relative_to(packages / name).as_posix(), p)
                     for name in ("P17", "P42") for p in sorted((packages / name).rglob("*")) if p.is_file()]
    item = archive(assets / "frozen-packages.tar.gz", package_files)
    item["purpose"] = "Opaque byte-preserved P17/B and P42/A packages; source content was not reviewed"
    archives.append(item)
    evidence_files = []
    for p in sorted(run.rglob("*")):
        if not p.is_file():
            continue
        relative = p.relative_to(run)
        if len(relative.parts) >= 3 and relative.parts[0] == "trials" and relative.parts[2] == "input":
            continue
        if p.name in ("stdout.txt", "stderr.txt"):
            continue
        evidence_files.append(("evidence/anonymous-eval-20261206/" + relative.as_posix(), p))
    item = archive(assets / "execution-evidence.tar.gz", evidence_files)
    item["purpose"] = "All 72 raw outputs, stdout/stderr bytes, observations, hashes, records, schedule, v1/v2 grades and correction provenance"
    archives.append(item)
    evaluator_names = set(seal["files_sha256"]) | {
        "FREEZE.json", "scorer_v2.py", "calibrate_v2.py", "evaluate_anonymous.py", "rescore_saved_v2.py",
        "private/golden_observations.json", "condition_mapping.json",
    }
    evaluator_names.update(p.relative_to(root).as_posix() for p in (root / "private/sqlite_pragmas").glob("*.json"))
    item = archive(assets / "evaluator-and-provenance.tar.gz", [("evaluation/" + name, root / name) for name in sorted(evaluator_names)])
    item["purpose"] = "Frozen original evaluator, expected facts, SQLite PRAGMA truth, controls, v2 fix and original absolute-path runners with hashes"
    archives.append(item)
    manifest = {"format_version": 1, "archives": archives,
                "excluded_derivable_items": ["72 copied trial input Git repos (12 originals preserved)",
                                               "stdout.txt/stderr.txt renderings (exact binary logs preserved)",
                                               "Evaluator scratch __pycache__ files; package caches present in the original observed package manifests are preserved"],
                "original_runner_sha256": sha(root / "evaluate_anonymous.py"),
                "original_v1_scorer_sha256": sha(root / "score.py"),
                "approved_v2_scorer_sha256": sha(root / "scorer_v2.py")}
    (assets / "ARCHIVES.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
