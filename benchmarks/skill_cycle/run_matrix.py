#!/usr/bin/env python3
"""Run the preregistered deterministic A/B helper matrix (not LLM trials)."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import statistics
import subprocess
import sys
import time

from score import calibration, score

HERE = Path(__file__).resolve().parent


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists():
        raise SystemExit("--out must be new; prior trials must be preserved")
    out.mkdir(parents=True)
    packages = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    before = {condition: hashes(root) for condition, root in packages.items()}
    tasks = json.loads((HERE / "development-tasks.json").read_text(encoding="utf-8"))
    oracle = json.loads((HERE / "development-oracle.json").read_text(encoding="utf-8"))
    calibrated = {key: calibration(value) for key, value in oracle.items()}
    order = [(task["id"], condition, repetition) for task in tasks for condition in packages for repetition in range(1, 4)]
    random.Random(20261206).shuffle(order)
    plan = {"seed": 20261206, "repetitions": 3, "order": order, "packages": before,
            "task_sha256": hashlib.sha256((HERE / "development-tasks.json").read_bytes()).hexdigest(),
            "oracle_sha256": hashlib.sha256((HERE / "development-oracle.json").read_bytes()).hexdigest(),
            "scorer_sha256": hashlib.sha256((HERE / "score.py").read_bytes()).hexdigest(),
            "calibration": calibrated, "python": sys.version,
            "scope": "Deterministic SQL mapping helpers only; C and LLM evaluation are not run."}
    (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    records = []
    for index, (task_id, condition, repetition) in enumerate(order, 1):
        task = next(t for t in tasks if t["id"] == task_id)
        task_path = out / f"task-{index:03d}.json"
        task_path.write_text(json.dumps(task, ensure_ascii=False) + "\n", encoding="utf-8")
        command = [sys.executable, "-I", str(HERE / "run_case.py"), "--skill", str(packages[condition]),
                   "--task", str(task_path), "--work", str(out / f"run-{index:03d}")]
        started = time.perf_counter()
        try:
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=60)
            artifact = json.loads(result.stdout) if result.returncode == 0 else {}
            record = {"index": index, "task": task_id, "condition": condition, "repetition": repetition,
                      "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
                      "seconds": time.perf_counter() - started, "artifact": artifact, "command": command}
        except subprocess.TimeoutExpired as exc:
            artifact = {}
            record = {"index": index, "task": task_id, "condition": condition, "repetition": repetition,
                      "timeout_seconds": 60, "seconds": time.perf_counter() - started, "command": command,
                      "stdout": (exc.stdout or b"").decode("utf-8", "replace"),
                      "stderr": (exc.stderr or b"").decode("utf-8", "replace")}
        record["grading"] = score(artifact, oracle[task_id])
        records.append(record)
        with (out / "records.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(json.dumps({key: record[key] for key in ("index", "task", "condition", "repetition", "seconds", "grading")}), flush=True)
    after = {condition: hashes(root) for condition, root in packages.items()}
    summary = {"packages_unchanged": before == after, "tasks": {}, "conditions": {}}
    for task in tasks:
        summary["tasks"][task["id"]] = {}
        for condition in packages:
            rows = [r for r in records if r["task"] == task["id"] and r["condition"] == condition]
            scores = [r["grading"]["score"] for r in rows]
            seconds = [r["seconds"] for r in rows]
            summary["tasks"][task["id"]][condition] = {
                "scores": scores, "median_score": statistics.median(scores),
                "seconds": seconds, "median_seconds": statistics.median(seconds),
                "min_seconds": min(seconds), "max_seconds": max(seconds)}
    for condition in packages:
        summary["conditions"][condition] = {
            "mean_task_median_score": statistics.mean(summary["tasks"][t["id"]][condition]["median_score"] for t in tasks)}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if before != after:
        raise SystemExit("Package changed during measurement; results invalid")


if __name__ == "__main__":
    main()
