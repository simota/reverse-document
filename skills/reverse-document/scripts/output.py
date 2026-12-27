"""Preflight output paths before any restoration file is written or removed.

The documented checkout is read-only. Existing output trees must contain no
symlinks, special files or multiply linked files. Ancestors of the chosen root
are resolved, so system aliases such as macOS's /tmp remain usable. These
checks protect existing layouts, not concurrent changes by another process.
"""
import os
from pathlib import Path
import stat
import subprocess


def checkout(path):
    """Return the Git worktree containing path, or None outside a worktree."""
    result = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"], capture_output=True)
    return (Path(os.fsdecode(result.stdout).removesuffix("\n")).resolve()
            if result.returncode == 0 else None)


_known = {}


def _known_checkout(root):
    """checkout(root), asked of Git once: one render checks its output tree several times.

    Only a found worktree is kept. A repository created later is still noticed.
    """
    if root not in _known:
        found = checkout(root)
        if found is None:
            return None
        _known[root] = found
    return _known[root]


def _repositories(repo):
    if repo is None:
        return []
    values = repo if isinstance(repo, (list, tuple, set)) else [repo]
    roots = []
    for value in values:
        if not value:
            continue
        root = Path(value if isinstance(value, (str, os.PathLike)) else value.root).resolve()
        # A caller may identify the checkout by one of its subdirectories.
        # Keep the declared root too when the checkout is temporarily absent.
        roots.append(root)
        actual = _known_checkout(root)
        if actual is not None:
            roots.append(actual)
    return set(roots)


def _outside(path, repositories, *, directory=False):
    for repo in repositories:
        if path.is_relative_to(repo):
            raise ValueError(f"output {path} is inside the checkout {repo}; use an output path outside it")
        if directory and repo.is_relative_to(path):
            raise ValueError(f"output {path} contains the checkout {repo}; use a separate output directory")


def _ordinary(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode):
        raise ValueError(f"output {path} is a symbolic link")
    if stat.S_ISREG(info.st_mode):
        if info.st_nlink > 1:
            raise ValueError(f"output {path} has multiple hard links")
    elif not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"output {path} is not a regular file or directory")
    return info.st_mode


def directory(path, repo=None):
    """Check a whole output tree before the first mutation; return its real root."""
    path = Path(path).absolute()
    mode = _ordinary(path)
    if mode is not None and not stat.S_ISDIR(mode):
        raise ValueError(f"output {path} is not a directory")
    path = path.resolve()
    _outside(path, _repositories(repo), directory=True)
    if mode is None:
        return path

    def fail(error):
        raise error

    for parent, directories, files in os.walk(path, followlinks=False, onerror=fail):
        for name in directories + files:
            _ordinary(Path(parent) / name)
    return path


def file(path, repo=None):
    """Check a single fragment/output file without scanning its sibling files."""
    path = Path(path).absolute()
    mode = _ordinary(path)
    if mode is not None and not stat.S_ISREG(mode):
        raise ValueError(f"output {path} is not a regular file")
    path = path.resolve()
    _outside(path, _repositories(repo))
    return path


def filename(value):
    """A generated filename is one component, never a model-provided path."""
    if (not isinstance(value, str) or not value or value in (".", "..")
            or any(character in value for character in ("/", "\\", "\0"))):
        raise ValueError(f"unsafe output filename {value!r}")
    return value
