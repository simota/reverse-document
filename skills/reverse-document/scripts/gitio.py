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

    def git(self, *args, check=True):
        result = subprocess.run(
            ["git", "-C", str(self.root), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if check and result.returncode != 0:
            raise GitError(f"git {' '.join(args)}: {result.stderr.strip()}")
        return result

    def resolve(self, rev):
        result = self.git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False)
        if result.returncode != 0:
            raise GitError(f"{rev} is not a commit in {self.root}")
        return result.stdout.strip()

    def paths(self):
        out = self.git("ls-tree", "-r", "-z", "--name-only", self.revision).stdout
        return [p for p in out.split("\0") if p]

    def file(self, path):
        """Text of path at the revision, or None when it does not exist there."""
        if path not in self._files:
            result = self.git("show", f"{self.revision}:{path}", check=False)
            self._files[path] = result.stdout if result.returncode == 0 else None
        return self._files[path]

    def blob(self, path):
        """Bytes of path at the revision, or None when it does not exist there."""
        result = subprocess.run(["git", "-C", str(self.root), "show", f"{self.revision}:{path}"], capture_output=True)
        return result.stdout if result.returncode == 0 else None

    def read_many(self, paths, max_bytes=1_000_000):
        """Yield (path, text) for each path at the revision, through one git process."""
        proc = subprocess.Popen(
            ["git", "-C", str(self.root), "cat-file", "--batch"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        try:
            for path in paths:
                proc.stdin.write(f"{self.revision}:{path}\n".encode("utf-8"))
                proc.stdin.flush()
                header = proc.stdout.readline().decode("utf-8", "replace").split()
                if len(header) < 3 or header[1] != "blob":
                    continue
                size = int(header[2])
                data = proc.stdout.read(size)
                proc.stdout.read(1)
                if size > max_bytes or b"\0" in data[:8000]:
                    continue
                yield path, data.decode("utf-8", "replace")
        finally:
            proc.stdin.close()
            proc.wait()
            proc.stdout.close()

    def commit(self, sha):
        """(full sha, message) for a commit reachable from the revision, or None."""
        result = self.git("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}", check=False)
        if result.returncode != 0:
            return None
        full = result.stdout.strip()
        if self.git("merge-base", "--is-ancestor", full, self.revision, check=False).returncode != 0:
            return None
        return full, self.git("log", "-1", "--format=%B", full).stdout
