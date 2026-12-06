#!/usr/bin/env python3
"""Record a content-safe readiness summary and hashes for the saved assets."""

import hashlib
import json
from pathlib import Path

from fixture_sources import FIXTURES, PUBLIC_REQUESTS
from support import git, sha256, write_json, write_text


def main():
    root = Path(__file__).resolve().parent
    report = json.loads((root / "grading" / "calibration-report.json").read_text())
    archive_manifest = json.loads((root / "grading" / "bundle-manifest.json").read_text())
    pdf_report_path = root / "grading" / "reference-pdf-parse-check.json"
    pdf_report = json.loads(pdf_report_path.read_text()) if pdf_report_path.exists() else None
    request_digest = hashlib.sha256(json.dumps(PUBLIC_REQUESTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    write_json(root / "grading" / "public-request-provenance.json", {
        "source": "/workspace/scratch/1071e9682435/reverse-document/benchmarks/skill_cycle/agent_tasks.json",
        "selected_ids": list(FIXTURES),
        "fields_used": ["request"],
        "public_requests_canonical_sha256": request_digest,
        "excluded_inputs": "selection/text tasks, fixture hints, candidate skill/code, previous holdout, improvement conversation, protocol.md",
    })
    ready = {
        "fixture_count": len(FIXTURES),
        "archive_count": len(archive_manifest),
        "git_commit_count": sum(int(git(root / "bundles" / case_id / "repo", "rev-list", "--count", "HEAD")) for case_id in FIXTURES),
        "fixed_fact_list_count": 4,
        "rubric_count": 4,
        "unit_test_runs": report["runtime"]["unit_run_count"],
        "unit_test_count": report["runtime"]["unit_test_count"],
        "runtime_probe_count": report["runtime"]["probe_count"],
        "runtime_calibration": report["runtime"]["status"],
        "machine_calibration_cases": report["machine"]["case_count"],
        "machine_calibration_passed": report["machine"]["passed"],
        "machine_points": 30,
        "manual_points": 70,
        "semantic_calibration": report["semantic"]["status"],
        "pdf_text_extraction_checks": len(pdf_report["checks"]) if pdf_report else 0,
        "pdf_text_extraction_passed": pdf_report["all_passed"] if pdf_report else None,
        "independent_agent_executions": 0,
        "network_auth_changes": 0,
        "total_score": None,
        "archive_sha256": {case_id: item["sha256"] for case_id, item in archive_manifest.items()},
        "reproduction_commands": ["python build.py", "python validate.py", "python validate_reference_pdfs.py", "python seal.py", "sha256sum -c SHA256SUMS"],
    }
    write_json(root / "READY.json", ready)
    files = [p for p in root.iterdir() if p.is_file() and (p.suffix == ".py" or p.name in ("README.md", "READY.json", ".gitignore"))]
    for name in ("archives", "grading"):
        files.extend(p for p in (root / name).rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    write_text(root / "SHA256SUMS", "".join(f"{sha256(path)}  {path.relative_to(root).as_posix()}\n" for path in sorted(files)))
    print(json.dumps({"fixture_count": ready["fixture_count"], "git_commit_count": ready["git_commit_count"], "unit_test_count": ready["unit_test_count"], "runtime_probe_count": ready["runtime_probe_count"], "machine_calibration_cases": ready["machine_calibration_cases"], "semantic_calibration": ready["semantic_calibration"], "saved_asset_count": len(files), "sha256sums_sha256": sha256(root / "SHA256SUMS"), "archive_sha256": ready["archive_sha256"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
