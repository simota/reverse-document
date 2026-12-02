"""Diagrams drawn from the ledger's model, as self-contained SVG.

context  the system in the middle, people on the left, external systems on the right;
         a long interaction wraps above its arrow
er       entities with their columns, references drawn with crow's-foot ends
screens  screen transitions, left to right in the order a user reaches them
machine  one state machine

Screens and states that no transition joins (an admin flow beside the user's)
are drawn in bands of their own, one under the other. A line to the next or the
previous column runs through the gap between them, which is widened to hold its
label, and meets its box at its own point on the side; a box that many lines meet
grows to spread them, and a label sits by the end where fewer lines meet. Each
label stays inside the drawing and moves up or down until it clears every box,
every arrowhead and every other label.

Every box and arrow is drawn in the style of its evidence: solid for stated or
pinned, dashed amber for implemented only or inferred, red for a conflict with
intent, dotted grey for something no source records; arrowheads and crow's-feet take
the colour of their line, and a line's dash means nothing but its evidence (a return
message has an open arrowhead instead). Text is always escaped and
the drawings run no script.
"""
import html
import re
import unicodedata

FONT = '-apple-system,BlinkMacSystemFont,"Hiragino Sans","Noto Sans JP","Noto Sans CJK JP","Yu Gothic UI","Segoe UI",sans-serif'
INK, MUTED, AMBER, RED, GREY = "#16191f", "#5f6775", "#a15c00", "#b42318", "#8b929c"
ACCENT, ACCENT_SOFT, LINE = "#2f5bd3", "#eef2fd", "#cfd4dc"


def theme(accent=ACCENT, soft=ACCENT_SOFT):
    """Set the colour of the neutral boxes, keys and step numbers; the evidence colours never change."""
    global STYLE
    STYLE = style(accent, soft)


def style(ACCENT, ACCENT_SOFT):
    return f""".rd{{font:14px {FONT};background:#fff}}.rd .legend-band{{fill:#f5f6fa;stroke:#e1e3ec}}
.rd .box{{fill:#fff;stroke:#4b5563;stroke-width:1.4}}.rd .head{{fill:{ACCENT_SOFT}}}.rd .system>.box{{fill:{ACCENT_SOFT};stroke:{ACCENT};stroke-width:1.8}}
.rd .unrecorded>.box{{stroke:{AMBER};stroke-dasharray:6 4;fill:#fffbf3}}.rd .conflict>.box{{stroke:{RED};stroke-width:2.4;fill:#fff7f6}}
.rd .gap>.box{{stroke:{GREY};stroke-dasharray:2 3;fill:#f6f7f8}}.rd .gap .title{{fill:#4b5563}}
.rd .title{{font-weight:700;fill:{INK}}}.rd .sub{{fill:{MUTED};font-size:12px}}.rd .row{{fill:{INK};font-size:13px}}
.rd .key{{fill:{ACCENT};font-size:12px;font-weight:800;letter-spacing:.04em}}.rd .key.fk{{fill:{AMBER}}}.rd .sep{{stroke:#e3e6eb}}
.rd .edge path{{fill:none;stroke:#4b5563;stroke-width:1.5}}.rd .edge.unrecorded path{{stroke:{AMBER};stroke-dasharray:6 4}}
.rd .edge.conflict path{{stroke:{RED};stroke-width:2.2}}.rd .edge.gap path{{stroke:{GREY};stroke-dasharray:2 3}}
.rd .label{{font-size:12.5px;fill:{INK};paint-order:stroke;stroke:#fff;stroke-width:5px;stroke-linejoin:round}}
.rd .num{{fill:{ACCENT}}}.rd .numtext{{fill:#fff;font-size:12px;font-weight:700}}
.rd .system .title{{fill:{ACCENT}}}.rd a:focus-visible .box{{stroke-width:3}}
.rd .lifeline{{stroke:{LINE};stroke-dasharray:5 5}}
.rd .dot{{fill:{INK}}}.rd .legend{{font-size:12px;fill:{MUTED}}}"""


STYLE = style(ACCENT, ACCENT_SOFT)
PAD, GAP, VGAP, LEGEND_H = 24, 120, 36, 36


def esc(value):
    return html.escape(str(value), quote=True)


def width(text, size=14):
    cells = sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1
                for c in str(text))
    return cells * size * 0.56


EVIDENCE = {"stated": "#4b5563", "unrecorded": AMBER, "conflict": RED, "gap": GREY}


def _markers(prefix):
    """Arrowheads and crow's-feet in the colour of each kind of evidence, so an end never reads stronger than its line."""
    prefix = esc(prefix)
    out = []
    for cls, colour in EVIDENCE.items():
        out.append(f'<marker id="{prefix}-arrow-{cls}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="10" markerHeight="10" '
                   f'markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{colour}"/></marker>'
                   f'<marker id="{prefix}-open-{cls}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="11" markerHeight="11" '
                   f'markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M1,1 L9,5 L1,9" fill="none" '
                   f'stroke="{colour}" stroke-width="1.6"/></marker>'
                   f'<marker id="{prefix}-many-{cls}" viewBox="0 0 14 14" refX="14" refY="7" markerWidth="14" markerHeight="14" '
                   f'markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M0,7 L14,0 M0,7 L14,7 M0,7 L14,14" '
                   f'fill="none" stroke="{colour}" stroke-width="1.5"/></marker>'
                   f'<marker id="{prefix}-one-{cls}" viewBox="0 0 14 14" refX="14" refY="7" markerWidth="14" markerHeight="14" '
                   f'markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M8,0 L8,14 M0,7 L14,7" '
                   f'fill="none" stroke="{colour}" stroke-width="1.5"/></marker>')
    return "".join(out)


def _open(w, h, title, prefix, stamp):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" class="rd" width="{w:.0f}" height="{h:.0f}" '
            f'viewBox="0 0 {w:.0f} {h:.0f}" role="img" aria-label="{esc(title)}">',
            f"<title>{esc(title)}</title>", stamp, f"<style>{STYLE}</style>",
            "<defs>" + _markers(prefix) +
            f'<pattern id="{esc(prefix)}-grid" width="16" height="16" patternUnits="userSpaceOnUse">'
            '<circle cx="1" cy="1" r=".8" fill="#d6d9e4"/></pattern></defs>',
            f'<rect width="{w:.0f}" height="{h:.0f}" fill="#fff"/>'
            f'<rect width="{w:.0f}" height="{h:.0f}" fill="url(#{esc(prefix)}-grid)"/>']


def _legend(y, t, drawn):
    """The key to the line kinds the drawing uses, from the classes in the drawn parts."""
    used = set(re.findall(r'class="(?:edge )?(stated|unrecorded|conflict|gap)"', "".join(drawn)))
    parts, x = [f'<g class="legend" transform="translate({PAD},{y:.0f})">'], 0
    if used:
        parts.append(f'<rect class="legend-band" x="{-PAD}" y="-7" width="100%" height="{LEGEND_H + 7}"/>')
    for cls, key in (("stated", "legend_stated"), ("unrecorded", "legend_unrecorded"),
                     ("conflict", "legend_conflict"), ("gap", "legend_gap")):
        if cls not in used:
            continue
        parts.append(f'<g class="edge {cls}"><path d="M{x},6 h28"/></g>'
                     f'<text class="legend" x="{x + 34}" y="10">{esc(t[key])}</text>')
        x += 54 + width(t[key], 12)
    parts.append("</g>")
    return "".join(parts), x + PAD * 2


def _bezier_mid(p0, p1, p2, p3):
    return ((p0[0] + 3 * p1[0] + 3 * p2[0] + p3[0]) / 8, (p0[1] + 3 * p1[1] + 3 * p2[1] + p3[1]) / 8)

AFTER = set(" 、・，」）をのではへ")
BEFORE = set("「（")


def wrap(text, limit, size=12.5):
    """Lines of text no wider than limit, broken at the last space, punctuation, bracket or particle that fits,
    so a word is not split and an opening bracket starts its line."""
    lines, line = [], ""
    for ch in str(text or ""):
        if line and width(line + ch, size) > limit:
            cuts = [i + 1 for i, c in enumerate(line) if c in AFTER] + [i for i, c in enumerate(line) if c in BEFORE]
            cut = max([i for i in cuts if len(line) // 2 < i < len(line) or (i == len(line) and ch not in "」）、。")]
                      or [len(line)])
            lines.append(line[:cut].rstrip())
            line = line[cut:].lstrip()
        line += ch
    return lines + [line] if line else lines


def _label(x, y, text):
    return f'<text class="label" x="{x:.0f}" y="{y:.0f}" text-anchor="middle">{esc(text)}</text>' if text else ""


def layered(nodes, edges, gaps=None):
    """Place nodes in columns by longest path from the roots; returns {id: (x, y)}, width, height, columns.

    gaps widens the space after a column (by its index) beyond GAP."""
    order = [n["id"] for n in nodes]
    size = {n["id"]: (n["w"], n["h"]) for n in nodes}
    succ = {i: [] for i in order}
    indeg = dict.fromkeys(order, 0)
    for s, d in edges:
        if s != d and d not in succ[s]:
            succ[s].append(d)
            indeg[d] += 1
    color, post, back = {}, [], set()
    for root in [i for i in order if indeg[i] == 0] + order:
        if root in color:
            continue
        color[root] = 1
        stack = [(root, iter(succ[root]))]
        while stack:
            u, it = stack[-1]
            for v in it:
                if color.get(v) == 1:
                    back.add((u, v))
                elif v not in color:
                    color[v] = 1
                    stack.append((v, iter(succ[v])))
                    break
            else:
                color[u] = 2
                post.append(u)
                stack.pop()
    rank = dict.fromkeys(order, 0)
    for u in reversed(post):
        for v in succ[u]:
            if (u, v) not in back:
                rank[v] = max(rank[v], rank[u] + 1)
    columns = [[] for _ in range(max(rank.values(), default=0) + 1)]
    for i in order:
        columns[rank[i]].append(i)
    for c in range(1, len(columns)):
        prev = {n: k for k, n in enumerate(columns[c - 1])}
        def centre(n, prev=prev):
            parents = [prev[s] for s, d in edges if d == n and s in prev]
            return sum(parents) / len(parents) if parents else len(prev)
        columns[c].sort(key=centre)
    heights = [sum(size[n][1] for n in col) + VGAP * (len(col) - 1) for col in columns]
    tallest = max(heights, default=0)
    space = [max(GAP, (gaps or {}).get(c, 0)) for c in range(len(columns))]
    pos, x = {}, PAD
    for col, h, after in zip(columns, heights, space):
        y = PAD + (tallest - h) / 2
        for n in col:
            pos[n] = (x, y)
            y += size[n][1] + VGAP
        x += max((size[n][0] for n in col), default=0) + after
    return pos, x - space[-1] + PAD, tallest + PAD * 2, {n: rank[n] for n in order}


def _route(a, b, span, k, depth, ceiling, ports=None):
    """Path, label point and extent for an edge from box a to box b.

    span is how many columns the edge moves: 1 runs across to the next column and
    -1 back to the previous one, each through the gap between them; more arcs over
    the top so it does not cross the boxes between; 0 or further back loops
    underneath (k keeps the arcs and loops apart). For 1 and -1, ports are the right edge of a's column and the left
    edge of b's (for -1, the left of a's and the right of b's), the heights where
    the line leaves a and meets b, which end its label sits by ("from", "to" or
    "mid") and the label's width: it runs level along its box's row until it leaves
    the column, so it never crosses a box stacked above or below.
    """
    (ax, ay, aw, ah), (bx, by, bw, bh) = a, b
    if a == b:
        x0, x1, top = ax + aw * 0.65, ax + aw * 0.35, ay - 34 - 14 * k
        return f"M{x0:.0f},{ay:.0f} C{x0:.0f},{top:.0f} {x1:.0f},{top:.0f} {x1:.0f},{ay:.0f}", (ax + aw / 2, top + 8), top
    if span > 1:
        p0, p3 = (ax + aw / 2, ay), (bx + bw / 2, by)
        high = ceiling - 30 - 18 * k
        mx, my = _bezier_mid(p0, (p0[0], high), (p3[0], high), p3)
        return (f"M{p0[0]:.0f},{p0[1]:.0f} C{p0[0]:.0f},{high:.0f} {p3[0]:.0f},{high:.0f} {p3[0]:.0f},{p3[1]:.0f}",
                (mx, my - 6), high)
    if span in (1, -1):
        out, into, y0, y3, anchor, lw = ports
        p0, p3 = ((ax + aw, y0), (bx, y3)) if span == 1 else ((ax, y0), (bx + bw, y3))
        q0, q3 = (out, p0[1]), (into, p3[1])
        dx = (q3[0] - q0[0]) / 2
        q1, q2 = (q0[0] + dx, q0[1]), (q3[0] - dx, q3[1])
        mx, my = _bezier_mid(q0, q1, q2, q3)
        if anchor == "from":
            mx, my = q0[0] + span * (lw / 2 + 6), q0[1]
        elif anchor == "to":
            mx, my = q3[0] - span * (lw / 2 + 12), q3[1]
        tail = f" L{p3[0]:.0f},{p3[1]:.0f}" if round(p3[0]) != round(q3[0]) else ""
        return (f"M{p0[0]:.0f},{p0[1]:.0f} L{q0[0]:.0f},{q0[1]:.0f} C{q1[0]:.0f},{q1[1]:.0f} {q2[0]:.0f},{q2[1]:.0f} "
                f"{q3[0]:.0f},{q3[1]:.0f}{tail}", (mx, my - 6 if span == 1 else my + 16), None)
    # A loop leaves a's bottom and meets b's bottom. When a box sits below an end in its column (ports: the x
    # outside that column, beyond a's right or b's left), the line runs round the column's outer side instead, so it
    # neither crosses that box nor the gaps between columns where the other lines and their labels are.
    out, into = ports or (None, None)
    low = depth + 30 + 18 * k
    if out is None and into is None:
        p0, p3 = (ax + aw / 2, ay + ah), (bx + bw / 2, by + bh)
        mx, my = _bezier_mid(p0, (p0[0], low), (p3[0], low), p3)
        return (f"M{p0[0]:.0f},{p0[1]:.0f} C{p0[0]:.0f},{low:.0f} {p3[0]:.0f},{low:.0f} {p3[0]:.0f},{p3[1]:.0f}",
                (mx, my + 4), low)
    r, ya, yb = 20, ay + ah / 2, by + bh / 2
    if out is not None:
        xs, path = out, f"M{ax + aw:.0f},{ya:.0f} L{out:.0f},{ya:.0f} "
    else:
        xs, path = ax + aw / 2, f"M{ax + aw / 2:.0f},{ay + ah:.0f} "
    xe = into if into is not None else bx + bw / 2
    path += (f"L{xs:.0f},{low - r:.0f} Q{xs:.0f},{low:.0f} {xs - r:.0f},{low:.0f} L{xe + r:.0f},{low:.0f} "
             f"Q{xe:.0f},{low:.0f} {xe:.0f},{low - r:.0f} ")
    path += f"L{into:.0f},{yb:.0f} L{bx:.0f},{yb:.0f}" if into is not None else f"L{xe:.0f},{by + bh:.0f}"
    return path, ((xs + xe) / 2, low + 4), low


def _covered(nid, box, rank, nodes):
    """Whether another box of nid's column sits below it, so a line dropped from its bottom would cross that box."""
    x, y, w, _ = box[nid]
    return any(rank[n["id"]] == rank[nid] and n["id"] != nid and not n.get("dot")
               and box[n["id"]][1] > y and box[n["id"]][0] < x + w and box[n["id"]][0] + box[n["id"]][2] > x
               for n in nodes)


def _groups(nodes, edges):
    """The nodes joined by edges, group by group, in the order each group's first node is listed."""
    root = {n["id"]: n["id"] for n in nodes}

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i
    for e in edges:
        root[find(e["from"])] = find(e["to"])
    groups = {}
    for n in nodes:
        groups.setdefault(find(n["id"]), []).append(n)
    return list(groups.values())


def _overlaps(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


FLOW_LABEL = 180


def _label_width(text):
    return max([width(line, 12.5) for line in wrap(text, FLOW_LABEL)] or [0]) + 8


def _label_lines(x, y, lines):
    if len(lines) == 1:
        return _label(x, y, lines[0])
    return (f'<text class="label" x="{x:.0f}" y="{y:.0f}" text-anchor="middle">'
            + "".join(f'<tspan x="{x:.0f}" dy="{0 if n == 0 else LINE_H}">{esc(line)}</tspan>' for n, line in enumerate(lines))
            + "</text>")


def _trace(path):
    """Points along an SVG path of M, L, C and Q commands, close enough together to tell what the line passes."""
    points, at = [], None
    for op, args in re.findall(r"([MLCQ])([^MLCQ]*)", path):
        xy = [tuple(map(float, pair)) for pair in re.findall(r"(-?[\d.]+),(-?[\d.]+)", args)]
        if op != "M":
            ctrl = [at] + xy
            for n in range(1, 21):
                u = n / 20
                if op == "L":
                    points.append((at[0] + (xy[0][0] - at[0]) * u, at[1] + (xy[0][1] - at[1]) * u))
                else:
                    while len(ctrl) > 1:
                        ctrl = [(a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u) for a, b in zip(ctrl, ctrl[1:])]
                    points.append(ctrl[0])
                    ctrl = [at] + xy
        at = xy[-1]
        points.append(at)
    return points


def _place_labels(labels, boxes, right):
    """Each label kept between 0 and right and moved up or down to the nearest spot clear of the boxes and the
    labels placed before it, and where there is one, of its own line too, which a label across it would hide."""
    placed, out = [], []
    for x, y, text, line in labels:
        if not text:
            continue
        lines = wrap(text, FLOW_LABEL)
        w, h = _label_width(text), 17 + LINE_H * (len(lines) - 1)
        x = min(max(x, w / 2), right - w / 2)
        spots = [(dy, (x - w / 2, y + dy - 13, w, h)) for dy in (0, -14, 14, -28, 28, -42, 42, -56, 56)]
        clear = [(dy, rect) for dy, rect in spots if not any(_overlaps(rect, o) for o in boxes + placed)]
        off = [(dy, rect) for dy, rect in clear if not any(_overlaps(rect, (px, py, 0, 0)) for px, py in line)]
        dy, rect = (off or clear or spots)[0]
        placed.append(rect)
        out.append((_label_lines(x, y + dy, lines), rect))
    return out


PORT_GAP = 14


def _ends(edges, rank):
    """Each end of an edge to the next or previous column: (edge index, end, node, other node, side, forward)."""
    for i, e in enumerate(edges):
        span = rank[e["to"]] - rank[e["from"]]
        if span in (1, -1):
            for end, node, other in (("from", e["from"], e["to"]), ("to", e["to"], e["from"])):
                yield i, end, node, other, "right" if (end == "from") == (span == 1) else "left", span == 1


def _crowd(edges, rank):
    """How many lines meet each side of each box: {(node, side): count}."""
    count = {}
    for _, _, node, _, side, _ in _ends(edges, rank):
        count[(node, side)] = count.get((node, side), 0) + 1
    return count


def _ports(edges, box, rank):
    """Where each edge to the next or previous column meets the side of its box: the edges on one side are
    spread over it in the order of the other end's height, so lines into and out of one box do not cross."""
    sides = {}
    for i, end, node, other, side, forward in _ends(edges, rank):
        ox, oy, ow, oh = box[other]
        sides.setdefault((node, side), []).append((oy + oh / 2, not forward, i, end))
    port = {}
    for (node, _), ends in sides.items():
        _, y, _, h = box[node]
        for n, (_, _, i, end) in enumerate(sorted(ends)):
            port[(i, end)] = y + h * (n + 1) / (len(ends) + 1)
    return port


def _band(nodes, edges, prefix, draw_node):
    """One group of connected nodes: its drawing with its top at 0, its width and its height."""
    pairs = [(e["from"], e["to"]) for e in edges]
    rank = layered(nodes, pairs)[3]
    crowd = _crowd(edges, rank)
    nodes = [n if n.get("dot") else {**n, "h": max(n["h"], PORT_GAP * (1 + max(crowd.get((n["id"], "left"), 0),
                                                                                 crowd.get((n["id"], "right"), 0))))}
             for n in nodes]
    gaps = {}
    for e in edges:
        if e.get("label") and abs(rank[e["to"]] - rank[e["from"]]) == 1:
            c = min(rank[e["to"]], rank[e["from"]])
            gaps[c] = max(gaps.get(c, 0), _label_width(e["label"]) + 32)
    pos, w, h, rank = layered(nodes, pairs, gaps)
    box = {n["id"]: (*pos[n["id"]], n["w"], n["h"]) for n in nodes}
    left, right = {}, {}
    for n in nodes:
        r, (x, _, nw, _) = rank[n["id"]], box[n["id"]]
        left[r], right[r] = min(left.get(r, x), x), max(right.get(r, x + nw), x + nw)
    port = _ports(edges, box, rank)
    body, labels, lanes, bottom, top = [], [], {"over": 0, "under": 0}, h - PAD, 0
    for i, e in enumerate(edges):
        span = rank[e["to"]] - rank[e["from"]]
        lane = "over" if e["from"] == e["to"] or span > 1 else None if span in (1, -1) else "under"
        k = lanes[lane] if lane else 0
        if lane:
            lanes[lane] += 1
        ports = None
        if span in (1, -1):
            near = crowd[(e["from"], "right" if span == 1 else "left")]
            far = crowd[(e["to"], "left" if span == 1 else "right")]
            anchor = "from" if far > near else "to" if near > far else "mid"
            exits = ((right[rank[e["from"]]], left[rank[e["to"]]]) if span == 1
                     else (left[rank[e["from"]]], right[rank[e["to"]]]))
            ports = (*exits, port[(i, "from")], port[(i, "to")], anchor, _label_width(e.get("label") or ""))
        elif lane == "under" and span < 0:
            ports = (right[rank[e["from"]]] + 16 if _covered(e["from"], box, rank, nodes) else None,
                     left[rank[e["to"]]] - 16 if _covered(e["to"], box, rank, nodes) else None)
        path, (lx, ly), extent = _route(box[e["from"]], box[e["to"]], span, k, h - PAD, PAD, ports)
        if extent is not None:
            if lane == "over":
                top = min(top, extent - 20)
            else:
                bottom = max(bottom, extent)
        body.append(f'<g class="edge {e["cls"]}"><path d="{path}" marker-end="url(#{esc(prefix)}-arrow-{e["cls"]})"/></g>')
        labels.append((lx, ly, e.get("label"), _trace(path)))
    heads = [(float(x) - 12, float(y) - 12, 24, 24) for x, y in (re.findall(r"(-?[\d.]+),(-?[\d.]+)", g)[-1] for g in body)]
    placed = _place_labels(labels, [box[n["id"]] for n in nodes if not n.get("dot")] + heads, w)
    for _, (_, ly, _, lh) in placed:
        top, bottom = min(top, ly - 4), max(bottom, ly + lh)
    shift = -top
    svg = (f'<g transform="translate(0,{shift:.0f})">' + "\n".join(body + [draw_node(n, box[n["id"]]) for n in nodes]
                                                               + [text for text, _ in placed]) + "</g>")
    return svg, w, bottom + shift


def _bands(nodes, edges, prefix, draw_node):
    """(svg, width, height) for each group of connected nodes."""
    out = []
    for group in _groups(nodes, edges):
        ids = {n["id"] for n in group}
        out.append(_band(group, [e for e in edges if e["from"] in ids], prefix, draw_node))
    return out


def _stack(title, bands, t, prefix, stamp):
    parts, y, w = [], 0, 0
    for svg, bw, bh in bands:
        parts.append(f'<g transform="translate(0,{y:.0f})">{svg}</g>')
        y, w = y + bh + PAD, max(w, bw)
    legend, legend_w = _legend(y - PAD + 22, t, parts)
    out = _open(max(w, legend_w), y - PAD + 22 + LEGEND_H, title, prefix, stamp)
    out += parts + [legend, "</svg>"]
    return "\n".join(out) + "\n"


def _graph(title, nodes, edges, t, prefix, stamp, draw_node):
    """Nodes: {id, w, h, cls, ...}; edges: {from, to, label, cls}. Each group of connected nodes gets its own band."""
    return _stack(title, _bands(nodes, edges, prefix, draw_node), t, prefix, stamp)


def _fit(w, h, box):
    return min(1, box[0] / w, box[1] / h)


def _pages(bands, box):
    """Bands shared out over as few drawings as keep each one at the scale the whole would have in box,
    or larger: a tall stack of groups splits into drawings that each fill box better."""
    def size(group):
        return (max(bw for _, (_, bw, _) in group),
                sum(bh for _, (_, _, bh) in group) + PAD * (len(group) - 1) + 22 + LEGEND_H)
    pages = [[]]
    for band in bands:
        if pages[-1] and _fit(*size(pages[-1] + [band]), box) < _fit(*size([band]), box) * 0.95:
            pages.append([])
        pages[-1].append(band)
    return pages


def _two_line_box(n, b, rx=8):
    x, y, w, h = b
    lines = [f'<text class="title" x="{x + w / 2:.0f}" y="{y + h / 2 + (-4 if n.get("sub") else 5):.0f}" '
             f'text-anchor="middle">{esc(n["title"])}</text>']
    if n.get("sub"):
        lines.append(f'<text class="sub" x="{x + w / 2:.0f}" y="{y + h / 2 + 16:.0f}" text-anchor="middle">{esc(n["sub"])}</text>')
    return (f'<g class="{n["cls"]}"><rect class="box" x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="{rx}"/>'
            + "".join(lines) + "</g>")


def _linked(svg, name, tags, cls, t):
    """A box that leads to its evidence: a link to its first tag, and the tags and their strength on hover."""
    if not tags:
        return svg
    tip = f'{" ".join(tags)} — {t["legend_" + cls]}' if cls in ("stated", "unrecorded", "conflict", "gap") else " ".join(tags)
    return f'<a href="#{esc(tags[0])}"><title>{esc(name)} — {esc(tip)}</title>{svg}</a>'


def _dot(b):
    x, y, w, h = b
    return f'<circle class="dot" cx="{x + w / 2:.0f}" cy="{y + h / 2:.0f}" r="7"/>'


def _box_node(nid, title, sub, cls, tags=None):
    w = max(width(title) + 40, width(sub or "", 12) + 40, 132)
    return {"id": nid, "title": title, "sub": sub, "cls": cls, "w": w, "h": 60 if sub else 44, "tags": tags or []}


def screens(screens_, transitions, status, t, stamp, box=None, ids=True):
    """The screen transition diagram; with box (width, height), a list of drawings that each fit it better.
    Without ids a screen with no route shows its name alone, as the deck needs."""
    entries = [tr["to"] for tr in transitions if tr.get("from") is None]
    nodes = [{"id": f"entry:{to}", "w": 16, "h": 16, "dot": True} for to in dict.fromkeys(entries)]
    for v in screens_:
        sub = v.get("route") or (v["id"] if ids else None)
        nodes.append(_box_node(v["id"], v["name"], sub, status(v.get("tags")), v.get("tags")))
    edges = [{"from": tr.get("from") or f"entry:{tr['to']}", "to": tr["to"], "label": tr.get("trigger"),
              "cls": status(tr.get("tags"))} for tr in transitions]
    def draw(n, b):
        return _dot(b) if n.get("dot") else _linked(_two_line_box(n, b), n["title"], n["tags"], n["cls"], t)
    if box:
        pages = _pages(list(enumerate(_bands(nodes, edges, "scr", draw))), box)
        return [_stack(t["screen_flow"], [band for n, band in enumerate(_bands(nodes, edges, f"scr{i}", draw))
                                          if n in {k for k, _ in page}], t, f"scr{i}", stamp)
                for i, page in enumerate(pages)]
    return _graph(t["screen_flow"], nodes, edges, t, "scr", stamp, draw)


def machine(m, status, t, stamp):
    nodes, edges, start, end = [], [], "__start", "__end"
    trans = m.get("transitions", [])
    if any(tr["from"] == "[*]" for tr in trans):
        nodes.append({"id": start, "w": 16, "h": 16, "dot": True})
    for s in m.get("states", []):
        label = s.get("label") or s["name"]
        nodes.append(_box_node(s["name"], label, s["name"] if label != s["name"] else None, status(s.get("tags")),
                               s.get("tags")))
    if any(tr["to"] == "[*]" for tr in trans):
        nodes.append({"id": end, "w": 16, "h": 16, "dot": True})
    for tr in trans:
        edges.append({"from": start if tr["from"] == "[*]" else tr["from"],
                      "to": end if tr["to"] == "[*]" else tr["to"],
                      "label": tr.get("event"), "cls": status(tr.get("tags"))})
    return _graph(f'{t["states"]}: {m["name"]}', nodes, edges, t, f"st{m['id'][2:]}", stamp,
                  lambda n, b: _dot(b) if n.get("dot") else _linked(_two_line_box(n, b, rx=22), n["title"], n["tags"], n["cls"], t))


ROW_H, HEAD_H = 24, 50


ER_ROW = 1100


def er(entities, relations, status, t, stamp):
    nodes = []
    for e in entities:
        cols = e.get("columns", [])
        w = max([width(e["label"]) + 36, width(e["name"], 12) + 36, 180]
                + [48 + width(c["name"], 13) + 24 + width(c["type"], 12) + 18 for c in cols])
        nodes.append({"id": e["id"], "w": w, "h": HEAD_H + ROW_H * len(cols) + 10, "e": e})
    # Tables no relation joins stand side by side in rows up to ER_ROW wide, not in one tall column that
    # prints across pages: within a row each follows the one before it, for the layout only.
    linked = {r["from"] for r in relations} | {r["to"] for r in relations}
    rows, used = [[]], 0
    for n in (n for n in nodes if n["id"] not in linked):
        if rows[-1] and used + GAP + n["w"] > ER_ROW:
            rows.append([])
            used = 0
        used += (GAP if rows[-1] else 0) + n["w"]
        rows[-1].append(n["id"])
    beside = [(a, b) for row in rows for a, b in zip(row, row[1:])]
    pos, w, h, rank = layered(nodes, [(r["to"], r["from"]) for r in relations] + beside)
    box = {n["id"]: (*pos[n["id"]], n["w"], n["h"]) for n in nodes}
    body = []
    for n in nodes:
        e, (x, y, bw, bh) = n["e"], box[n["id"]]
        cls = status(e.get("tags"))
        body.append(_linked(f'<g class="{cls}"><rect class="box" x="{x:.0f}" y="{y:.0f}" '
                    f'width="{bw:.0f}" height="{bh:.0f}" rx="8"/>'
                    f'<rect class="head" x="{x + .7:.1f}" y="{y + .7:.1f}" width="{bw - 1.4:.1f}" height="{HEAD_H - .7:.1f}" rx="7.3"/>'
                    f'<rect class="head" x="{x + .7:.1f}" y="{y + HEAD_H / 2:.0f}" width="{bw - 1.4:.1f}" height="{HEAD_H / 2:.0f}"/>'
                    f'<line class="sep" x1="{x:.0f}" y1="{y + HEAD_H:.0f}" x2="{x + bw:.0f}" y2="{y + HEAD_H:.0f}"/>'
                    f'<text class="title" x="{x + 14:.0f}" y="{y + 22:.0f}">{esc(e["label"])}</text>'
                    f'<text class="sub" x="{x + 14:.0f}" y="{y + 40:.0f}">{esc(e["name"])}</text></g>',
                    e["label"], e.get("tags"), cls, t))
        for i, c in enumerate(e.get("columns", [])):
            ry = y + HEAD_H + ROW_H * i + 18
            key = c.get("key") or ""
            if i:
                body.append(f'<line class="sep" x1="{x + 10:.0f}" y1="{ry - 17:.0f}" x2="{x + bw - 10:.0f}" y2="{ry - 17:.0f}"/>')
            body.append(f'<text class="key{" fk" if key == "FK" else ""}" x="{x + 12:.0f}" y="{ry:.0f}">{esc(key)}</text>'
                        f'<text class="row" x="{x + 48:.0f}" y="{ry:.0f}">{esc(c["name"])}</text>'
                        f'<text class="sub" x="{x + bw - 12:.0f}" y="{ry:.0f}" text-anchor="end">{esc(c["type"])}</text>')
    by_id = {e["id"]: e for e in entities}
    edges = []
    for r in relations:
        child, parent = box[r["from"]], box[r["to"]]
        cols = [c["name"] for c in by_id[r["from"]].get("columns", [])]
        cy = child[1] + (HEAD_H + ROW_H * cols.index(r["via"]) + 13 if r.get("via") in cols else HEAD_H / 2)
        py = parent[1] + HEAD_H / 2
        if rank[r["to"]] < rank[r["from"]]:
            p0, p3, d = (child[0], cy), (parent[0] + parent[2], py), -1
        elif rank[r["to"]] > rank[r["from"]]:
            p0, p3, d = (child[0] + child[2], cy), (parent[0], py), 1
        else:
            p0, p3, d = (child[0] + child[2], cy), (parent[0] + parent[2], py), 0
        bend = 60 if d == 0 else abs(p3[0] - p0[0]) / 2
        p1 = (p0[0] + (bend if d >= 0 else -bend), p0[1])
        p2 = (p3[0] + (bend if d <= 0 else -bend), p3[1])
        near, far = r["kind"].split("-to-")
        mx, my = _bezier_mid(p0, p1, p2, p3)
        cls = status(r.get("tags"))
        edges.append(f'<g class="edge {cls}"><path d="M{p0[0]:.0f},{p0[1]:.0f} C{p1[0]:.0f},{p1[1]:.0f} '
                     f'{p2[0]:.0f},{p2[1]:.0f} {p3[0]:.0f},{p3[1]:.0f}" marker-start="url(#er-{near}-{cls})" '
                     f'marker-end="url(#er-{far}-{cls})"/></g>' + _label(mx, my - 6, r.get("label")))
    legend, legend_w = _legend(h + 4, t, edges + body)
    out = _open(max(w + 60, legend_w), h + 4 + LEGEND_H, t["er"], "er", stamp)
    out += edges + body + [legend, "</svg>"]
    return "\n".join(out) + "\n"


CONTEXT_LABEL = 220
LINE_H = 15


def context(system, actors, status, t, stamp):
    """The system in the middle; a long interaction wraps above its arrow instead of widening the drawing."""
    left = [a for a in actors if a["kind"] == "person"]
    right = [a for a in actors if a["kind"] == "external"]
    said = {id(a): wrap(a.get("interaction", ""), CONTEXT_LABEL) for a in actors}

    def size(a):
        return max(width(a["name"]) + 32, 130), 40

    def gap(a):
        return max(VGAP, LINE_H * len(said[id(a)]) - 20)
    col_h = [sum(size(a)[1] for a in side) + sum(gap(a) for a in side[1:]) for side in (left, right)]
    sys_h = max(col_h + [80])
    lw = max([size(a)[0] for a in left], default=0)
    rw = max([size(a)[0] for a in right], default=0)
    sw = max(width(system) + 40, 160)

    def room(side):
        return max([width(line, 12.5) for a in side for line in said[id(a)]] + [80]) + 28
    sx = PAD + (lw + room(left) if left else 0)
    rx = sx + sw + room(right)
    top = PAD + 14 + LINE_H * max([len(lines) - 1 for lines in said.values()] + [0])
    out_w = rx + rw + PAD if right else sx + sw + PAD
    parts = [f'<g class="system"><rect class="box" x="{sx:.0f}" y="{top:.0f}" width="{sw:.0f}" height="{sys_h:.0f}" rx="8"/>'
             f'<text class="title" x="{sx + sw / 2:.0f}" y="{top + sys_h / 2:.0f}" text-anchor="middle">{esc(system)}</text>'
             f'<text class="sub" x="{sx + sw / 2:.0f}" y="{top + sys_h / 2 + 18:.0f}" text-anchor="middle">{esc(t["system"])}</text></g>']
    for side, h_side, is_left in ((left, col_h[0], True), (right, col_h[1], False)):
        y = top + (sys_h - h_side) / 2
        for n, a in enumerate(side):
            if n:
                y += gap(a)
            aw, ah = size(a)
            ax = PAD + lw - aw if is_left else rx
            cls = status(a.get("tags"))
            parts.append(_linked(f'<g class="{cls}"><rect class="box" x="{ax:.0f}" y="{y:.0f}" width="{aw:.0f}" height="{ah}" rx="{20 if is_left else 4}"/>'
                         f'<text class="title" x="{ax + aw / 2:.0f}" y="{y + 25:.0f}" text-anchor="middle">{esc(a["name"])}</text></g>',
                         a["name"], a.get("tags"), cls, t))
            cy = y + ah / 2
            x0, x1 = (ax + aw, sx) if is_left else (sx + sw, ax)
            direction = a.get("direction") or ("in" if is_left else "out")
            arrow_at_end = (direction == "in") == is_left
            start = "" if direction != "both" and arrow_at_end else f' marker-start="url(#ctx-arrow-{cls})"'
            end = "" if direction != "both" and not arrow_at_end else f' marker-end="url(#ctx-arrow-{cls})"'
            lines = said[id(a)]
            parts.append(f'<g class="edge {cls}"><path d="M{x0:.0f},{cy:.0f} L{x1:.0f},{cy:.0f}"{start}{end}/></g>'
                         + "".join(_label((x0 + x1) / 2, cy - 8 - LINE_H * (len(lines) - 1 - k), line)
                                   for k, line in enumerate(lines)))
            y += ah
    bottom = top + sys_h + 16
    legend, legend_w = _legend(bottom, t, parts)
    out = _open(max(out_w, legend_w), bottom + LEGEND_H, t["context"], "ctx", stamp)
    out += parts + [legend, "</svg>"]
    return "\n".join(out) + "\n"


CHART_COLUMNS, CHART_GAP, CHART_ROW_GAP, CHART_STACK, CHART_LANE = 4, 48, 84, 18, 24


def chart(c, status, t, stamp):
    """A decision flow read left to right in rows of CHART_COLUMNS steps: steps of equal depth share a column,
    stacked; a link to the next column is drawn straight across, any other link runs through the gap under its
    row, so no line crosses a box. A label sits beside its own line: where it enters its target when drawn across,
    where it leaves its step when run under the row, the first of two on the left. A start and an end are rounded boxes, a step a box, a decision a hexagon."""
    nodes = {s["name"]: {**_box_node(s["name"], s.get("label") or s["name"], None, status(s.get("tags")), s.get("tags")),
                         "kind": s.get("kind")} for s in c.get("steps", [])}
    for n in nodes.values():
        if n["kind"] == "decision":
            n["w"] += 28
    links = c.get("links", [])
    depth = {name: 0 for name in nodes}
    for _ in nodes:
        for link in links:
            if link["from"] in depth and link["to"] in depth and depth[link["from"]] >= depth[link["to"]]:
                depth[link["to"]] = min(depth[link["from"]] + 1, len(nodes))
    cells = {}
    for name in nodes:
        cells.setdefault(depth[name], []).append(name)
    cell_w = max(n["w"] for n in nodes.values())
    row_h = max(sum(nodes[m]["h"] for m in members) + CHART_STACK * (len(members) - 1) for members in cells.values())
    rows = max(cells) // CHART_COLUMNS + 1
    box = {}
    for d, members in cells.items():
        row, col = divmod(d, CHART_COLUMNS)
        cx = PAD + col * (cell_w + CHART_GAP) + cell_w / 2
        top = PAD + row * (row_h + CHART_ROW_GAP)
        stack = sum(nodes[m]["h"] for m in members) + CHART_STACK * (len(members) - 1)
        y = top + (row_h - stack) / 2
        for m in members:
            box[m] = (cx - nodes[m]["w"] / 2, y, nodes[m]["w"], nodes[m]["h"])
            y += nodes[m]["h"] + CHART_STACK
    width_ = PAD * 2 + CHART_COLUMNS * cell_w + (CHART_COLUMNS - 1) * CHART_GAP
    height = PAD * 2 + rows * row_h + rows * CHART_ROW_GAP
    prefix, body, labels, lanes = f"wf{c['id'][2:]}", [], [], {}
    drawn = [i for i, link in enumerate(links) if link["from"] in box and link["to"] in box]
    def across(link):
        a, b = depth[link["from"]], depth[link["to"]]
        return b == a + 1 and a // CHART_COLUMNS == b // CHART_COLUMNS
    down = {}
    for i in drawn:
        if not across(links[i]):
            down.setdefault(links[i]["from"], []).append(i)
    for i in drawn:
        link = links[i]
        (sx, sy, sw, sh), (tx, ty, tw, th) = box[link["from"]], box[link["to"]]
        cls = status(link.get("tags"))
        text = link.get("label") or ""
        if across(link):
            x0, y0, x1, y1 = sx + sw, sy + sh / 2, tx, ty + th / 2
            xm = (x0 + x1) / 2
            path = f"M{x0:.0f},{y0:.0f} C{xm:.0f},{y0:.0f} {xm:.0f},{y1:.0f} {x1:.0f},{y1:.0f}"
            labels.append(_label(x1 - width(text, 12.5) / 2 - 6, y1 - 6, text))
        else:
            row = depth[link["from"]] // CHART_COLUMNS
            k = lanes.get(row, 0)
            lanes[row] = k + 1
            siblings = down[link["from"]]
            j = siblings.index(i)
            gutter = PAD + row * (row_h + CHART_ROW_GAP) + row_h + 22 + 14 * k
            x0 = sx + sw / 2 + CHART_LANE * (j - (len(siblings) - 1) / 2)
            y0, x1 = sy + sh, tx + tw / 2 - CHART_LANE * k
            y1 = ty if depth[link["to"]] // CHART_COLUMNS > row else ty + th
            path = f"M{x0:.0f},{y0:.0f} L{x0:.0f},{gutter:.0f} L{x1:.0f},{gutter:.0f} L{x1:.0f},{y1:.0f}"
            side = -1 if j == 0 and len(siblings) > 1 else 1
            labels.append(_label(x0 + side * (width(text, 12.5) / 2 + 6), y0 + 16, text))
        body.append(f'<g class="edge {cls}"><path d="{path}" marker-end="url(#{prefix}-arrow-{cls})"/></g>')
    for name, n in nodes.items():
        body.append(_linked(_chart_node(n, box[name]), n["title"], n["tags"], n["cls"], t))
    svg = "\n".join(body + [label for label in labels if label])
    return _stack(f'{t["chart"]}: {c["name"]}', [(svg, width_, height)], t, prefix, stamp)


def _chart_node(n, b):
    if n["kind"] != "decision":
        return _two_line_box(n, b, rx=22 if n["kind"] in ("start", "end") else 8)
    x, y, w, h = b
    points = f"{x + 14:.0f},{y:.0f} {x + w - 14:.0f},{y:.0f} {x + w:.0f},{y + h / 2:.0f} {x + w - 14:.0f},{y + h:.0f} " \
             f"{x + 14:.0f},{y + h:.0f} {x:.0f},{y + h / 2:.0f}"
    return (f'<g class="{n["cls"]}"><polygon class="box" points="{points}"/>'
            f'<text class="title" x="{x + w / 2:.0f}" y="{y + h / 2 + 5:.0f}" text-anchor="middle">{esc(n["title"])}</text></g>')


def sequence(q, status, t, stamp):
    """Participants as columns with lifelines; each step an arrow in order, numbered."""
    names = q.get("participants", [])
    widths = [max(width(n) + 40, 128) for n in names]
    steps = q.get("steps", [])
    labels = [wrap(s.get("message", ""), CONTEXT_LABEL) for s in steps]
    order = {n: i for i, n in enumerate(names)}
    need = [130] * max(len(names) - 1, 0)
    for lines, st in zip(labels, steps):
        a, b = sorted((order.get(st.get("from"), 0), order.get(st.get("to"), 0)))
        if b - a == 1:
            need[a] = max([need[a]] + [width(line, 12.5) + 44 for line in lines])
    centres, x = {}, PAD
    for i, (n, w) in enumerate(zip(names, widths)):
        if i:
            x = max(x, centres[names[i - 1]] + need[i - 1] - w / 2)
        centres[n] = x + w / 2
        x += w + 24
    total_w = x - 24 + PAD if names else 2 * PAD
    head_h, row, top = 44, 46, PAD
    bottom = top + head_h + 30 + sum(row + LINE_H * max(0, len(lines) - 1) for lines in labels)
    parts = []
    for n, w in zip(names, widths):
        cx = centres[n]
        parts.append(f'<line class="lifeline" x1="{cx:.0f}" y1="{top + head_h:.0f}" x2="{cx:.0f}" y2="{bottom:.0f}"/>')
        parts.append(f'<g class="system"><rect class="box" x="{cx - w / 2:.0f}" y="{top:.0f}" width="{w:.0f}" '
                     f'height="{head_h}" rx="8"/><text class="title" x="{cx:.0f}" y="{top + 27:.0f}" '
                     f'text-anchor="middle">{esc(n)}</text></g>')
    next_y = top + head_h + 30
    for i, (s, lines) in enumerate(zip(steps, labels), 1):
        extra = LINE_H * max(0, len(lines) - 1)
        y = next_y
        next_y += row + extra
        a, b = centres.get(s.get("from")), centres.get(s.get("to"))
        if a is None or b is None:
            continue
        cls = status(s.get("tags"))
        # a return is told apart by its open arrowhead; a dashed line would read as "implemented only"
        head = f'url(#seq{esc(q["id"][2:])}-{"open" if s.get("kind") == "return" else "arrow"}-{cls})'
        if a == b:
            path = f"M{a:.0f},{y - 6:.0f} h46 v18 h-42"
            total_w = max(total_w, a + 56 + max((width(line, 12.5) for line in lines), default=0) + PAD)
            parts.append(f'<g class="edge {cls}"><path d="{path}" marker-end="{head}"/></g>'
                         + "".join(f'<text class="label" x="{a + 56:.0f}" y="{y + 7 + k * LINE_H:.0f}">{esc(line)}</text>'
                                   for k, line in enumerate(lines)) + _number(a - 14, y - 6, i))
            continue
        y += extra
        end = b - 3 if b > a else b + 3
        start = a + 18 if b > a else a - 18
        parts.append(f'<g class="edge {cls}"><path d="M{start:.0f},{y:.0f} L{end:.0f},{y:.0f}" '
                     f'marker-end="{head}"/></g>' + (_label_lines((a + b) / 2, y - 8 - extra, lines) if lines else "")
                     + _number(a, y, i))
    legend, legend_w = _legend(bottom + 16, t, parts)
    out = _open(max(total_w, legend_w), bottom + 16 + LEGEND_H, f'{t["sequence"]}: {q["name"]}', f"seq{q['id'][2:]}", stamp)
    out += parts + [legend, "</svg>"]
    return "\n".join(out) + "\n"


def _number(x, y, n):
    return (f'<circle class="num" cx="{x:.0f}" cy="{y:.0f}" r="10"/>'
            f'<text class="numtext" x="{x:.0f}" y="{y + 4:.0f}" text-anchor="middle">{n}</text>')
