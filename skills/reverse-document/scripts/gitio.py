"""Read-only git access at one revision. Standard library only."""
import subprocess
from contextlib import contextmanager
from pathlib import Path


class GitError(Exception):
    pass


def file_lines(text):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return lines if lines[-1] else lines[:-1]


class Repo:
    def __init__(self, root, rev="HEAD"):
        self.root = Path(root).resolve()
        self.revision = self.resolve(rev)
        self._files = {}
        self._reader = None
        self._objects = None
        self._symlinks = set()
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
                mode, kind, sha = header.split()
                if kind == "blob":
                    self._objects[path] = sha
                    if mode == "120000":
                        self._symlinks.add(path)
        return list(self._objects)

    def file(self, path):
        """Text of path at the revision, or None when it does not exist there."""
        if path not in self._files:
            if path not in self._objects:
                return None
            if self._reader is None:
                result = self.git("show", self._objects[path], check=False)
                self._files[path] = result.stdout if result.returncode == 0 else None
            else:
                data = self._batch_blob(self._reader, path, max_bytes=None)
                self._files[path] = data.decode("utf-8", "replace") if data is not None else None
        return self._files[path]

    def blob(self, path):
        """Bytes of path at the revision, or None when it does not exist there."""
        self.paths()
        if path not in self._objects:
            return None
        result = subprocess.run(["git", "-C", str(self.root), "show", self._objects[path]], capture_output=True)
        return result.stdout if result.returncode == 0 else None

    @contextmanager
    def _batch_process(self):
        proc = subprocess.Popen(
            ["git", "-C", str(self.root), "cat-file", "--batch"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        try:
            yield proc
        finally:
            proc.stdout.close()
            try:
                proc.stdin.close()
            finally:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

    def _batch_blob(self, proc, path, max_bytes):
        oid = self._objects[path].encode("ascii")
        proc.stdin.write(oid + b"\n")
        proc.stdin.flush()
        header = proc.stdout.readline().split()
        if header == [oid, b"missing"] and max_bytes is None:
            return None
        if len(header) != 3 or header[:2] != [oid, b"blob"] or not header[2].isdigit():
            raise GitError(f"could not read blob for {path!r}")
        size = int(header[2])
        if max_bytes is not None and size > max_bytes:
            remaining = size
            while remaining:
                chunk = proc.stdout.read(min(65536, remaining))
                if not chunk:
                    raise GitError(f"truncated blob for {path!r}")
                remaining -= len(chunk)
            data = None
        else:
            data = proc.stdout.read(size)
            if len(data) != size:
                raise GitError(f"truncated blob for {path!r}")
        if proc.stdout.read(1) != b"\n":
            raise GitError(f"truncated blob for {path!r}")
        return data

    @contextmanager
    def batch_files(self):
        """Serve file() calls against this revision through one Git process."""
        if self._reader is not None:
            yield
            return
        with self._batch_process() as reader:
            self._reader = reader
            try:
                yield
            finally:
                self._reader = None

    def read_many(self, paths, max_bytes=1_000_000, *, regular_only=False):
        """Yield (path, text) for each path at the revision, through one git process."""
        with self.batch_files():
            for path in paths:
                if path in self._objects and not (regular_only and path in self._symlinks):
                    data = self._batch_blob(self._reader, path, max_bytes)
                    if data is not None and b"\0" not in data[:8000]:
                        yield path, data.decode("utf-8", "replace")

    def includes_commit(self, sha):
        return self.git("merge-base", "--is-ancestor", sha, self.revision, check=False).returncode == 0

    def commit(self, sha):
        """(full sha, message) for a commit reachable from the revision, or None."""
        result = self.git("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}", check=False)
        if result.returncode != 0:
            return None
        full = result.stdout.strip()
        if full != self.revision and not self.includes_commit(full):
            return None
        return full, self.git("log", "-1", "--format=%B", full).stdout
