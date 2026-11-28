"""Read-only git access at one revision. Standard library only."""
import subprocess
from pathlib import Path


class GitError(Exception):
    pass


class Repo:
    def __init__(self, root, rev="HEAD"):
        self.root = Path(root).resolve()
        self.revision = self.resolve(rev)
        self._files = {}
        self._objects = None
        # Fail before any extractor opens its output if paths cannot be
        # represented in the UTF-8 ledger and documents.
        self.paths()

    def git(self, *args, check=True, errors="replace"):
        result = subprocess.run(
            ["git", "-C", str(self.root), *args],
            capture_output=True,
        )
        # subprocess text mode normalizes CR/CRLF, which are legal filename
        # bytes. Decode explicitly so tree names and blob text stay unchanged.
        result.stdout = result.stdout.decode("utf-8", errors)
        result.stderr = result.stderr.decode("utf-8", "replace")
        if check and result.returncode != 0:
            raise GitError(f"git {' '.join(args)}: {result.stderr.strip()}")
        return result

    def resolve(self, rev):
        if not isinstance(rev, str) or not rev or rev.startswith("-") or "\0" in rev:
            raise GitError(f"{rev!r} is not a revision")
        result = self.git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False)
        if result.returncode != 0:
            raise GitError(f"{rev} is not a commit in {self.root}")
        return result.stdout.strip()

    def paths(self):
        if self._objects is None:
            try:
                out = self.git("ls-tree", "-r", "-z", self.revision, errors="strict").stdout
            except UnicodeDecodeError as exc:
                raise GitError("tracked filenames must be valid UTF-8; no output was written") from exc
            self._objects = {}
            for item in out.split("\0"):
                if not item:
                    continue
                header, path = item.split("\t", 1)
                _, kind, sha = header.split()
                if kind == "blob":
                    self._objects[path] = sha
        return list(self._objects)

    def file(self, path):
        """Text of path at the revision, or None when it does not exist there."""
        if path not in self._files:
            self.paths()
            if path not in self._objects:
                return None
            result = self.git("show", self._objects[path], check=False)
            self._files[path] = result.stdout if result.returncode == 0 else None
        return self._files[path]

    def blob(self, path):
        """Bytes of path at the revision, or None when it does not exist there."""
        self.paths()
        if path not in self._objects:
            return None
        result = subprocess.run(["git", "-C", str(self.root), "show", self._objects[path]], capture_output=True)
        return result.stdout if result.returncode == 0 else None

    def read_many(self, paths, max_bytes=1_000_000):
        """Yield (path, text) for each path at the revision, through one git process."""
        self.paths()
        proc = subprocess.Popen(
            ["git", "-C", str(self.root), "cat-file", "--batch"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        try:
            for path in paths:
                if path not in self._objects:
                    continue
                # Object ids keep newlines and tabs in filenames out of the
                # line-oriented batch protocol, including on older Git versions.
                proc.stdin.write(f"{self._objects[path]}\n".encode("ascii"))
                proc.stdin.flush()
                header = proc.stdout.readline().decode("utf-8", "replace").split()
                if len(header) < 3 or header[1] != "blob":
                    raise GitError(f"could not read blob for {path!r}")
                size = int(header[2])
                if size > max_bytes:
                    remaining = size
                    while remaining:
                        chunk = proc.stdout.read(min(65536, remaining))
                        if not chunk:
                            raise GitError(f"truncated blob for {path!r}")
                        remaining -= len(chunk)
                    proc.stdout.read(1)
                    continue
                data = proc.stdout.read(size)
                if len(data) != size:
                    raise GitError(f"truncated blob for {path!r}")
                proc.stdout.read(1)
                if b"\0" in data[:8000]:
                    continue
                yield path, data.decode("utf-8", "replace")
        finally:
            proc.stdin.close()
            proc.stdout.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    def commit(self, sha):
        """(full sha, message) for a commit reachable from the revision, or None."""
        result = self.git("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}", check=False)
        if result.returncode != 0:
            return None
        full = result.stdout.strip()
        if self.git("merge-base", "--is-ancestor", full, self.revision, check=False).returncode != 0:
            return None
        return full, self.git("log", "-1", "--format=%B", full).stdout
