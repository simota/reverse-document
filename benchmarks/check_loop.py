"""Time the local checks of the working tree against another revision, alternating the two.

python3 benchmarks/check_loop.py --base <revision> [--runs 5] [--only unchanged leaf]

Both sides run in temporary copies, so this checkout and its caches are not
touched. Run nothing else meanwhile. Conditions:

    first      make check with no bytecode cache, as after a clone
    unchanged  make check again
    leaf       make check after a change to compare.py, which no script imports
    core       make check after a change to gitio.py, which every extractor uses
    module     test_change_revisions alone, after a change to gitio.py

A change adds a new constant each time, so no cache can hold its result. A run
that fails, or that runs a different number of tests, stops the benchmark.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = "skills/reverse-document/scripts"
CHANGED = {"leaf": "compare.py", "core": "gitio.py", "module": "gitio.py"}


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True).stdout


def copies(base, folder):
    for name in ("before", "after"):
        subprocess.run(["git", "clone", "-q", str(ROOT), str(folder / name)], check=True)
    subprocess.run(["git", "-C", str(folder / "before"), "checkout", "-q", git("rev-parse", base).strip()], check=True)
    subprocess.run(["git", "-C", str(folder / "after"), "checkout", "-q", git("rev-parse", "HEAD").strip()], check=True)
    for rel in filter(None, git("ls-files", "-z", "-m", "-o", "--exclude-standard").split("\0")):
        target = folder / "after" / rel
        if (ROOT / rel).exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, target)
        else:
            target.unlink()


def command(tree, condition):
    if condition != "module":
        return ["make", "check"]
    if (tree / "tests/run.py").exists():
        return [sys.executable, "tests/run.py", "test_change_revisions"]
    return [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_change_revisions.py"]


def trial(tree, condition):
    if condition == "first":
        for cache in list(tree.rglob("__pycache__")):
            shutil.rmtree(cache)
    edited = tree / SCRIPTS / CHANGED[condition] if condition in CHANGED else None
    original = edited.read_text(encoding="utf-8") if edited else None
    if edited:
        edited.write_text(f"{original}\n\nBENCHMARK_CHANGE = {uuid.uuid4().hex!r}\n", encoding="utf-8")
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.perf_counter()
    done = subprocess.run(command(tree, condition), cwd=tree, capture_output=True, text=True,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    wall = time.perf_counter() - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    if edited:
        edited.write_text(original, encoding="utf-8")
    count = re.search(r"^Ran (\d+) tests?", done.stderr, re.M)
    if done.returncode or not count:
        sys.exit(f"{tree.name} {condition} failed ({done.returncode}):\n{done.stdout[-2000:]}{done.stderr[-4000:]}")
    return wall, after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime, int(count.group(1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", required=True, help="revision to compare the working tree with")
    parser.add_argument("--runs", type=int, default=5)
    conditions = ("first", "unchanged", "leaf", "core", "module")
    parser.add_argument("--only", nargs="+", choices=conditions, default=conditions)
    args = parser.parse_args()
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()
    print(json.dumps({"platform": platform.platform(), "python": platform.python_version(), "cpus": cpus,
                      "base": git("rev-parse", args.base).strip(), "head": git("rev-parse", "HEAD").strip(),
                      "modified": bool(git("status", "--porcelain")), "runs": args.runs}), flush=True)
    with tempfile.TemporaryDirectory(prefix="reverse-document-bench-") as tmp:
        copies(args.base, Path(tmp))
        for condition in args.only:
            samples = {"before": [], "after": []}
            for i in range(args.runs):
                for name in ("before", "after") if i % 2 == 0 else ("after", "before"):
                    samples[name].append(trial(Path(tmp) / name, condition))
            for name, rows in samples.items():
                walls = [row[0] for row in rows]
                if len({row[2] for row in rows}) != 1:
                    sys.exit(f"{name} {condition}: the number of tests varied")
                print(json.dumps({"condition": condition, "tree": name, "median_s": round(statistics.median(walls), 2),
                                  "min_s": round(min(walls), 2), "max_s": round(max(walls), 2),
                                  "cpu_median_s": round(statistics.median(row[1] for row in rows), 2),
                                  "tests": rows[0][2]}), flush=True)


if __name__ == "__main__":
    main()
