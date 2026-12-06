"""Portable review support: explicit versions, isolated workers, fresh outputs."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import subprocess
import sys

sys.dont_write_bytecode = True
DEFAULT_BASELINE = "923fbb91a3e681fa3ae8c6cebea29c22ed63181d"
SCRIPT_PREFIX = "skills/reverse-document/scripts"


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def git(repo, *args, env=None):
    call_env = {**os.environ, **(env or {}), "GIT_OPTIONAL_LOCKS": "0"}
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=call_env)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip() or "Git command failed")
    return result.stdout


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fingerprint(scripts):
    scripts = Path(scripts)
    return {p.relative_to(scripts).as_posix(): sha256(p) for p in sorted(scripts.rglob("*.py"))}


def read_inputs(path, case_set=None):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = data["cases"]
    names = [entry["name"] for entry in cases]
    if len(set(names)) != len(names):
        raise ValueError("入力ケース名が重複しています")
    for entry in cases:
        if not re.fullmatch(r"[a-z0-9-]+", entry["name"]) or not isinstance(entry["ddl"], str):
            raise ValueError("入力ケースの形式が不正です")
    if case_set is not None:
        selected = data["sets"][case_set]
        by_name = {entry["name"]: entry for entry in cases}
        cases = [by_name[name] for name in selected]
    return cases


class Run:
    def __init__(self, repo, out, harness, input_file, baseline_ref=None):
        supplied = Path(repo).expanduser().resolve()
        self.repo = Path(os.fsdecode(git(supplied, "rev-parse", "--show-toplevel")).removesuffix("\n")).resolve()
        self.scripts = self.repo / SCRIPT_PREFIX
        if not (self.scripts / "schema.py").is_file():
            raise ValueError(f"対象checkoutにschema.pyがありません: {self.repo}")
        baseline_sha = None
        if baseline_ref is not None:
            if not baseline_ref or baseline_ref.startswith("-") or "\0" in baseline_ref:
                raise ValueError("--baseline-ref はGitのcommit参照を指定してください")
            try:
                baseline_sha = git(self.repo, "rev-parse", "--verify", "--quiet",
                                   baseline_ref + "^{commit}").decode("ascii").strip()
            except RuntimeError as exc:
                raise ValueError(f"基準commitを解決できません: {baseline_ref}。そのcommitを取得するか、"
                                 "同じ内容を指す参照を --baseline-ref で明示してください。HEADへの自動代替はしません") from exc
        requested = Path(out).expanduser().absolute()
        if requested.exists() or requested.is_symlink():
            raise ValueError(f"--out は存在しない新規ディレクトリを指定してください: {requested}")
        self.out = requested.resolve()
        if self.out.is_relative_to(self.repo) or self.repo.is_relative_to(self.out):
            raise ValueError("--out は対象checkoutと別の場所に指定してください")
        self.out.mkdir(parents=True, exist_ok=False)
        (self.out / "tmp").mkdir()
        self.env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(self.out / "tmp"),
                    "GIT_OPTIONAL_LOCKS": "0"}
        self.fixture_env = {**self.env, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
                            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        self.commands = []
        harness = Path(harness).resolve()
        input_file = Path(input_file).resolve()
        self.before = fingerprint(self.scripts)
        self.metadata = {
            "harness_format": "portable-v1", "historical_results_reused": False,
            "candidate_repo": str(self.repo),
            "candidate_code_source": "working tree files in the explicitly supplied checkout",
            "candidate_head": git(self.repo, "rev-parse", "HEAD").decode("ascii").strip(),
            "candidate_scripts_status": git(self.repo, "status", "--porcelain", "--untracked-files=all",
                                            "--", SCRIPT_PREFIX).decode("utf-8", "replace"),
            "candidate_fingerprint_before": self.before,
            "baseline_requested_ref": baseline_ref, "baseline_resolved_commit": baseline_sha,
            "python": sys.version, "sqlite_version": sqlite3.sqlite_version,
            "harness": {harness.name: sha256(harness), "runtime.py": sha256(Path(__file__))},
            "input_file": input_file.name, "input_sha256": sha256(input_file),
        }
        self.baseline_scripts = None
        if baseline_sha is not None:
            self.baseline_scripts = self.out / "baseline-scripts"
            paths = git(self.repo, "ls-tree", "-r", "--name-only", "-z", baseline_sha, "--", SCRIPT_PREFIX)
            for raw in paths.split(b"\0"):
                if not raw:
                    continue
                name = raw.decode("utf-8")
                if not name.endswith(".py"):
                    continue
                relative = PurePosixPath(name).relative_to(SCRIPT_PREFIX)
                destination = self.baseline_scripts / str(relative)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(git(self.repo, "show", f"{baseline_sha}:{name}"))
            if not (self.baseline_scripts / "schema.py").is_file():
                raise ValueError("基準commitに抽出スクリプトがありません")
            self.metadata["baseline_fingerprint"] = fingerprint(self.baseline_scripts)
        save(self.out / "run-metadata.json", self.metadata)

    def source(self, name, ddl):
        directory = self.out / "cases" / name
        root = directory / "source"
        root.mkdir(parents=True, exist_ok=False)
        git(root, "init", "-q", "-b", "main", env=self.fixture_env)
        save(root / "schema.sql", ddl)
        git(root, "add", ".", env=self.fixture_env)
        git(root, "commit", "-qm", "Review fixture", env=self.fixture_env)
        revision = git(root, "rev-parse", "HEAD", env=self.fixture_env).decode("ascii").strip()
        return directory, root, revision

    def worker(self, harness, scripts, source, revision, result_path, *, gate_out=None):
        args = [sys.executable, str(Path(harness).resolve()), "_worker", "--scripts", str(scripts),
                "--source", str(source), "--revision", revision, "--result", str(result_path)]
        if gate_out is not None:
            args += ["--gate-out", str(gate_out)]
        completed = subprocess.run(args, cwd=self.out, env=self.env, capture_output=True, text=True)
        self.commands.append({"argv": args, "cwd": str(self.out), "returncode": completed.returncode,
                              "stdout": completed.stdout, "stderr": completed.stderr})
        save(self.out / "commands.json", self.commands)
        if completed.returncode:
            raise RuntimeError(f"workerが失敗しました。commands.jsonを確認してください: {result_path.name}")
        return json.loads(Path(result_path).read_text(encoding="utf-8"))

    def finish(self):
        after = fingerprint(self.scripts)
        self.metadata["candidate_fingerprint_after"] = after
        self.metadata["candidate_unchanged_during_run"] = self.before == after
        save(self.out / "run-metadata.json", self.metadata)
        return after
