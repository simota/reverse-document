"""Standard-library helpers shared by fixture construction and calibration."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import unicodedata


def write_text(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def write_json(path, data):
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git(repo, *args, date=None, check=True):
    env = os.environ.copy()
    env.update({
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Fixture Maintainer",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Fixture Maintainer",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        "LC_ALL": "C",
    })
    if date:
        env["GIT_AUTHOR_DATE"] = date
        env["GIT_COMMITTER_DATE"] = date
    result = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "-C", str(repo), *args],
        env=env, check=check, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    return result.stdout.decode("utf-8")


def repo_snapshot(repo):
    repo = Path(repo)
    files = [x for x in git(repo, "ls-files", "-z").split("\0") if x]
    return {
        "head": git(repo, "rev-parse", "HEAD").strip(),
        "refs": git(repo, "show-ref").splitlines(),
        "index_entries": git(repo, "ls-files", "--stage").splitlines(),
        "tracked_sha256": {path: sha256(repo / path) for path in sorted(files)},
    }


def deterministic_archive(bundle, target):
    """Archive only the already-audited request + repository directory."""
    bundle, target = Path(bundle), Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
            with tarfile.open(fileobj=zipped, mode="w|", format=tarfile.PAX_FORMAT) as archive:
                for path in sorted(bundle.rglob("*")):
                    info = archive.gettarinfo(str(path), arcname=path.relative_to(bundle).as_posix())
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mtime = 0
                    info.mode = 0o755 if path.is_dir() else 0o644
                    info.pax_headers = {}
                    if path.is_file():
                        with path.open("rb") as source:
                            archive.addfile(info, source)
                    else:
                        archive.addfile(info)


def wrap_unicode(text, width):
    """Conservative display-cell wrapping, preserving all non-newline text."""
    result = []
    for original in text.splitlines():
        line = ""
        units = 0
        for char in original:
            cell = 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
            if units + cell > width and line:
                result.append(line)
                line, units = "", 0
            line += char
            units += cell
        result.append(line)
    return result


def write_pdf(path, text, landscape=False):
    """Write a real uncompressed PDF using the standard Japanese CID font.

    This is for mechanical calibration references, not a rendering-quality oracle.
    Glyph availability and rendering fidelity are deliberately not auto-scored.
    """
    width, height = (842, 595) if landscape else (595, 842)
    size = 16 if landscape else 10
    leading = 24 if landscape else 15
    cells = int((width - 80) / size * 1.8)
    lines = wrap_unicode(text, cells)
    page_lines = int((height - 90) / leading)
    chunks = [lines[i:i + page_lines] for i in range(0, len(lines), page_lines)] or [[""]]
    objects = []

    def add(data):
        objects.append(data.encode("ascii") if isinstance(data, str) else data)
        return len(objects)

    catalog = add("")
    pages = add("")
    font = add("")
    descendant = add("")
    descriptor = add("<< /Type /FontDescriptor /FontName /HeiseiKakuGo-W5 /Flags 4 /FontBBox [-92 -250 1010 922] /ItalicAngle 0 /Ascent 752 /Descent -271 /CapHeight 737 /StemV 80 >>")
    objects[descendant - 1] = f"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /HeiseiKakuGo-W5 /CIDSystemInfo << /Registry (Adobe) /Ordering (Japan1) /Supplement 6 >> /FontDescriptor {descriptor} 0 R /DW 1000 /W [1 95 500] >>".encode()
    cmap_bytes = b"/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n/CMapName /Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n1 beginbfrange\n<0000> <FFFF> <0000>\nendbfrange\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n"
    cmap = add(b"<< /Length " + str(len(cmap_bytes)).encode() + b" >>\nstream\n" + cmap_bytes + b"endstream")
    objects[font - 1] = f"<< /Type /Font /Subtype /Type0 /BaseFont /HeiseiKakuGo-W5 /Encoding /UniJIS-UTF16-H /DescendantFonts [{descendant} 0 R] /ToUnicode {cmap} 0 R >>".encode()
    page_ids = []
    for index, chunk in enumerate(chunks, 1):
        commands = [f"BT /F1 {size} Tf 40 {height - 50} Td {leading} TL"]
        for line in chunk:
            commands.append(f"<{line.encode('utf-16-be').hex()}> Tj T*")
        commands.append("ET")
        footer = f"{index} / {len(chunks)}".encode("utf-16-be").hex()
        commands.append(f"BT /F1 9 Tf 40 25 Td <{footer}> Tj ET")
        content = ("\n".join(commands) + "\n").encode("ascii")
        stream = add(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"endstream")
        page_ids.append(add(f"<< /Type /Page /Parent {pages} 0 R /MediaBox [0 0 {width} {height}] /Resources << /Font << /F1 {font} 0 R >> >> /Contents {stream} 0 R >>"))
    objects[pages - 1] = (f"<< /Type /Pages /Count {len(page_ids)} /Kids [" + " ".join(f"{i} 0 R" for i in page_ids) + "] >>").encode()
    objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages} 0 R >>".encode()
    document = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(document))
        document.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(document)
    document.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        document.extend(f"{offset:010d} 00000 n \n".encode())
    document.extend(f"trailer\n<< /Size {len(objects) + 1} /Root {catalog} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(document)
