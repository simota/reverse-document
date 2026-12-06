#!/usr/bin/env python3
"""Portable replay utility, created AFTER the original evaluation; stdlib only.

This is not evaluate_anonymous.py and was not used to collect the original 72
measurements. It never changes frozen scoring assets or historic result files.
"""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import random
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import time


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def tree_hash(path):
    entries = []
    for item in sorted(path.rglob("*")):
        if item.is_symlink():
            content, kind = os.fsencode(os.readlink(item)), "symlink"
        elif item.is_file():
            content, kind = item.read_bytes(), "file"
        else:
            continue
        entries.append({"path": item.relative_to(path).as_posix(), "kind": kind,
                        "mode": item.lstat().st_mode & 0o777, "bytes": len(content),
                        "sha256": hashlib.sha256(content).hexdigest()})
    return {"sha256": hashlib.sha256(canonical(entries)).hexdigest(), "file_count": len(entries), "entries": entries}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stats(values):
    if not values:
        return {"count": 0, "median": None, "min": None, "max": None}
    return {"count": len(values), "median": statistics.median(values), "min": min(values), "max": max(values)}


def materialize(args):
    assets, workspace = Path(args.assets_dir).resolve(), Path(args.workspace).resolve()
    manifest = json.loads((assets / "ARCHIVES.json").read_text(encoding="utf-8"))
    workspace.mkdir(parents=True, exist_ok=False)
    for entry in manifest["archives"]:
        archive_path = assets / entry["filename"]
        if sha(archive_path) != entry["sha256"]:
            raise ValueError(f"Archive hash mismatch: {entry['filename']}")
        with tarfile.open(archive_path, "r:gz") as archive:
            for member in archive.getmembers():
                parts = PurePosixPath(member.name)
                if parts.is_absolute() or ".." in parts.parts or not (member.isfile() or member.isdir()):
                    raise ValueError(f"Unsafe or unsupported archive member: {member.name}")
                target = workspace.joinpath(*parts.parts)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    raise ValueError(f"Archives overlap at {member.name}")
                with archive.extractfile(member) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
                target.chmod(member.mode & 0o777)
                if "codex.mtime_ns" in member.pax_headers:
                    timestamp = int(member.pax_headers["codex.mtime_ns"])
                    os.utime(target, ns=(timestamp, timestamp))
    dump(workspace / "materialized_assets.json", manifest)
    print(json.dumps({"workspace": str(workspace), "archives": len(manifest["archives"]), "candidate_processes": 0}))


def verify_workspace(workspace):
    evaluator = workspace / "evaluation"
    seal = json.loads((evaluator / "FREEZE.json").read_text(encoding="utf-8"))
    for name, expected in seal["files_sha256"].items():
        assert sha(evaluator / name) == expected, f"Frozen evaluator asset differs: {name}"
    history = workspace / "evidence/anonymous-eval-20261206"
    for name, expected in json.loads((history / "v1/V1_HASHES.json").read_text()).items():
        assert sha(history / "v1" / name) == expected, f"Historic v1 asset differs: {name}"
    for name, expected in json.loads((history / "v2/V2_HASHES.json").read_text()).items():
        path = evaluator / name if name in ("scorer_v2.py", "rescore_saved_v2.py") else history / "v2" / name
        assert sha(path) == expected, f"Historic v2 asset differs: {name}"
    baseline = json.loads((evaluator / "private/baseline_snapshots.json").read_text())["cases"]
    snapshot = load_module("portable_snapshot", evaluator / "snapshot_repo.py").snapshot
    manifest = json.loads((evaluator / "manifest.json").read_text())
    for case in manifest["cases"]:
        assert snapshot(workspace / "cases" / case["case_id"] / "repo") == baseline[case["case_id"]], case["case_id"]
    package_baselines = json.loads((history / "packages.before.json").read_text())
    for name, expected in package_baselines.items():
        assert tree_hash(workspace / "packages" / name) == expected, name
    return {"frozen_evaluator_verified": True, "v1_verified": True, "v2_verified": True,
            "input_repositories_verified": len(baseline), "packages_verified": len(package_baselines),
            "candidate_processes": 0}


def run(args):
    workspace, output = Path(args.workspace).resolve(), Path(args.out).resolve()
    verify_workspace(workspace)
    packages = Path(args.packages_dir).resolve() if args.packages_dir else workspace / "packages"
    if any(output.is_relative_to(p) for p in (workspace / "cases", packages, workspace / "evaluation", workspace / "evidence")):
        raise ValueError("New run output must be separate from frozen input, packages, evaluator and history")
    evaluator = workspace / "evaluation"
    snapshot = load_module("portable_run_snapshot", evaluator / "snapshot_repo.py").snapshot
    manifest = json.loads((evaluator / "manifest.json").read_text())
    cases = {case["case_id"]: case for case in manifest["cases"]}
    package_baselines = json.loads((workspace / "evidence/anonymous-eval-20261206/packages.before.json").read_text())
    for name, expected in package_baselines.items():
        assert tree_hash(packages / name) == expected, f"Not the frozen package: {name}"
    output.mkdir(parents=True, exist_ok=False)
    schedule = [{"case_id": cid, "package": name, "repetition": repetition}
                for cid in sorted(cases) for name in ("P17", "P42") for repetition in (1, 2, 3)]
    random.Random(20261206).shuffle(schedule)
    schedule = [{"trial_id": f"{index + 1:04d}", **item} for index, item in enumerate(schedule)]
    dump(output / "schedule.json", schedule)
    dump(output / "protocol.json", {"runner": "portable_replay.py (post-evaluation utility)",
                                     "runner_sha256": sha(Path(__file__)), "original_runner_used": False,
                                     "seed": 20261206, "timeout_seconds": 60, "planned_trials": 72,
                                     "workspace": str(workspace), "packages_dir": str(packages)})
    records = []
    grouped = {(name, repeat): ({"cases": {}}, {"cases": {}}) for name in ("P17", "P42") for repeat in (1, 2, 3)}
    for item in schedule:
        trial = output / "trials" / item["trial_id"]
        trial.mkdir(parents=True)
        input_dir, out_dir = trial / "input", trial / "output"
        shutil.copytree(workspace / "cases" / item["case_id"] / "repo", input_dir, symlinks=True)
        out_dir.mkdir()
        package = packages / item["package"]
        before = snapshot(input_dir)
        input_before, package_before = tree_hash(input_dir), tree_hash(package)
        result_file = out_dir / "fragment.json"
        argv = ["python3", "-I", str(package / "scripts/schema.py"), str(input_dir),
                "--rev", cases[item["case_id"]]["commit"], "--out", str(result_file)]
        started = time.perf_counter_ns()
        timed_out, infrastructure_failure = False, False
        try:
            process = subprocess.run(argv, cwd=out_dir, capture_output=True, timeout=60, check=False)
            returncode, stdout, stderr = process.returncode, process.stdout, process.stderr
        except subprocess.TimeoutExpired as error:
            returncode, stdout, stderr, timed_out = 124, error.stdout or b"", error.stderr or b"", True
        except OSError as error:
            returncode, stdout, stderr, infrastructure_failure = 127, b"", str(error).encode(), True
        duration = (time.perf_counter_ns() - started) / 1_000_000_000
        (trial / "stdout.bin").write_bytes(stdout)
        (trial / "stderr.bin").write_bytes(stderr)
        try:
            after = snapshot(input_dir)
        except Exception as error:
            after = {"snapshot_error": repr(error)}
        input_after, package_after = tree_hash(input_dir), tree_hash(package)
        observation = {"before": before, "after": after, "exit_code": returncode}
        dump(trial / "observation.json", observation)
        for label, value in (("input.before", input_before), ("input.after", input_after),
                             ("package.before", package_before), ("package.after", package_after)):
            dump(trial / f"{label}.hash.json", value)
        record = {**item, "argv": argv, "cwd": str(out_dir), "commit": cases[item["case_id"]]["commit"],
                  "returncode": returncode, "timed_out": timed_out, "infrastructure_failure": infrastructure_failure,
                  "duration_seconds": duration, "trial_dir": str(trial),
                  "stdout_sha256": hashlib.sha256(stdout).hexdigest(), "stderr_sha256": hashlib.sha256(stderr).hexdigest(),
                  "input_before_sha256": input_before["sha256"], "input_after_sha256": input_after["sha256"],
                  "package_before_sha256": package_before["sha256"], "package_after_sha256": package_after["sha256"],
                  "output_sha256": sha(result_file) if result_file.exists() else None}
        dump(trial / "record.json", record)
        records.append(record)
        dump(output / "records.json", records)
        try:
            result = json.loads(result_file.read_bytes())
        except (ValueError, OSError):
            result = {"error": "Missing or invalid JSON output; original logs retained."}
        outputs, observations = grouped[(item["package"], item["repetition"])]
        outputs["cases"][item["case_id"]], observations["cases"][item["case_id"]] = result, observation
        print(json.dumps({"completed": len(records), "planned": 72, "returncode": returncode}), flush=True)
    for (name, repeat), (outputs, observations) in grouped.items():
        dump(output / "scoring" / f"{name}_repeat_{repeat}.outputs.json", outputs)
        dump(output / "scoring" / f"{name}_repeat_{repeat}.observations.json", observations)
    print(json.dumps({"new_run": str(output), "trials": len(records), "scoring_performed": False}))


def score_saved(args):
    workspace, output = Path(args.workspace).resolve(), Path(args.out).resolve()
    verify_workspace(workspace)
    evidence = Path(args.evidence_dir).resolve() if args.evidence_dir else workspace / "evidence/anonymous-eval-20261206/v1"
    evaluator = workspace / "evaluation"
    scorer_path = evaluator / ("score.py" if args.version == "v1" else "scorer_v2.py")
    scorer = load_module("portable_score_" + args.version, scorer_path)
    output.mkdir(parents=True, exist_ok=False)
    records = json.loads((evidence / "records.json").read_text())
    grouped = {}
    for path in sorted((evidence / "scoring").glob("*.outputs.json")):
        match = re.fullmatch(r"(.+)_repeat_(\d+)\.outputs\.json", path.name)
        if not match:
            continue
        name, repeat = match.group(1), int(match.group(2))
        observations = json.loads(path.with_name(path.name.replace(".outputs.json", ".observations.json")).read_text())
        report = scorer.score(json.loads(path.read_text()), observations)
        report.update(scorer_version=args.version, scorer_sha256=sha(scorer_path))
        dump(output / "scoring" / path.name.replace(".outputs.json", ".report.json"), report)
        grouped.setdefault(name, {})[repeat] = report
    summary = {"scorer_version": args.version, "scorer_sha256": sha(scorer_path),
               "new_candidate_processes": 0, "source_evidence": str(evidence), "by_package": {}}
    for name, repeats in sorted(grouped.items()):
        values = [repeats[repeat]["met"] for repeat in sorted(repeats)]
        by_case = {}
        for case in next(iter(repeats.values()))["cases"]:
            cid = case["case_id"]
            scores = [int(next(item for item in repeats[repeat]["cases"] if item["case_id"] == cid)["meets_requirements"]) for repeat in sorted(repeats)]
            durations = [record["duration_seconds"] for record in records if record["package"] == name and record["case_id"] == cid]
            by_case[cid] = {"score_stats": stats(scores), "time_seconds": stats(durations)}
        summary["by_package"][name] = {"suite_scores_out_of_12": values, "suite_score_stats": stats(values),
                                       "time_seconds": stats([record["duration_seconds"] for record in records if record["package"] == name]),
                                       "by_case": by_case}
    dump(output / "summary.json", summary)
    print(json.dumps({"scorer_version": args.version, "new_candidate_processes": 0,
                      "scores": {name: value["suite_scores_out_of_12"] for name, value in summary["by_package"].items()}}, ensure_ascii=False))


def calibrate(args):
    workspace, output = Path(args.workspace).resolve(), Path(args.out).resolve()
    verify_workspace(workspace)
    output.mkdir(parents=True, exist_ok=False)
    evaluator = workspace / "evaluation"
    sys.path.insert(0, str(evaluator))
    import snapshot_repo
    original_snapshot = snapshot_repo.snapshot
    # Relocate the harness's repo lookup; preserve the historic manifest/code.
    snapshot_repo.snapshot = lambda repo: original_snapshot(workspace / "cases" / Path(repo).parent.name / "repo")
    original = load_module("portable_original_calibration", evaluator / "private/calibrate.py")
    original.dump = lambda path, value: dump(output / "v1" / Path(path).name, value)
    original.main()
    updated = load_module("portable_v2_calibration", evaluator / "calibrate_v2.py")
    updated.OUT = output / "v2"
    updated.OUT.mkdir()
    updated.main()
    snapshot_repo.snapshot = original_snapshot
    verify_workspace(workspace)
    print(json.dumps({"candidate_processes": 0, "v1_controls": 31, "v2_additional_suite_controls": 8,
                      "v2_identifier_unit_checks": 3, "output": str(output)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    unpack = commands.add_parser("materialize")
    unpack.add_argument("--assets-dir", default=str(Path(__file__).resolve().parent / "replay-assets"))
    unpack.add_argument("--workspace", required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--workspace", required=True)
    replay = commands.add_parser("run")
    replay.add_argument("--workspace", required=True)
    replay.add_argument("--packages-dir")
    replay.add_argument("--out", required=True)
    grading = commands.add_parser("score")
    grading.add_argument("--workspace", required=True)
    grading.add_argument("--evidence-dir")
    grading.add_argument("--version", choices=("v1", "v2"), required=True)
    grading.add_argument("--out", required=True)
    controls = commands.add_parser("calibrate")
    controls.add_argument("--workspace", required=True)
    controls.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "materialize":
        materialize(args)
    elif args.command == "verify":
        print(json.dumps(verify_workspace(Path(args.workspace).resolve()), ensure_ascii=False))
    elif args.command == "run":
        run(args)
    elif args.command == "score":
        score_saved(args)
    elif args.command == "calibrate":
        calibrate(args)


if __name__ == "__main__":
    main()
