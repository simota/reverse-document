"""Read-only self-specification inputs for exercising the real reader.

Unlike the synthetic shop fixtures, every claim here cites reverse-document's
own recorded purpose or implementation. Pass a pinned baseline revision
(upstream 967e10c979f645260c586c2633e6faf394b5004a or an identical snapshot).
The documented tree is read through gitio.Repo and is never changed. Current
generator code may render the resulting inputs independently for comparison.

Only exact, whitespace-normalized quotes are accepted. If a cited range moved,
the same quote must occur uniquely in its original file; missing or ambiguous
evidence fails before output is written. This is not permission to update a
claim to fit changed code. Rendering, the gate, and browser checks belong to
the caller.
"""
import json
from pathlib import Path
import re
import shutil
import sys

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "reverse-document" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import ledger
from gitio import Repo, file_lines


INPUTS = Path(__file__).with_name("fixtures") / "reader-actual"
BASE_REVISION = "967e10c979f645260c586c2633e6faf394b5004a"
LOCATION = re.compile(r"^(?P<path>.+):(?P<start>\d+)(?:-(?P<end>\d+))?$")
INVENTORY_QUOTES = {
    "I-001": 'm = sub.add_parser("merge")',
    "I-002": 'r = sub.add_parser("render")',
    "I-003": 'c = sub.add_parser("check")',
    "I-004": 'def page(data, docs, svgs, t, titles, stamp, grade_order, edition="screen", issued=None, images=None, delta=None,',
    "I-005": 'def print_page(meta, sections, t, titles, stamp, issued, pal=None, logo=None, context_figure=""):',
    "I-006": 'contents.append(f\'<li><a href="#slide-{i}"><span class="pg">{i:02}</span>{esc(heading)}</a></li>\')',
}


def _location(tree, ref, quote):
    """Verify a location; relocate an unchanged quote only when unambiguous."""
    match = LOCATION.fullmatch(ref)
    if match is None or not quote.strip():
        raise ValueError(f"Invalid reader fixture citation: {ref!r}")
    path = match["path"]
    content = tree.file(path)
    if content is None:
        raise ValueError(f"Reader fixture source is missing at {tree.revision}: {path}")
    lines = file_lines(content)
    start, end = int(match["start"]), int(match["end"] or match["start"])
    if 1 <= start <= end <= len(lines) and ledger.norm(quote) in ledger.norm("\n".join(lines[start - 1:end])):
        return ref
    text = "\n".join(lines)
    pattern = r"\s+".join(re.escape(word) for word in quote.split())
    matches = list(re.finditer(pattern, text))
    if len(matches) != 1:
        raise ValueError(
            f"Reader fixture citation {ref} has {len(matches)} exact matches at {tree.revision}; "
            "use the pinned baseline or review the fixture evidence explicitly"
        )
    found = matches[0]
    first = text.count("\n", 0, found.start()) + 1
    last = text.count("\n", 0, found.end() - 1) + 1
    return f"{path}:{first}" + (f"-{last}" if last != first else "")


def make_actual(out, repo, revision):
    """Write validated inputs at a new external out directory; return its Path.

    No render/check is performed here, so callers can compare the same pinned
    evidence through baseline and current generators. All sources and inventory
    locations are checked against Git blobs before creating any output file.
    """
    tree = Repo(repo, revision)
    fragments = [json.loads((INPUTS / name).read_text(encoding="utf-8"))
                 for name in ("core.json", "viewing.json")]
    core, viewing = fragments
    core["meta"].update(repo=str(tree.root), revision=tree.revision)
    for fragment in fragments:
        for source in fragment.get("sources", []):
            source["ref"] = _location(tree, source["ref"], source["quote"])
    for item in core["inventory"]:
        item["where"] = _location(tree, item["where"], INVENTORY_QUOTES[item["id"]])

    out = Path(out).resolve()
    if out.exists():
        raise ValueError(f"Reader fixture output must be new: {out}")
    ledger.output.directory(out, tree.root)
    out.mkdir(parents=True)
    fragment_paths = []
    try:
        for index, fragment in enumerate(fragments):
            path = out / f"reader-input-{index}.json"
            path.write_text(json.dumps(fragment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            fragment_paths.append(path)
        ledger.merge(out / "ledger.json", fragment_paths)
    finally:
        for path in fragment_paths:
            path.unlink()
    shutil.copytree(INPUTS / "spec", out / "spec")
    shutil.copy2(INPUTS / "deck.md", out / "deck.md")
    return out
