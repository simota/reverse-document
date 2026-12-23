"""Time complete render + check runs against the same local Git revision.

python3 benchmarks/ledger_cli.py /tmp/unused-bench-dir --files 250 --runs 5
Add --scripts /path/to/other/skills/reverse-document/scripts to test another build.
Use --compare-scripts instead to alternate two builds and verify their outputs.
Use --revision <full SHA> to check actual function definitions in this repository.
Trial zero warms the file cache. Every timed stage starts a fresh CLI process.

To reproduce the comparison from the repository root on macOS or Linux:

    bench=$(mktemp -d)
    git archive bc39ae8 skills/reverse-document/scripts | tar -x -C "$bench"
    for n in 0 64 256; do
        python3 benchmarks/ledger_cli.py "$bench/data" --files "$n" \
            --compare-scripts "$bench/skills/reverse-document/scripts" > "$bench/$n.jsonl"
    done
    python3 benchmarks/ledger_cli.py "$bench/data" --revision "$(git rev-parse bc39ae8)" \
        --compare-scripts "$bench/skills/reverse-document/scripts" > "$bench/revision.jsonl"
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import fixture
import inventory
from gitio import Repo
from ledger import DOCS


def prepare(base, count):
    base.mkdir(parents=True)
    repo, original = fixture.make_repo(base)
    for i in range(count):
        fixture.write(repo / "services" / f"service_{i}.py",
                      "".join(f"RULE_{n} = {i + n}\n" for n in range(100)))
    fixture.git(repo, "add", ".")
    fixture.git(repo, "commit", "--allow-empty", "-qm", "Record service limits")
    sha = fixture.git(repo, "rev-parse", "HEAD")
    out = fixture.make_out(base, repo, sha)
    data = fixture.with_more(fixture.ledger(repo, sha))
    next(source for source in data["sources"] if source["kind"] == "commit")["ref"] = original[:10]
    with (out / "spec/rules.md").open("a", encoding="utf-8") as rules:
        rules.write("\n")
        for i in range(count):
            for j, n in enumerate((4, 20, 54, 93)):
                number = 101 + 4 * i + j
                sid, cid = f"S-{number:03}", f"C-{number:03}"
                statement = f"Service {i} has a limit of {i + n} for rule {n}."
                data["sources"].append(dict(id=sid, kind="code", ref=f"services/service_{i}.py:{n + 1}",
                                            quote=f"RULE_{n} = {i + n}"))
                data["claims"].append(dict(id=cid, doc="rules", statement=statement, grade="implemented", sources=[sid]))
                rules.write(f"- {statement} [{cid}?]\n")
    fixture.write(out / "ledger.json", data)


def prepare_revision(base, revision):
    repo = Repo(ROOT, revision)
    if revision != repo.revision:
        raise ValueError("--revision requires a full commit SHA")
    prefix = "skills/reverse-document/scripts/"
    surface = [{**item, "out_of_scope": "outside benchmark"} for item in inventory.scan(repo, [prefix])[0]]
    data = dict(meta=dict(repo=str(ROOT), revision=revision, lang="en", mode="system", inventory_paths=[prefix],
                          scope="Implementation evidence", documents=["rules"],
                          not_applicable={name: "outside benchmark" for name in DOCS if name != "rules"}),
                sources=[], claims=[], conflicts=[], gaps=[], inventory=surface)
    rules = ["# Implementation evidence", ""]
    paths = (p for p in repo.paths() if p.startswith(prefix) and p.endswith(".py"))
    for path, source in repo.read_many(paths):
        for line, text in enumerate(source.splitlines(), 1):
            if not text.startswith("def "):
                continue
            number = len(data["sources"]) + 1
            sid, cid = f"S-{number:03}", f"C-{number:03}"
            statement = f"Operation {number} is defined at the cited location."
            data["sources"].append(dict(id=sid, kind="code", ref=f"{path}:{line}", quote=text.strip()))
            data["claims"].append(dict(id=cid, grade="implemented", doc="rules", sources=[sid], statement=statement))
            rules.append(f"- {statement} [{cid}?]")
    fixture.write(base / "out/spec/rules.md", "\n".join(rules) + "\n")
    fixture.write(base / "out/ledger.json", data)


def run(scripts, stage, out):
    start = time.perf_counter()
    with subprocess.Popen([sys.executable, scripts / "ledger.py", stage, out],
                          stdout=subprocess.DEVNULL) as child:
        _, status, usage = os.wait4(child.pid, 0)
        child.returncode = os.waitstatus_to_exitcode(status)
        if child.returncode:
            raise RuntimeError(f"{stage} exited with {child.returncode}")
    rss_unit = 1024 * 1024 if sys.platform == "darwin" else 1024
    return dict(seconds=time.perf_counter() - start, cpu=usage.ru_utime + usage.ru_stime,
                peak_mib=usage.ru_maxrss / rss_unit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--scripts", type=Path, default=fixture.SCRIPTS)
    parser.add_argument("--compare-scripts", type=Path)
    parser.add_argument("--revision")
    parser.add_argument("--files", type=int, default=250)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if args.files < 0 or args.runs < 1:
        parser.error("--files must be nonnegative and --runs must be positive")
    if args.directory.resolve().is_relative_to(ROOT):
        parser.error("use a scratch directory outside the repository")
    if args.revision and (len(args.revision) != 40 or any(c not in "0123456789abcdef" for c in args.revision)):
        parser.error("--revision requires a full commit SHA")
    base = args.directory / (args.revision or f"files-{args.files}")
    if not base.exists():
        if args.revision:
            prepare_revision(base, args.revision)
        else:
            prepare(base, args.files)
    out = base / "out"
    builds = [("current", args.scripts)]
    if args.compare_scripts:
        builds.insert(0, ("baseline", args.compare_scripts))
    expected = None
    for index in range(args.runs + 1):
        for build, scripts in builds:
            sample = {stage: run(scripts, stage, out) for stage in ("render", "check")}
            record = json.loads((out / "generated-manifest.json").read_text())
            del record["generator_sha256"]
            content = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
            if expected is not None and content != expected:
                raise ValueError("generated content changed between runs")
            expected = content
            print(json.dumps(dict(build=build, trial=index, content=content, **sample)), flush=True)
        builds.reverse()


if __name__ == "__main__":
    main()
