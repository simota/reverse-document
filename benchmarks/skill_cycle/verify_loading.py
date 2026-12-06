#!/usr/bin/env python3
"""Verify the repository's real symlink mechanism in a disposable skills dir."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    repo, work = args.repo.resolve(), args.work.resolve()
    if work.exists() or work.is_relative_to(repo) or repo.is_relative_to(work):
        raise SystemExit("--work must be new and outside the checkout")
    work.mkdir(parents=True)
    installed = work / "reverse-document"
    source = repo / "skills/reverse-document"
    before = hashes(source)
    result = {"scope": "Disposable link-path check; not a host installation or model selection trial",
              "source": str(source), "source_hashes": before, "commands": []}

    def run(command):
        proc = subprocess.run(command, cwd=repo, text=True, capture_output=True,
                              timeout=30, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        result["commands"].append({"command": command, "returncode": proc.returncode,
                                   "stdout": proc.stdout, "stderr": proc.stderr})
        if proc.returncode:
            raise RuntimeError(f"command failed: {command}")

    try:
        for action in ("link", "status", "link"):
            run(["make", action, f"SKILLS_DIR={work}"])
        result["symlink_target"] = str(installed.resolve())
        result["loaded_hashes"] = hashes(installed)
        result["hashes_match"] = result["loaded_hashes"] == before
        if not installed.is_symlink() or installed.resolve() != source or not result["hashes_match"]:
            raise RuntimeError("symlink target or loaded bytes differ")
        for entry in ("inventory.py", "schema.py", "ledger.py"):
            run([sys.executable, "-I", str(installed / "scripts" / entry), "--help"])
    finally:
        run(["make", "unlink", f"SKILLS_DIR={work}"])
        result["link_removed"] = not installed.exists() and not installed.is_symlink()
        result["source_unchanged"] = hashes(source) == before
        (work / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    if not result["link_removed"] or not result["source_unchanged"]:
        raise SystemExit("cleanup or source preservation failed")
    print(json.dumps({k: result[k] for k in ("scope", "hashes_match", "link_removed", "source_unchanged")}))


if __name__ == "__main__":
    main()
