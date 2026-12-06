#!/usr/bin/env python3
"""Generate the fixed order for the blocked model study; never call a model.

The isolated runner, model binding and independent grader runtime binding
are still required. Sealed fixture and text-variant preparation is not
execution. Run without arguments for the 126 planned records.
"""
import hashlib
import json
from pathlib import Path
import random
import sys


def main():
    source = Path(__file__).with_name("agent_tasks.json")
    tasks = json.loads(source.read_text(encoding="utf-8"))
    rows = []
    for family in ("selection", "execution"):
        for task in tasks[family]:
            for variant in ("A", "B", "C"):
                for repeat in range(1, 4):
                    rows.append({"family": family, "task": task["id"], "condition": variant,
                                 "repeat": repeat, "status": "not_run"})
    for task in tasks["text_ablation_tasks"]:
        for variant in ("full", "judgments_only", "no_body"):
            for repeat in range(1, 4):
                rows.append({"family": "text", "task": task, "condition": variant,
                             "repeat": repeat, "status": "not_run"})
    random.Random(20261206).shuffle(rows)
    if len(rows) != 126:
        raise SystemExit("protocol mismatch")
    record = {"seed": 20261206, "task_file_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "trial_count": len(rows), "model_trials_executed": 0,
              "separate_grader_calibration_sessions": 2, "trials": rows,
              "blocking_requirements": ["authenticated and working model runtime", "effective filesystem isolation",
                                        "independent grader runtime binding and remaining output-form validation",
                                        "common model/settings/tool/host-skill binding"],
              "prepared_assets": ["sealed four-fixture bundle with machine-check calibration",
                                  "three frozen body variants with identical shared assets",
                                  "two independent graders calibrated on eight anonymous fixture documents"]}
    json.dump(record, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
