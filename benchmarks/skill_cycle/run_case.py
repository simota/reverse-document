#!/usr/bin/env python3
"""Execute a task-local SQL mapping pipeline, without an oracle or other variants.

This is a deterministic helper probe, not an agent trial or a PDF completion.
The task JSON contains only the request and tracked source files. A fresh Git
tree is built for each process. Raw model output is never corrected here.
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.dont_write_bytecode = True


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path, required=True)
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    skill = args.skill.resolve()
    work = args.work.resolve()
    if work.exists():
        raise SystemExit("--work must be new")
    work.mkdir(parents=True)
    task = json.loads(args.task.read_text(encoding="utf-8"))
    root, out = work / "source", work / "out"
    root.mkdir()
    out.mkdir()
    scripts = skill / "scripts"
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_CONFIG_SYSTEM": os.devnull, "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
           "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
           "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    commands = []

    def run(argv):
        start = time.perf_counter()
        result = subprocess.run(list(map(str, argv)), cwd=work, env=env, capture_output=True,
                                text=True, encoding="utf-8", timeout=60)
        commands.append({"argv": list(map(str, argv)), "returncode": result.returncode,
                         "seconds": time.perf_counter() - start, "stdout": result.stdout, "stderr": result.stderr})
        return result

    def git(*argv):
        result = run(["git", "-C", root, *argv])
        if result.returncode:
            raise RuntimeError(result.stderr)
        return result.stdout.strip()

    git("init", "-q", "-b", "main")
    for name, text in task["files"].items():
        path = root / name
        if path.is_absolute() and not path.resolve().is_relative_to(root):
            raise ValueError("task source must stay under source/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "Store supplied database definitions")
    sha = git("rev-parse", "HEAD")

    def snapshot():
        return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in root.rglob("*") if p.is_file() and ".git" not in p.relative_to(root).parts}

    before = snapshot()
    started = time.perf_counter()
    scanned = run([sys.executable, scripts / "inventory.py", root, "--rev", sha])
    extracted = run([sys.executable, scripts / "schema.py", root, "--rev", sha])
    data = {"id": task["id"], "request": task["request"], "source_revision": sha,
            "inventory_returncode": scanned.returncode, "extract_returncode": extracted.returncode,
            "inventory": None, "model": None, "structural_gate_problems": None,
            "final_cli_returncode": None, "pdfs": "not attempted: helper-only comparison"}
    if scanned.returncode == 0:
        data["inventory"] = json.loads(scanned.stdout)
    if extracted.returncode == 0:
        data["model"] = json.loads(extracted.stdout)
    if data["inventory"] is not None and data["model"] is not None:
        sys.path.insert(0, str(scripts))
        import ledger
        mapped = json.loads(json.dumps(data["model"]))
        sources, claims = [], []
        for index, entity in enumerate(mapped["entities"], 1):
            sid, cid = f"S-{index:03d}", f"C-{index:03d}"
            source_path, line = entity["ref"].rsplit(":", 1)
            quote = task["files"][source_path].splitlines()[int(line) - 1]
            statement = "The SQL defines the table `" + entity["name"] + "`."
            sources.append({"id": sid, "kind": "migration", "ref": entity["ref"], "quote": quote})
            claims.append({"id": cid, "doc": "database", "statement": statement,
                           "grade": "implemented", "sources": [sid]})
            entity.update(label=entity["name"], description="A table in the supplied SQL.", tags=[cid])
        initial = {"meta": {"repo": str(root), "revision": sha, "lang": "en", "mode": "feature",
                            "scope": task["request"], "documents": ["database"],
                            "not_applicable": {name: "Only the database document is requested."
                                               for name in ledger.DOCS if name != "database"}},
                   "sources": sources, "claims": claims}
        for filename, fragment in (("scope.json", initial), ("inventory.json", data["inventory"]),
                                   ("model.json", mapped)):
            dump(work / filename, fragment)
        merged = run([sys.executable, scripts / "ledger.py", "merge", out / "ledger.json",
                      work / "scope.json", work / "inventory.json", work / "model.json"])
        data["merge_returncode"] = merged.returncode
        tags = " ".join("[" + claim["id"] + "?]" for claim in claims)
        (out / "deck.md").write_text("# Database\n\n## Database definitions\n\nThe tables are defined in SQL. "
                                     + tags + "\n", encoding="utf-8")
        rendered = run([sys.executable, scripts / "ledger.py", "render", out])
        data["render_returncode"] = rendered.returncode
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            problems, counts = ledger.check(out)
        data["structural_gate_problems"] = problems
        data["gate_counts"] = counts
        checked = run([sys.executable, scripts / "ledger.py", "check", out])
        data["final_cli_returncode"] = checked.returncode
    data["pipeline_seconds"] = time.perf_counter() - started
    data["source_unchanged"] = before == snapshot() and not git("status", "--porcelain")
    data["commands"] = commands
    dump(work / "artifact.json", data)
    print(json.dumps(data, ensure_ascii=False))


if __name__ == "__main__":
    main()
