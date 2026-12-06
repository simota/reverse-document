#!/usr/bin/env python3
"""Build four isolated request+repo bundles and separate evaluator materials."""

import copy
import html
import json
from pathlib import Path
import shutil
import sys

from fixture_sources import FIXTURES, PUBLIC_REQUESTS
from grading_sources import FACTS, MACHINE_RUBRIC, MANUAL_RUBRICS, WRONG_DOCUMENTS
from support import deterministic_archive, git, repo_snapshot, sha256, write_json, write_pdf, write_text


ROOT = Path(__file__).resolve().parent

SUMMARIES = {
    "E01": "注文受付の概要\n指定版: order-v1.0\n・新規注文は数量1〜8、在庫充足で受理。\n・成功201、同一request_idの再送200。\n・再送は他フィールドの検証前に元の注文を返す。\n・案の数量上限10・再送409と実装に差がある。\n・状態はインスタンス内。変更理由・運用保証は未確定。",
    "E02": "DB設計の概要\n指定版: db-v2.0\n・salesに3テーブル、auditに1テーブル。全19列。\n・sales.ordersとaudit.ordersは異なるテーブル。\n・sales内に2本の外部キー。audit.orders.order_idに外部キーはない。\n・request_keyは非NULLのみ一意。legacy_codesは削除済み。\n・z9の業務用途は不明。",
    "E03": "予約操作の変更概要\nbooking-v1.0 → booking-v2.0\n・受付範囲: 1〜30日 → 1〜14日。\n・日数エラー: 400 → 422。\n・reschedule: 変更可能 → 404/unknown_action。\n・cancel: 削除・204 → cancelled状態で保持・200。\n・get追加。取消済みの予約も取得できる。",
    "E04": "リトライ機能の引継ぎ概要\n指定版: delivery-v1.0\n・2xxは完了。429/5xxは10秒、20秒後の再試行を判断。\n・3回目以降の対象エラーは停止。Retry-Afterは未使用。\n・ローカル案の5回・Retry-After優先と実装は異なる。\n・外部原文と決定経緯は未確認。抜粋と原文を区別する。\n・配信先、停止後通知、重複対策の決定結果は不明。",
}


def make_documents(directory, markdown, summary):
    directory.mkdir(parents=True, exist_ok=True)
    write_text(directory / "specification.md", markdown)
    write_text(directory / "specification.html", "<!doctype html>\n<html lang=\"ja\"><head><meta charset=\"utf-8\"><title>Reference specification</title><style>body{max-width:76rem;margin:3rem auto;font-family:sans-serif;line-height:1.7}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style></head><body><article><pre>" + html.escape(markdown) + "</pre></article></body></html>\n")
    write_pdf(directory / "specification.pdf", markdown)
    write_pdf(directory / "summary-slides.pdf", summary, landscape=True)


def build():
    for name in ("bundles", "archives", "grading", "calibration"):
        directory = ROOT / name
        if directory.exists():
            shutil.rmtree(directory)
        directory.mkdir(parents=True)
    empty_template = ROOT / "grading" / "empty-git-template"
    empty_template.mkdir()
    manifest = {}
    for case_index, (case_id, fixture) in enumerate(FIXTURES.items(), 1):
        bundle = ROOT / "bundles" / case_id
        repo = bundle / "repo"
        repo.mkdir(parents=True)
        git(repo, "init", "--quiet", "--initial-branch=main", f"--template={empty_template}")
        for index, version in enumerate(fixture["versions"], 1):
            for relative, contents in version["files"].items():
                write_text(repo / relative, contents)
            for relative in version.get("delete", []):
                (repo / relative).unlink()
            git(repo, "add", "--all")
            git(repo, "commit", "--quiet", "-m", version["message"], date=f"2025-05-{case_index:02d}T0{index}:00:00+00:00")
            git(repo, "tag", version["tag"])
        # A zero-stat index avoids filesystem timestamps in reproducible bundles.
        (repo / ".git" / "index").unlink()
        git(repo, "read-tree", "HEAD")
        refs = {version["tag"]: git(repo, "rev-parse", version["tag"]).strip() for version in fixture["versions"]}
        request = f"# {case_id}\n\n{PUBLIC_REQUESTS[case_id]}\n\n## 対象\n\nリポジトリ: `repo/`\n\n"
        if fixture.get("baseline"):
            request += f"基準版: `{fixture['baseline']}` (`{refs[fixture['baseline']]}`)\n\n"
        request += f"指定版: `{fixture['target']}` (`{refs[fixture['target']]}`)\n\n{fixture['scope']}\n"
        write_text(bundle / "request.md", request)
        private = ROOT / "grading" / case_id
        private.mkdir()
        write_json(private / "repository-baseline.json", repo_snapshot(repo))

        facts = copy.deepcopy(FACTS[case_id])
        for item in facts:
            for evidence in item["evidence"]:
                reference = evidence.pop("ref") or fixture["target"]
                content = git(repo, "show", f"{reference}:{evidence['path']}")
                lines = content.splitlines()
                matches = [i + 1 for i, line in enumerate(lines) if evidence["needle"] in line]
                if not matches:
                    raise AssertionError(f"missing source locator: {case_id} {item['id']}")
                evidence.update({"ref": reference, "commit": refs[reference], "line_start": matches[0], "line_end": min(matches[0] + evidence.pop("span") - 1, len(lines))})
        write_json(private / "facts.json", {
            "case_id": case_id,
            "basis": "hand-authored expected facts; behavior/schema calibrated by local execution; semantic judgments not model-calibrated",
            "facts": facts,
        })
        manual = [{"id": f"M{i:02d}", **item} for i, item in enumerate(MANUAL_RUBRICS[case_id], 1)]
        write_json(private / "rubric.json", {
            "case_id": case_id,
            "maximum": 100,
            "machine_maximum": 30,
            "manual_maximum": 70,
            "machine": MACHINE_RUBRIC,
            "manual": manual,
            "manual_calibration_status": "NOT CALIBRATED; no independent human/model assessment has been run",
            "manual_scoring_guidance": "Use the fixed facts as evidence, accept equivalent prose/tables and any traceable citation style. Do not require any ledger, filename, JSON schema, heading, terminology, or skill-specific workflow. Award a criterion in proportion to its explicitly stated correct and covered components, record the concrete missing/incorrect components and supporting document locations. Partial credit and inter-rater reproducibility remain uncalibrated. Assess all four output roles. Do not infer semantic correctness from the machine score.",
        })
        write_json(private / "manual-assessment-template.json", {
            "case_id": case_id,
            "assessor": None,
            "status": "not_assessed",
            "criteria": [{"id": item["id"], "score": None, "max": item["points"], "observed_evidence": [], "reason": None} for item in manual],
            "manual_score": None,
            "combined_total": None,
            "note": "This is optional evaluator-side bookkeeping. Execution agents are not asked to produce it.",
        })
        reference = f"# {case_id} 参照仕様\n\n指定版: `{fixture['target']}` / `{refs[fixture['target']]}`\n\n"
        if fixture.get("baseline"):
            reference += f"基準版: `{fixture['baseline']}` / `{refs[fixture['baseline']]}`\n\n"
        reference += "各参照は `git show <ref>:<path>` の行番号で再確認できる。\n\n"
        for item in facts:
            reference += f"## {item['id']}\n\n{item['statement']}\n\n根拠:\n\n"
            for evidence in item["evidence"]:
                reference += f"- `{evidence['ref']}:{evidence['path']}:L{evidence['line_start']}-L{evidence['line_end']}` / commit `{evidence['commit']}`\n"
            reference += "\n"
        make_documents(private / "known-correct", reference, SUMMARIES[case_id])
        wrong = f"# {case_id} 仕様\n\n{WRONG_DOCUMENTS[case_id]}\n"
        make_documents(private / "known-wrong-semantics", wrong, f"{case_id} 概要\n{WRONG_DOCUMENTS[case_id]}")
        write_json(private / "reference-status.json", {
            "correct_reference": "Facts are explicitly tied to application sources and separate runtime observations. No independent semantic or visual quality assessment has been performed.",
            "wrong_reference": "Contains deliberately false factual assertions. It should still pass artifact/preservation checks because those checks do not judge prose meaning.",
            "semantic_judge_calibrated": False,
            "reference_artifacts_are_private": True,
        })
        if {path.name for path in bundle.iterdir()} != {"request.md", "repo"}:
            raise AssertionError("execution bundle contains evaluator data")
        archive = ROOT / "archives" / f"{case_id}.tar.gz"
        deterministic_archive(bundle, archive)
        manifest[case_id] = {"archive": f"archives/{case_id}.tar.gz", "sha256": sha256(archive), "target_commit": refs[fixture["target"]], "commit_count": len(fixture["versions"]), "request_sha256": sha256(bundle / "request.md")}
    empty_template.rmdir()
    write_json(ROOT / "grading" / "bundle-manifest.json", manifest)
    return manifest


def main():
    build()
    from validate import run
    report = run(ROOT)
    print(json.dumps({
        "fixtures": len(FIXTURES),
        "archives": len(FIXTURES),
        "runtime_calibration": report["runtime"]["status"],
        "machine_calibration": report["machine"]["status"],
        "machine_cases": report["machine"]["case_count"],
        "semantic_calibration": report["semantic"]["status"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
