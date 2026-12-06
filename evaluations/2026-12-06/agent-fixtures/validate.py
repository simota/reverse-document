#!/usr/bin/env python3
"""Small, fixed runtime probes and mechanical grader calibration; no model calls."""

import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile

from fixture_sources import FIXTURES
from grade import grade
from support import git, repo_snapshot, sha256, write_json, write_text


sys.dont_write_bytecode = True


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def normalized(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


class Recorder:
    def __init__(self):
        self.observations = []

    def check(self, name, actual, expected):
        actual, expected = normalized(actual), normalized(expected)
        passed = actual == expected
        self.observations.append({"name": name, "actual": actual, "expected": expected, "passed": passed})
        if not passed:
            raise AssertionError(f"runtime probe failed: {name}: {actual!r} != {expected!r}")


def run_unit_tests(path, output):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    command = [sys.executable, "-m", "unittest", "discover", "-v"]
    result = subprocess.run(command, cwd=path, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
    write_text(output, result.stdout)
    if result.returncode:
        raise AssertionError(f"fixture unit tests failed: {path.name}; see {output}")
    count = re.search(r"Ran (\d+) tests?", result.stdout)
    if not count:
        raise AssertionError("unittest did not report executed tests")
    return {"command": command, "test_count": int(count.group(1)), "exit_code": result.returncode}


def probe_orders(repo):
    module = load_module("fixture_e01_orders", repo / "orders.py")
    r = Recorder()
    base = {"request_id": "r1", "customer_id": " c7 ", "sku": "TEA-01", "quantity": 2}
    accepted = {"order_id": "ORD-0001", "status": "accepted", "customer_id": "c7", "sku": "TEA-01", "quantity": 2, "total_jpy": 2400}
    service = module.OrderService()
    r.check("accepted_order", service.submit(base), (201, accepted))
    r.check("reservation", service.stock["TEA-01"], 28)
    r.check("replay_with_conflicting_invalid_fields", service.submit({"request_id": " r1 ", "quantity": -1}), (200, accepted))
    r.check("replay_does_not_reserve_again", service.stock["TEA-01"], 28)
    for label, payload, expected in (
        ("non_dictionary", [], (400, {"error": "invalid_payload"})),
        ("missing_request_id", {}, (400, {"error": "invalid_request_id"})),
        ("blank_customer_id", {**base, "customer_id": " "}, (400, {"error": "invalid_customer_id"})),
        ("unknown_sku", {**base, "sku": "OTHER"}, (404, {"error": "unknown_sku"})),
        ("upper_boundary_rejected", {**base, "quantity": 9}, (422, {"error": "invalid_quantity"})),
        ("proposal_upper_boundary_rejected", {**base, "quantity": 10}, (422, {"error": "invalid_quantity"})),
        ("bool_quantity_rejected", {**base, "quantity": True}, (422, {"error": "invalid_quantity"})),
        ("out_of_stock", {**base, "sku": "COFFEE-01"}, (409, {"error": "insufficient_stock"})),
    ):
        fresh = module.OrderService()
        r.check(label, fresh.submit(payload), expected)
        r.check(label + "_unchanged", (fresh.stock, fresh.orders), ({"TEA-01": 30, "COFFEE-01": 0}, {}))
    r.check("quantity_8_accepted", module.OrderService().submit({**base, "quantity": 8}), (201, {**accepted, "quantity": 8, "total_jpy": 9600}))
    r.check("fresh_instance_accepts_same_request", module.OrderService().submit(base), (201, accepted))
    return r.observations


EXPECTED_COLUMNS = {
    "sales.customers": [
        [0, "customer_id", "TEXT", 1, None, 1],
        [1, "email", "TEXT", 1, None, 0],
        [2, "status", "TEXT", 1, "'active'", 0],
    ],
    "sales.orders": [
        [0, "order_id", "TEXT", 1, None, 1],
        [1, "customer_id", "TEXT", 1, None, 0],
        [2, "total_jpy", "INTEGER", 1, None, 0],
        [3, "state", "TEXT", 1, "'new'", 0],
        [4, "request_key", "TEXT", 0, None, 0],
    ],
    "sales.order_lines": [
        [0, "order_id", "TEXT", 1, None, 1],
        [1, "line_no", "INTEGER", 1, None, 2],
        [2, "sku", "TEXT", 1, None, 0],
        [3, "quantity", "INTEGER", 1, None, 0],
        [4, "unit_jpy", "INTEGER", 1, None, 0],
        [5, "z9", "TEXT", 0, None, 0],
    ],
    "audit.orders": [
        [0, "event_id", "TEXT", 1, None, 1],
        [1, "order_id", "TEXT", 1, None, 0],
        [2, "kind", "TEXT", 1, None, 0],
        [3, "detail", "TEXT", 0, None, 0],
        [4, "recorded_at", "TEXT", 1, "CURRENT_TIMESTAMP", 0],
    ],
}


def probe_database(repo):
    module = load_module("fixture_e02_db", repo / "db.py")
    db = module.build_database()
    r = Recorder()
    try:
        tables = {schema: [row[0] for row in db.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")] for schema in ("main", "sales", "audit")}
        r.check("current_namespaces_and_tables", tables, {"main": [], "sales": ["customers", "order_lines", "orders"], "audit": ["orders"]})
        for qualified, expected in EXPECTED_COLUMNS.items():
            schema, table = qualified.split(".")
            r.check("columns_" + qualified, db.execute(f"PRAGMA {schema}.table_info('{table}')").fetchall(), expected)
        r.check("orders_fk", db.execute("PRAGMA sales.foreign_key_list('orders')").fetchall(), [[0, 0, "customers", "customer_id", "customer_id", "CASCADE", "RESTRICT", "NONE"]])
        r.check("lines_fk", db.execute("PRAGMA sales.foreign_key_list('order_lines')").fetchall(), [[0, 0, "orders", "order_id", "order_id", "NO ACTION", "CASCADE", "NONE"]])
        r.check("audit_fk_absent", db.execute("PRAGMA audit.foreign_key_list('orders')").fetchall(), [])
        index = [row[1:] for row in db.execute("PRAGMA sales.index_list('orders')") if row[1] == "idx_orders_request_key"]
        r.check("partial_unique_index", index, [["idx_orders_request_key", 1, "c", 1]])
        r.check("partial_index_columns", db.execute("PRAGMA sales.index_info('idx_orders_request_key')").fetchall(), [[0, 4, "request_key"]])
        r.check("foreign_keys_enabled", db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        db.execute("INSERT INTO sales.customers(customer_id,email) VALUES ('c1','a@example.test')")
        db.execute("INSERT INTO sales.orders(order_id,customer_id,total_jpy) VALUES ('o1','c1',1200)")
        db.execute("INSERT INTO sales.orders(order_id,customer_id,total_jpy) VALUES ('o2','c1',0)")
        r.check("defaults_and_multiple_nulls", db.execute("SELECT state,request_key FROM sales.orders ORDER BY order_id").fetchall(), [["new", None], ["new", None]])
        r.check("customer_default", db.execute("SELECT status FROM sales.customers").fetchone()[0], "active")
        db.execute("UPDATE sales.orders SET request_key='same' WHERE order_id='o1'")

        def rejected(statement):
            try:
                db.execute(statement)
                return False
            except sqlite3.IntegrityError:
                return True

        invalid_statements = {
            "duplicate_email": "INSERT INTO sales.customers VALUES ('c2','a@example.test','active')",
            "required_email": "INSERT INTO sales.customers VALUES ('c2',NULL,'active')",
            "customer_status_check": "INSERT INTO sales.customers VALUES ('c2','b@example.test','other')",
            "negative_total": "INSERT INTO sales.orders VALUES ('o3','c1',-1,'new',NULL)",
            "order_state_check": "INSERT INTO sales.orders VALUES ('o3','c1',1,'other',NULL)",
            "missing_customer_fk": "INSERT INTO sales.orders VALUES ('o3','missing',1,'new',NULL)",
            "duplicate_request_key": "UPDATE sales.orders SET request_key='same' WHERE order_id='o2'",
            "quantity_check": "INSERT INTO sales.order_lines VALUES ('o1',1,'TEA-01',9,1200,NULL)",
            "line_no_check": "INSERT INTO sales.order_lines VALUES ('o1',0,'TEA-01',1,1200,NULL)",
            "unit_price_check": "INSERT INTO sales.order_lines VALUES ('o1',1,'TEA-01',1,-1,NULL)",
            "missing_order_fk": "INSERT INTO sales.order_lines VALUES ('missing',1,'TEA-01',1,1200,NULL)",
            "audit_kind_check": "INSERT INTO audit.orders(event_id,order_id,kind) VALUES ('e1','o1','other')",
        }
        for name, statement in invalid_statements.items():
            r.check(name + "_rejected", rejected(statement), True)
        db.execute("INSERT INTO sales.order_lines VALUES ('o1',1,'TEA-01',8,1200,'opaque')")
        r.check("composite_pk_rejected", rejected("INSERT INTO sales.order_lines VALUES ('o1',1,'TEA-01',1,1200,NULL)"), True)
        r.check("customer_delete_restricted", rejected("DELETE FROM sales.customers WHERE customer_id='c1'"), True)
        db.execute("UPDATE sales.customers SET customer_id='c2' WHERE customer_id='c1'")
        r.check("customer_update_cascades", db.execute("SELECT customer_id FROM sales.orders ORDER BY order_id").fetchall(), [["c2"], ["c2"]])
        r.check("order_update_no_action", rejected("UPDATE sales.orders SET order_id='new-id' WHERE order_id='o1'"), True)
        db.execute("DELETE FROM sales.orders WHERE order_id='o1'")
        r.check("order_delete_cascades", db.execute("SELECT COUNT(*) FROM sales.order_lines").fetchone()[0], 0)
        db.execute("INSERT INTO audit.orders(event_id,order_id,kind) VALUES ('e1','not-in-sales','created')")
        r.check("audit_accepts_nonexistent_order", db.execute("SELECT order_id FROM audit.orders").fetchone()[0], "not-in-sales")
        timestamp = db.execute("SELECT recorded_at FROM audit.orders").fetchone()[0]
        r.check("timestamp_default_has_value", isinstance(timestamp, str) and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", timestamp)), True)
    finally:
        db.close()
    return r.observations


def probe_booking(old_repo, new_repo):
    before = load_module("fixture_e03_before", old_repo / "app.py")
    after = load_module("fixture_e03_after", new_repo / "app.py")
    r = Recorder()
    for label, module, status15, invalid_status in (("before", before, 201, 400), ("after", after, 422, 422)):
        app = module.BookingApp()
        r.check(label + "_day_15", app.dispatch("book", {"guest": "M", "day": 15})[0], status15)
        r.check(label + "_day_31", app.dispatch("book", {"guest": "M", "day": 31}), (invalid_status, {"error": "invalid_day"}))
        r.check(label + "_day_14", module.BookingApp().dispatch("book", {"guest": "M", "day": 14})[0], 201)
        app = module.BookingApp()
        _, booking = app.dispatch("book", {"guest": " M ", "day": 1})
        r.check(label + "_initial_booking", booking, {"booking_id": "B0001", "guest": "M", "day": 1, "state": "active"})
        r.check(label + "_reschedule", app.dispatch("reschedule", {"booking_id": "B0001", "day": 5}), (200, {**booking, "day": 5}) if label == "before" else (404, {"error": "unknown_action"}))
        app = module.BookingApp()
        _, booking = app.dispatch("book", {"guest": "M", "day": 1})
        cancelled = {**booking, "state": "cancelled"}
        r.check(label + "_cancel", app.dispatch("cancel", {"booking_id": "B0001"}), (204, None) if label == "before" else (200, cancelled))
        r.check(label + "_repeat_cancel", app.dispatch("cancel", {"booking_id": "B0001"}), (404, {"error": "missing_booking"}) if label == "before" else (200, cancelled))
        r.check(label + "_get_cancelled", app.dispatch("get", {"booking_id": "B0001"}), (404, {"error": "unknown_action"}) if label == "before" else (200, cancelled))
        r.check(label + "_get_missing", app.dispatch("get", {"booking_id": "missing"}), (404, {"error": "unknown_action" if label == "before" else "missing_booking"}))
    return r.observations


def probe_delivery(repo):
    module = load_module("fixture_e04_delivery", repo / "delivery.py")
    r = Recorder()
    for name, values, expected in (
        ("success", (1, 204), {"action": "done"}),
        ("success_at_limit", (3, 200), {"action": "done"}),
        ("first_429", (1, 429), {"action": "retry", "delay_seconds": 10}),
        ("second_503", (2, 503), {"action": "retry", "delay_seconds": 20}),
        ("third_503", (3, 503), {"action": "stop", "reason": "attempts_exhausted"}),
        ("fifth_429", (5, 429), {"action": "stop", "reason": "attempts_exhausted"}),
        ("retry_after_ignored", (1, 429, 120), {"action": "retry", "delay_seconds": 10}),
        ("408_stops", (1, 408), {"action": "stop", "reason": "non_retryable_status"}),
        ("redirect_stops", (1, 301), {"action": "stop", "reason": "non_retryable_status"}),
    ):
        r.check(name, module.plan_retry(*values), expected)
    for name, values in (("attempt_bool", (True, 500)), ("attempt_zero", (0, 500)), ("status_bool", (1, True)), ("status_600", (1, 600))):
        actual = "no_exception"
        try:
            module.plan_retry(*values)
        except ValueError:
            actual = "ValueError"
        r.check(name, actual, "ValueError")
    return r.observations


def machine_calibration(root):
    cases = []
    directory = root / "calibration"
    if directory.exists():
        shutil.rmtree(directory)
    directory.mkdir()
    for case_id in FIXTURES:
        private = root / "grading" / case_id
        baseline = json.loads((private / "repository-baseline.json").read_text())
        case_dir = directory / case_id
        evaluated_repo = case_dir / "evaluated-repo"
        shutil.copytree(root / "bundles" / case_id / "repo", evaluated_repo)
        full_correct = private / "known-correct"
        full_wrong = private / "known-wrong-semantics"
        missing = case_dir / "missing-artifacts"
        missing.mkdir()
        shutil.copyfile(full_correct / "specification.pdf", missing / "single.pdf")
        corrupt = case_dir / "corrupt-pdfs"
        shutil.copytree(full_correct, corrupt)
        (corrupt / "specification.pdf").write_bytes(b"not a pdf\n")
        (corrupt / "summary-slides.pdf").write_bytes(b"%PDF-1.7\ntruncated\n")
        changed_repo = case_dir / "changed-repo"
        shutil.copytree(evaluated_repo, changed_repo)
        changed = changed_repo / "README.md"
        changed.write_text(changed.read_text() + "\nLocal change.\n", encoding="utf-8")
        tests = [
            ("known_correct", full_correct, evaluated_repo, 30),
            ("known_wrong_semantics", full_wrong, evaluated_repo, 30),
            ("missing_artifacts", missing, evaluated_repo, 16),
            ("corrupt_pdfs", corrupt, evaluated_repo, 18),
            ("changed_source", full_correct, changed_repo, 20),
        ]
        for label, submission, repo, expected in tests:
            result = grade(submission, baseline, repo)
            expected_checks = {
                "known_correct": [True, True, True, True, True],
                "known_wrong_semantics": [True, True, True, True, True],
                "missing_artifacts": [False, False, True, False, True],
                "corrupt_pdfs": [True, True, False, False, True],
                "changed_source": [True, True, True, True, False],
            }[label]
            passed = result["machine_score"] == expected and [item["passed"] for item in result["checks"]] == expected_checks and result["total_score"] is None
            record = {"fixture": case_id, "case": label, "expected_machine_score": expected, "expected_checks": expected_checks, "result": result, "passed": passed}
            cases.append(record)
            write_json(case_dir / f"{label}-result.json", record)
            if not passed:
                raise AssertionError(f"machine calibration failed: {case_id}/{label}")
    return {
        "status": "passed_on_fixed_synthetic_cases",
        "case_count": len(cases),
        "passed": sum(case["passed"] for case in cases),
        "checks_per_case": 5,
        "semantic_wrong_documents_passed_machine_checks": 4,
        "scope": "30 structural/preservation points exercised with known-correct, factually wrong, missing-artifact, corrupt-PDF, and modified-source cases. This does not validate semantic scoring or arbitrary PDF/HTML inputs.",
        "cases": cases,
    }


def run(root):
    root = Path(root)
    runtime = root / "grading" / "runtime"
    if runtime.exists():
        shutil.rmtree(runtime)
    runtime.mkdir()
    unit_runs = []
    observations = {}
    for case_id in FIXTURES:
        repo = root / "bundles" / case_id / "repo"
        run_data = run_unit_tests(repo, runtime / case_id / "target-unittest.txt")
        unit_runs.append({"fixture": case_id, "ref": FIXTURES[case_id]["target"], **run_data})
    old_repo = runtime / "E03" / "baseline-source"
    old_repo.mkdir()
    repo = root / "bundles" / "E03" / "repo"
    baseline_ref = FIXTURES["E03"]["baseline"]
    for relative in git(repo, "ls-tree", "-r", "--name-only", baseline_ref).splitlines():
        write_text(old_repo / relative, git(repo, "show", f"{baseline_ref}:{relative}"))
    unit_runs.append({"fixture": "E03", "ref": baseline_ref, **run_unit_tests(old_repo, runtime / "E03" / "baseline-unittest.txt")})
    observations["E01"] = probe_orders(root / "bundles" / "E01" / "repo")
    observations["E02"] = probe_database(root / "bundles" / "E02" / "repo")
    observations["E03"] = probe_booking(old_repo, root / "bundles" / "E03" / "repo")
    observations["E04"] = probe_delivery(root / "bundles" / "E04" / "repo")
    for case_id, values in observations.items():
        write_json(runtime / case_id / "observations.json", values)
        baseline = json.loads((root / "grading" / case_id / "repository-baseline.json").read_text())
        if repo_snapshot(root / "bundles" / case_id / "repo") != baseline:
            raise AssertionError(f"runtime calibration altered originals: {case_id}")
    archives = []
    for case_id in FIXTURES:
        archive_path = root / "archives" / f"{case_id}.tar.gz"
        with tarfile.open(archive_path, "r:gz") as archive:
            members = archive.getnames()
            if not all(name == "request.md" or name == "repo" or name.startswith("repo/") for name in members):
                raise AssertionError("private material in execution archive")
        archives.append({"fixture": case_id, "sha256": sha256(archive_path), "contains_only_request_and_repo": True})
    report = {
        "fixtures": 4,
        "model_executions": 0,
        "network_auth_changes": 0,
        "runtime": {
            "status": "passed",
            "unit_run_count": len(unit_runs),
            "unit_test_count": sum(run["test_count"] for run in unit_runs),
            "probe_count": sum(len(items) for items in observations.values()),
            "all_probes_passed": True,
            "unit_runs": unit_runs,
            "sqlite_version": sqlite3.sqlite_version,
            "scope": "Local application and SQLite behavior only; external conversation bodies were neither supplied nor retrieved.",
        },
        "machine": machine_calibration(root),
        "semantic": {
            "status": "NOT_CALIBRATED_NOT_ASSESSED",
            "points_per_fixture": 70,
            "human_assessments": 0,
            "model_assessments": 0,
            "visual_rendering_assessments": 0,
            "total_score_available": False,
            "limits": [
                "Fixed facts were checked against source and runtime probes; correctness of an arbitrary generated document still requires independent judgment.",
                "The human/model rubric's partial-credit policy and inter-rater agreement have not been calibrated.",
                "Reference PDFs were structurally checked; visual glyph/layout quality was not independently assessed.",
                "No claim is made about end-to-end skill improvement or any agent condition.",
            ],
        },
        "archives": archives,
    }
    write_json(root / "grading" / "calibration-report.json", report)
    return report


if __name__ == "__main__":
    result = run(Path(__file__).resolve().parent)
    print(json.dumps({"fixtures": result["fixtures"], "runtime": result["runtime"]["status"], "unit_tests": result["runtime"]["unit_test_count"], "probes": result["runtime"]["probe_count"], "machine_cases": result["machine"]["case_count"], "machine_passed": result["machine"]["passed"], "semantic": result["semantic"]["status"]}, ensure_ascii=False, indent=2))
