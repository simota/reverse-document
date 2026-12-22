#!/usr/bin/env python3
"""Harvest the written record of intent into <out>/evidence/.

    evidence.py harvest <out> --repo <checkout> [--rev REV] [--range A..B]
                        [--path P]... [--max N] [--prs] [--pr N]... [--issue N]...

Writes:
  evidence/meta.json      repository, revision, range and its resolved endpoints, paths, whether gh was used,
                          each #N that could not be fetched, with the error, and under "incomplete" the
                          conversation parts that failed and a history cut at --max
  evidence/commits.jsonl  one commit per line: sha, date, parents, subject, body,
                          files, refs (#N mentioned), revert
  evidence/prs/N.json     a pull request (title, body, comments, reviews, files,
                          linked issues), and prs/N.diff for each --pr
  evidence/issues/N.json  an issue

Pull requests and issues come from the GitHub CLI (`gh`, or $REVERSE_DOCUMENT_GH),
run inside the checkout. Without it the commits are still written and meta.json
says the pull requests were not fetched. Nothing in the checkout is changed.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gitio import GitError, Repo  # noqa: E402
import output  # noqa: E402

REF = re.compile(r"(?<![\w/&])#(\d+)\b")
MERGE = re.compile(r"^Merge pull request #(\d+)")
SQUASH = re.compile(r"\(#(\d+)\)\s*$")
PR_FIELDS = ("number,title,body,url,state,mergedAt,baseRefName,headRefName,"
             "comments,reviews,closingIssuesReferences,files")
ISSUE_FIELDS = "number,title,body,url,state,closedAt,labels,comments"
GIT_MAX_COUNT = 2**31 - 1


def resolve_range(repo, rng):
    if rng:
        if "..." in rng or rng.count("..") != 1:
            raise GitError("--range must be a commit range A..B")
        start, end = rng.split("..", 1)
        start, end = repo.resolve(start), repo.resolve(end)
        if not repo.includes_commit(end):
            raise GitError("the end of --range is not reachable from --rev")
        return start, end
    return None


def log(repo, rng, paths, limit):
    return commit_records(repo, resolve_range(repo, rng), paths, limit)


def commit_records(repo, endpoints, paths, limit):
    # Git messages can contain the old RS/US separators. NUL framing also
    # makes --name-only emit literal paths instead of quoted/escaped names.
    # A leading empty field marks each record; its five metadata fields have
    # fixed positions, followed by nonempty paths up to the next marker.
    fmt = "%x00%H%x00%aI%x00%P%x00%s%x00%b"
    args = ["log", f"--max-count={limit}", "--no-show-signature", "-z", f"--format={fmt}", "--name-only",
            "..".join(endpoints) if endpoints else repo.revision, "--", *paths]
    fields = repo.git(*args).stdout.split("\0")
    offset = 0
    while offset < len(fields) - 1:
        if fields[offset] or len(fields) - offset < 6:
            raise GitError("could not parse the NUL-delimited history")
        sha, date, parents, subject, body = fields[offset + 1:offset + 6]
        offset += 6
        files = []
        while offset < len(fields) and fields[offset]:
            path = fields[offset]
            if not files:
                # The diff starts with one LF after the pretty-printed
                # message. Remove only that LF, preserving path whitespace.
                if not path.startswith("\n"):
                    raise GitError("could not parse changed paths in history")
                path = path[1:]
            files.append(path)
            offset += 1
        text = f"{subject}\n{body}"
        refs = sorted({int(n) for n in REF.findall(text)})
        primary = MERGE.match(subject) or SQUASH.search(subject)
        yield {
            "sha": sha,
            "date": date,
            "parents": parents.split(),
            "subject": subject,
            "body": body.strip(),
            "files": files,
            "refs": refs,
            "pr": int(primary.group(1)) if primary else None,
            "revert": subject.startswith('Revert "'),
        }


def gh(args, cwd):
    exe = os.environ.get("REVERSE_DOCUMENT_GH", "gh")
    try:
        result = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=60)
    except FileNotFoundError:
        return None, "not installed"
    except subprocess.TimeoutExpired:
        return None, "request timed out after 60 seconds"
    except OSError as exc:
        return None, str(exc)
    if result.returncode != 0:
        return None, result.stderr.strip() or f"exit {result.returncode}"
    return result.stdout, None


def collection(endpoint, cwd):
    """Read all REST pages, including gh versions without --slurp."""
    text, error = gh(["api", "--paginate", endpoint], cwd)
    if text is None:
        return None, error
    decoder, entries, offset = json.JSONDecoder(), [], 0
    try:
        while offset < len(text):
            if text[offset].isspace():
                offset += 1
                continue
            page, offset = decoder.raw_decode(text, offset)
            if not isinstance(page, list) or any(not isinstance(item, dict) for item in page):
                return None, "expected an array of objects from the GitHub API"
            entries.extend(page)
    except ValueError as exc:
        return None, f"invalid JSON from the GitHub API: {exc}"
    if not text.strip():
        return None, "empty response from the GitHub API"
    return entries, None


def archive_output(out, repo_root=None):
    """Validate every existing archive destination before replacing any evidence."""
    out = output.directory(out, repo_root)
    for name in ("commits.jsonl", "meta.json"):
        output.file(out / name)
    for name in ("prs", "issues"):
        folder = output.directory(out / name)
        for path in folder.glob("*"):
            if path.suffix.lower() in (".json", ".diff"):
                output.file(path)
    return out


def fetch(number, cwd, out, want_diff=False, kind=None, incomplete=None, repo_root=None):
    """Fetch #number as a pull request, else as an issue: ('pr' | 'issue' | None, error)."""
    if repo_root is None:
        repo_root = output.checkout(cwd)
    return _fetch(number, cwd, archive_output(out, repo_root), want_diff, kind, incomplete)


def _fetch(number, cwd, out, want_diff=False, kind=None, incomplete=None):
    """Fetch into an archive already preflighted by fetch() or harvest()."""
    if type(number) is not int or number <= 0:
        raise ValueError("issue and pull request numbers must be positive integers")
    error = None
    incomplete = incomplete if incomplete is not None else []

    def enrich(data, key, endpoint):
        entries, why = collection(f"repos/{{owner}}/{{repo}}/{endpoint}?per_page=100", cwd)
        if entries is None:
            incomplete.append({"number": number, "part": key, "error": why})
        else:
            data[key] = entries

    def view(args):
        text, why = gh(args, cwd)
        if text is None:
            return None, why
        try:
            data = json.loads(text)
        except ValueError as exc:
            return None, f"invalid JSON from gh: {exc}"
        if not isinstance(data, dict) or data.get("number") != number:
            return None, "gh returned an unexpected issue or pull request"
        return data, None

    if kind in (None, "pr"):
        data, error = view(["pr", "view", str(number), "--json", PR_FIELDS])
        if data is not None:
            enrich(data, "comments", f"issues/{number}/comments")
            enrich(data, "reviews", f"pulls/{number}/reviews")
            enrich(data, "reviewComments", f"pulls/{number}/comments")
            data["harvestedAt"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            write_json(out / "prs" / f"{number}.json", data)
            if want_diff:
                diff, why = gh(["pr", "diff", str(number)], cwd)
                if diff is not None:
                    (out / "prs" / f"{number}.diff").write_text(diff, encoding="utf-8")
                else:
                    incomplete.append({"number": number, "part": "diff", "error": why})
            return "pr", None
    if kind in (None, "issue"):
        data, error = view(["issue", "view", str(number), "--json", ISSUE_FIELDS])
        if data is not None:
            enrich(data, "comments", f"issues/{number}/comments")
            data["harvestedAt"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            write_json(out / "issues" / f"{number}.json", data)
            return "issue", None
    return None, error


def write_json(path, data):
    path = output.file(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def harvest(args):
    try:
        repo = Repo(args.repo, args.rev)
        destination = output.directory(args.out, repo.root)
        out = archive_output(destination / "evidence")
    except (GitError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.max <= 0 or any(n <= 0 for n in args.pr + args.issue):
        print("error: --max, --pr and --issue must be positive", file=sys.stderr)
        return 2
    try:
        endpoints = resolve_range(repo, args.range)
        commits = list(commit_records(repo, endpoints, args.path, min(args.max + 1, GIT_MAX_COUNT)))
    except (GitError, ValueError) as exc:
        print(f"error: could not read history: {exc}", file=sys.stderr)
        return 2
    cut = len(commits) > args.max
    del commits[args.max:]
    out.mkdir(parents=True, exist_ok=True)
    with (out / "commits.jsonl").open("w", encoding="utf-8") as fh:
        for c in commits:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")

    meta = {"repo": str(repo.root), "revision": repo.revision, "range": args.range,
            "paths": args.path, "commits": len(commits), "gh": "not requested",
            "harvested_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "fetched": {"prs": [], "issues": []}, "not_found": [], "incomplete": []}
    if cut:
        meta["incomplete"].append({"part": "commits",
                                   "error": f"stopped at --max {args.max}; older commits were not read"})
    if endpoints:
        meta["range_start"], meta["range_end"] = endpoints
    wanted = {n: "pr" for n in args.pr}
    wanted.update({n: "issue" for n in args.issue})
    if args.prs:
        for c in commits:
            for n in c["refs"]:
                wanted.setdefault(n, None)
        if not wanted:
            meta["gh"] = "not used; the commits read mention no #N"
    if wanted:
        probe, why = gh(["--version"], repo.root)
        if probe is None:
            meta["gh"] = f"unavailable ({why}); pull requests and issues not fetched"
            print(f"warning: gh {why}; wrote commits only", file=sys.stderr)
        else:
            meta["gh"] = "used"
            linked = set()
            for n, kind in sorted(wanted.items()):
                got, error = _fetch(n, repo.root, out, want_diff=n in args.pr, kind=kind,
                                    incomplete=meta["incomplete"])
                if got is None:
                    meta["not_found"].append({"number": n, "error": error})
                    continue
                meta["fetched"][f"{got}s"].append(n)
                if got == "pr":
                    pr = json.loads((out / "prs" / f"{n}.json").read_text(encoding="utf-8"))
                    linked.update(i["number"] for i in pr.get("closingIssuesReferences") or [])
            for n in sorted(linked - set(meta["fetched"]["issues"])):
                got, error = _fetch(n, repo.root, out, kind="issue", incomplete=meta["incomplete"])
                if got:
                    meta["fetched"]["issues"].append(n)
                else:
                    meta["not_found"].append({"number": n, "error": error})
    write_json(out / "meta.json", meta)
    for miss in meta["not_found"]:
        print(f"warning: #{miss['number']} not fetched: {miss['error']}", file=sys.stderr)
    for miss in meta["incomplete"]:
        part = f"#{miss['number']} {miss['part']}" if "number" in miss else miss["part"]
        print(f"warning: {part} incomplete: {miss['error']}", file=sys.stderr)
    print(f"{len(commits)} commits, {len(meta['fetched']['prs'])} pull requests, "
          f"{len(meta['fetched']['issues'])} issues at {repo.revision[:12]} -> {out}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("harvest")
    h.add_argument("out")
    h.add_argument("--repo", required=True)
    h.add_argument("--rev", default="HEAD")
    h.add_argument("--range", help="commit range A..B (default: all history up to --rev)")
    h.add_argument("--path", action="append", default=[])
    h.add_argument("--max", type=int, default=5000, help="read at most this many commits, newest first (default: 5000)")
    h.add_argument("--prs", action="store_true", help="fetch every #N the commits mention")
    h.add_argument("--pr", type=int, action="append", default=[], help="fetch this pull request and its diff")
    h.add_argument("--issue", type=int, action="append", default=[])
    args = parser.parse_args(argv)
    return harvest(args)


if __name__ == "__main__":
    sys.exit(main())
