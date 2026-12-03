"""The path diagram of a structural equation model (app/sem/model.py): SVG of the constructs, their indicators and the
paths with their estimates."""

from collections.abc import Container, Iterable, Mapping, Sequence
from typing import Any

from app.lang import de_en, english
from app.sem import base as sem
from app.sem import means as sem_means
from app.sem import ordinal as sem_ordinal
from app.sem.tables import LOADING_REFL, formative_table
from app.sem.verdicts import _num, cov_row, path_row

Result = dict[str, Any]
Edge = dict[str, Any]  # an edge, a node or an indicator box of the picture
Pair = tuple[str, str]
Positions = dict[str, tuple[float, float]]  # top-left corners of the nodes

# --- the diagram --------------------------------------------------------------------------------------------------

def _layers(names: Sequence[str], paths: Iterable[Pair]) -> dict[int, list[str]]:
    """{column: [names top to bottom]}, laid out so that as few paths as possible cross (Ralf, 2026-10-07):
    the column of each variable is the longest path leading to it, then a variable is moved right up to the column
    before its nearest target (a source that only points at the third column stands in the second, so its path is
    a straight line and no arc); the order within the columns is the one with the fewest crossings, found column by
    column (every order of a column up to seven, swaps of neighbours beyond) until nothing improves."""
    edges = [(a, b) for a, b in paths if a in names and b in names and a != b]
    depth = {v: 0 for v in names}
    for _ in range(len(names)):
        for a, b in edges:
            depth[b] = max(depth[b], depth[a] + 1)
    for _ in range(len(names)):
        for v in names:
            targets = [depth[b] for a, b in edges if a == v]
            if targets:
                depth[v] = max(depth[v], min(targets) - 1)
    columns: dict[int, list[str]] = {}
    for v in names:
        columns.setdefault(depth[v], []).append(v)
    if not edges:
        return columns
    columns = {c: columns[c] for c in sorted(columns)}

    def cost(cols: dict[int, list[str]]) -> float:
        row = {v: k for members in cols.values() for k, v in enumerate(members)}
        straight = [(row[a], row[b], depth[a]) for a, b in edges if depth[b] - depth[a] == 1]
        n = sum(1 for i, (a1, b1, c1) in enumerate(straight) for a2, b2, c2 in straight[i + 1:]
                if c1 == c2 and (a1 - a2) * (b1 - b2) < 0)
        # an arc leaves its source to the right and goes over the top: it crosses the paths of the variables above
        # its source and lands on the top of its target through whatever stands above it
        for a, b in edges:
            if depth[b] - depth[a] > 1:
                above = set(cols[depth[a]][:row[a]])
                n += sum(1 for x, y in edges if x in above) + 2 * row[b]
        # ties: a variable near the middle of the rows it is linked to
        pull = sum(abs(row[a] - row[b]) for a, b in edges) * 0.001
        return n + pull

    from itertools import permutations

    best = cost(columns)
    for _ in range(6):
        improved = False
        for c, members in columns.items():
            if len(members) < 2:
                continue
            if len(members) <= 7:
                orders: Iterable[Sequence[str]] = permutations(members)
            else:
                orders = (members[:k] + [members[k + 1], members[k]] + members[k + 2:] for k in range(len(members) - 1))
            for order in orders:
                trial = {**columns, c: list(order)}
                score = cost(trial)
                if score < best - 1e-9:
                    best, columns, improved = score, trial, True
        if not improved:
            break
    return columns


NODE_W, NODE_H = 200, 64  # a variable in the diagram and on the drawing of the study plan (static/model.js)


def _rim(cx: float, cy: float, tx: float, ty: float, latent: bool, w: float = NODE_W,
         h: float = NODE_H) -> tuple[float, float]:
    """The point on the outline of a node (ellipse or box around cx, cy) towards tx, ty."""
    import math

    dx, dy = tx - cx, ty - cy
    if dx == 0 and dy == 0:
        return cx, cy
    rx, ry = w / 2, h / 2
    if latent:
        t = 1 / math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
    else:
        t = min(rx / abs(dx) if dx else math.inf, ry / abs(dy) if dy else math.inf)
    return cx + t * dx, cy + t * dy


def _crosses(pos: Positions, a: str, b: str, x1: float, y1: float, cx: float, cy: float, x2: float,
             y2: float) -> bool:
    """Does the (quadratic) line pass through a node other than a and b?"""
    for v, (x, y) in pos.items():
        if v in (a, b):
            continue
        for i in range(1, 20):
            t = i / 20
            px = (1 - t) ** 2 * x1 + 2 * (1 - t) * t * cx + t * t * x2
            py = (1 - t) ** 2 * y1 + 2 * (1 - t) * t * cy + t * t * y2
            if x - 6 < px < x + NODE_W + 6 and y - 6 < py < y + NODE_H + 6:
                return True
    return False


def _line(pos: Positions, latent: Container[str], a: str, b: str, gap: float = 6, bow: float = 0.0) -> Edge:
    """An edge from node a to node b (top-left corners in pos): {"d", "lx", "ly"}; bow > 0 bends it to its left
    (a relation without a direction, F4), gap leaves room for the arrow head. Where a straight line would cross
    another node it bends around it, as on the drawing of the study plan (static/model.js)."""
    if bow:
        return _shape(pos, latent, a, b, gap, bow)
    for tried in (0.0, 48.0, -48.0, 96.0, -96.0, 150.0, -150.0):
        found = _shape(pos, latent, a, b, gap, tried)
        if not _crosses(pos, a, b, *found["_q"]):
            return found
    return _shape(pos, latent, a, b, gap, 0.0)


def _shape(pos: Positions, latent: Container[str], a: str, b: str, gap: float, bow: float) -> Edge:
    import math

    (xa, ya), (xb, yb) = pos[a], pos[b]
    ca, cb = (xa + NODE_W / 2, ya + NODE_H / 2), (xb + NODE_W / 2, yb + NODE_H / 2)
    dist = math.hypot(cb[0] - ca[0], cb[1] - ca[1]) or 1.0
    nx, ny = -(cb[1] - ca[1]) / dist, (cb[0] - ca[0]) / dist
    mx, my = (ca[0] + cb[0]) / 2 + nx * bow, (ca[1] + cb[1]) / 2 + ny * bow
    x1, y1 = _rim(*ca, mx, my, a in latent)
    x2, y2 = _rim(*cb, mx, my, b in latent)
    ux, uy = (x2 - mx, y2 - my) if bow else (x2 - x1, y2 - y1)
    norm = math.hypot(ux, uy) or 1.0
    x2, y2 = x2 - gap * ux / norm, y2 - gap * uy / norm
    if bow:
        vx, vy = x1 - mx, y1 - my
        norm = math.hypot(vx, vy) or 1.0
        x1, y1 = x1 - gap * vx / norm, y1 - gap * vy / norm
        cx, cy = 2 * mx - (x1 + x2) / 2, 2 * my - (y1 + y2) / 2
        return {"d": f"M{x1:.1f} {y1:.1f} Q{cx:.1f} {cy:.1f} {x2:.1f} {y2:.1f}", "lx": mx, "ly": my - 6,
                "_q": (x1, y1, cx, cy, x2, y2)}
    return {"d": f"M{x1:.1f} {y1:.1f} L{x2:.1f} {y2:.1f}", "lx": (x1 + x2) / 2, "ly": (y1 + y2) / 2 - 6,
            "_q": (x1, y1, (x1 + x2) / 2, (y1 + y2) / 2, x2, y2)}


def _drawn(result: Result, names: Sequence[str], w_node: float, h_node: float) -> Positions | None:
    """The positions (top-left corners) from the drawing of the study plan (modell-zeichnen-konzept.md, F5:
    the researchers' arrangement on the results page): every node whose variable has a place there; the subscales
    of one instrument below each other around it. None when a node has no place."""
    layout = result.get("layout") or {}
    if not names or not all(result["nodes"][v][0] in layout for v in names):
        return None
    pos = {}
    for v in names:
        code = result["nodes"][v][0]
        parts = [u for u in names if result["nodes"][u][0] == code]
        cx, cy = layout[code]
        off = (parts.index(v) - (len(parts) - 1) / 2) * (h_node + 14)
        pos[v] = (cx - w_node / 2, cy + off - h_node / 2)
    return pos


LABEL_W, LABEL_H = 44, 16  # the room a value on an arrow takes ("0,42*")


def _free_labels(pos: Positions, edges: Iterable[Edge]) -> None:
    """Move the value of an arrow off the variables and off the values placed before it (Ralf, 2026-10-17: they
    could lie on a box): its own place if free, else along its line (t from the middle outwards), else just beside
    it. static/sem_drag.js (semFreeLabels) does the same, so moving a variable keeps the picture of the server."""
    taken: list[tuple[float, float]] = []

    def hits(x: float, y: float) -> bool:
        for vx, vy in pos.values():
            if vx - 4 < x + LABEL_W / 2 and x - LABEL_W / 2 < vx + NODE_W + 4 and vy - 4 < y + 4 and y - 12 < vy + NODE_H + 4:
                return True
        return any(abs(tx - x) < LABEL_W + 4 and abs(ty - y) < LABEL_H + 2 for tx, ty in taken)

    for e in edges:
        q = e.get("_q")
        if q is None or e.get("lx") is None:
            continue
        if not hits(e["lx"], e["ly"]):
            taken.append((e["lx"], e["ly"]))
            continue
        x1, y1, cx, cy, x2, y2 = q
        dx, dy = x2 - x1, y2 - y1
        norm = (dx * dx + dy * dy) ** 0.5 or 1.0
        found = None
        for off in (0.0, 18.0, -18.0, 32.0, -32.0):
            for t in (0.5, 0.4, 0.6, 0.32, 0.68, 0.25, 0.75):
                u = 1 - t
                x = u * u * x1 + 2 * u * t * cx + t * t * x2 - off * dy / norm
                y = u * u * y1 + 2 * u * t * cy + t * t * y2 - 6 + off * dx / norm
                if not hits(x, y):
                    found = (x, y)
                    break
            if found:
                break
        if found:
            e["lx"], e["ly"] = found
        taken.append((e["lx"], e["ly"]))


def _name_lines(text: str, size: int = 24) -> list[str]:
    """A name on two lines instead of cut (Ralf, 2026-10-17), as static/model.js nameLines: broken at a space where
    it can be, the second line cut with "…" only when that is still too long."""
    if len(text) <= size:
        return [text]
    cut = text.rfind(" ", 0, size + 1)
    if cut < size / 2:
        cut = size
    rest = text[cut:].strip()
    return [text[:cut].strip(), rest[:size - 1] + "…" if len(rest) > size else rest]


MEASURE_IW, MEASURE_IH, MEASURE_GAP, MEASURE_RISE = 38, 20, 6, 34  # a statement's box below its construct


def _indicators(node: Edge, rows: Sequence[Edge], statements: Mapping[str, str], formative: bool = False,
                verdicts: Mapping[str, str] | None = None) -> list[Edge]:
    """The statements of a construct as boxes in a row below it (above run the arcs of the paths that skip a
    column), each with its standardised loading (Ralf, 2026-10-17: the measurement model in the picture, shown on
    request): [{x, y, w, h, value, title, d, sym, warn}]. A formative construct (outer model, two-step check
    2026-10-26, E3): the arrow runs from the statement to the construct and the box shows its weight; "warn" marks a
    loading below 0.70 (reflective) or a statement whose verdict is "content" or "check" (formative)."""
    verdicts = verdicts or {}
    count = len(rows)
    if not count:
        return []
    width = count * MEASURE_IW + (count - 1) * MEASURE_GAP
    cx, cy = node["x"] + node["w"] / 2, node["y"] + node["h"] / 2
    top = node["y"] + node["h"] + MEASURE_RISE
    out = []
    for k, r in enumerate(rows):
        x = cx - width / 2 + k * (MEASURE_IW + MEASURE_GAP)
        bx = x + MEASURE_IW / 2
        x1, y1 = _rim(cx, cy, bx, top, node["latent"])
        text = statements.get(r["item"], "") or r["item"]
        if formative:
            value, sym = r.get("weight"), "w"
            warn = verdicts.get(r["item"]) in ("content", "check")
            d = f"M{bx:.1f} {top:.1f} L{x1:.1f} {y1:.1f}"
        else:
            value, sym = r.get("std"), "λ"
            warn = value is not None and 0 <= value < LOADING_REFL
            d = f"M{x1:.1f} {y1:.1f} L{bx:.1f} {top - 4:.1f}"
        out.append({"x": x, "y": top, "w": MEASURE_IW, "h": MEASURE_IH, "value": value, "code": r["item"],
                    "title": f"{k + 1}: {text}", "d": d, "sym": sym, "warn": warn, "formative": formative})
    return out


def diagram(result: Result, boot: Result | None = None) -> Result | None:
    """Positions for the path diagram (surveys/_sem.html): constructs as ellipses, observed variables as boxes, in
    columns by the length of the longest path leading to them; the measurement model as one column of constructs.
    Where the study plan holds a drawing of the model, its arrangement (F5). {"width", "height", "nodes": [{name,
    label, sub, x, y, w, h, latent}], "edges": [{d (SVG path), value, sig, lx, ly, cov}]}"""
    fit = result.get("fit") or {}
    spec = result.get("spec") or {}
    products = spec.get("products") or {}
    # an interaction term is no box of its own: an arrow from the moderator onto the path it changes (F2)
    controls = result.get("controls") or {}
    # control variables are not drawn: their paths onto every explained variable would cover the picture; the line
    # under it names them and the table lists their paths (SEM extensions 2026-10-17, point 6)
    lowers = sem.lower(spec)  # the subscales under a factor of the second order: in the measurement model
    names = [v for v in result.get("nodes") or {} if v not in products and v not in controls and v not in lowers]
    if not names:
        return None
    spec = {**spec, "paths": [p for p in spec.get("paths") or [] if p[0] not in controls]}
    columns = _layers(names, spec.get("paths") or [])
    if result.get("mode") == "measurement":  # no paths: the constructs in columns of at most four
        columns = {k // 4: names[k:k + 4] for k in range(0, len(names), 4)}
    w_node, h_node, gap_x, gap_y = NODE_W, NODE_H, 110, 28
    drawn = _drawn(result, names, w_node, h_node) if result.get("mode") != "measurement" else None
    ncol = max(columns) + 1
    nrow = max(len(v) for v in columns.values())
    col_of = {v: c for c, members in columns.items() for v in members}
    # a path that skips a column is drawn as an arc above the constructs between, one level higher each
    skips = [] if drawn else [(a, b) for a, b in spec.get("paths") or []
                              if a in col_of and b in col_of and col_of[b] - col_of[a] > 1]
    # the shorter arc inside, the longer one above it: nested arcs do not cross
    skips.sort(key=lambda e: (col_of[e[1]] - col_of[e[0]], col_of[e[0]], columns[col_of[e[0]]].index(e[0])))
    arc = 46
    above = arc * len(skips) + (10 if skips else 0)
    width: float = ncol * w_node + (ncol - 1) * gap_x + 40
    height: float = nrow * h_node + (nrow - 1) * gap_y + 40 + above
    pos: Positions = {}
    for c, members in columns.items():
        total = len(members) * h_node + (len(members) - 1) * gap_y
        top = above + (height - above - total) / 2
        for k, v in enumerate(members):
            pos[v] = (20 + c * (w_node + gap_x), top + k * (h_node + gap_y))
    if drawn:  # the drawing's places, moved so that the picture starts with a margin of 30 (room for the labels)
        left, top_drawn = min(x for x, _ in drawn.values()), min(y for _, y in drawn.values())
        pos = {v: (x - left + 30, y - top_drawn + 30) for v, (x, y) in drawn.items()}
        width = max(x for x, _ in pos.values()) + w_node + 30
        height = max(y for _, y in pos.values()) + h_node + 30
    labels = result.get("labels") or {}
    # an inadmissible solution gives no values to draw (its paths can be 10^40, its R² below 0): the boxes and arrows
    # alone, the warning above says why (Ralf, 2026-10-07)
    shown = fit.get("admissible", True) is not False
    r2 = (fit.get("r2") or {}) if shown else {}
    rel = (fit.get("quality") or {}).get("cr") or {}
    latent = (set(spec.get("latent") or {}) | set(spec.get("higher") or {})) - set(spec.get("single") or {})  # a single question stays a box
    conditions = set(result.get("conditions") or [])
    from app.items.base import plain

    nodes: list[Edge] = []
    for v in names:
        x, y = pos[v]
        code, title = result["nodes"][v]
        # the name in the node: the subscale (the construct) or the question, the code on the second line (UI/UX
        # audit 2026-10-07, W70); "Aussagen" as in the legend under the diagram (W69)
        named = title.split(" · ", 1)[1] if " · " in title else plain(labels.get(code, "") or "").strip()
        sub = [code if len(code) <= 18 else code[:17] + "…"]
        if v in r2:
            sub.append(f"R² = {_num(r2[v], 'en' if english() else 'de')}")
        count = (de_en("{k} Subskalen", "{k} subscales", k=len(spec["higher"][v])) if v in (spec.get("higher") or {}) else
                 de_en("{k} Aussagen", "{k} statements", k=len(spec["latent"][v])) if v in latent else "")
        if code in conditions:  # a randomisation, not a question: says so in the node
            named = de_en("Zuteilung: {name}", "Assignment: {name}", name=named or title)
        nodes.append({"name": v, "code": code, "label": named or title, "lines": _name_lines(named or title),
                      "question": labels.get(code, ""), "sub": " · ".join(sub),
                      "count": count,
                      "x": x, "y": y, "w": w_node, "h": h_node, "latent": v in latent, "cr": rel.get(v),
                      "condition": code in conditions})
    edges: list[Edge] = []
    for a, b in spec.get("paths") or []:
        row = path_row(result, a, b, boot)
        if row is None or a not in pos or b not in pos:
            continue
        (xa, ya), (xb, yb) = pos[a], pos[b]
        p = row.get("p")
        edge: Edge = {"value": row["std"] if shown else None, "sig": shown and p is not None and p < 0.05,
                      "known": p is not None}
        if drawn:
            edge.update(_line(pos, latent, a, b))
        elif (a, b) in skips:  # over the top: from the top of one (from its right side when constructs stand above it
            # in its column, not across them) to the upper side of the other; the labels sit at different points of
            # their arcs, so arcs that span the same columns do not write over each other (Ralf, 2026-10-07)
            level = skips.index((a, b)) + 1
            if columns[col_of[a]][0] == a:
                x1, y1 = xa + 0.7 * w_node, ya + 2
            else:
                x1, y1 = xa + w_node, ya + h_node / 2
            x2, y2 = xb + 0.3 * w_node, yb + 2
            # the highest point clears every construct of the columns it spans, one level higher per arc
            clear = min(pos[v][1] for c in range(col_of[a], col_of[b] + 1) for v in columns[c]) - 16 - arc * (level - 1)
            cx, cy = (x1 + x2) / 2, 2 * clear - (y1 + y2) / 2
            t = 0.5 if len(skips) == 1 else 0.17  # near its own source: the sources lie in different rows
            edge.update(d=f"M{x1:.1f} {y1:.1f} Q{cx:.1f} {cy:.1f} {x2:.1f} {y2:.1f}", _q=(x1, y1, cx, cy, x2, y2),
                        lx=(1 - t) ** 2 * x1 + 2 * (1 - t) * t * cx + t * t * x2,
                        ly=(1 - t) ** 2 * y1 + 2 * (1 - t) * t * cy + t * t * y2 - 4)
            tm = min(1.0, max(0.0, (y1 - cy) / (y1 - 2 * cy + y2))) if y1 - 2 * cy + y2 else 0.5  # its highest point
            edge["apex"] = (1 - tm) ** 2 * y1 + 2 * (1 - tm) * tm * cy + tm * tm * y2
        else:
            x1, y1 = xa + w_node, ya + h_node / 2
            x2, y2 = xb - 6, yb + h_node / 2
            if xb <= xa:  # same column (the measurement model has no paths): from the bottom
                x1, y1, x2, y2 = xa + w_node / 2, ya + h_node, xb + w_node / 2, yb - 6
            edge.update(d=f"M{x1:.1f} {y1:.1f} L{x2:.1f} {y2:.1f}", lx=(x1 + x2) / 2, ly=(y1 + y2) / 2 - 6,
                        _q=(x1, y1, (x1 + x2) / 2, (y1 + y2) / 2, x2, y2))
        edge["pair"] = (a, b)
        edge.update(kind="path", a=a, b=b)
        edges.append(edge)
    # moderations (F2): from the moderator to the middle of the path x -> y it changes
    for name, part in products.items():
        to = next((b for a, b in spec.get("paths") or [] if a == name), None)
        base = next((e for e in edges if e.get("pair") == (part["x"], to)), None)
        if to is None or base is None or part["w"] not in pos:
            continue
        row = path_row(result, name, to, boot)
        if row is None:
            continue
        # a little before the middle of the path, so that its value stays free
        x0, y0, qx, qy, xe, ye = base["_q"]
        mx = 0.36 * x0 + 0.48 * qx + 0.16 * xe
        my = 0.36 * y0 + 0.48 * qy + 0.16 * ye
        wx, wy = pos[part["w"]][0] + NODE_W / 2, pos[part["w"]][1] + NODE_H / 2
        x1, y1 = _rim(wx, wy, mx, my, part["w"] in latent)
        import math

        dist = math.hypot(mx - x1, my - y1) or 1.0
        x2, y2 = mx - 5 * (mx - x1) / dist, my - 5 * (my - y1) / dist
        p = row.get("p")
        edges.append({"value": row["std"] if shown else None, "sig": shown and p is not None and p < 0.05,
                      "known": p is not None, "moderation": True, "kind": "mod", "a": part["w"], "b": to, "x": part["x"],
                      "d": f"M{x1:.1f} {y1:.1f} L{x2:.1f} {y2:.1f}", "_q": (x1, y1, (x1 + x2) / 2, (y1 + y2) / 2, x2, y2),
                      "lx": x1 + 0.55 * (x2 - x1) + 14, "ly": y1 + 0.55 * (y2 - y1)})
    # relations without a direction (F4): a bent line with a head at both ends
    for a, b in spec.get("cov") or []:
        row = cov_row(result, a, b, boot)
        if row is None or a not in pos or b not in pos:
            continue
        p = row.get("p")
        edge = {"value": row["std"] if shown else None, "sig": shown and p is not None and p < 0.05,
                "known": p is not None, "cov": True, "kind": "cov", "a": a, "b": b}
        edge.update(_line(pos, latent, a, b, bow=36))
        edges.append(edge)
    _free_labels(pos, edges)
    # the measurement model of each construct, drawn only on request (the button above the diagram, sem_drag.js)
    loadings = (fit.get("loadings") or {}) if shown else {}
    statements = result.get("statements") or {}
    formative = set((result.get("spec") or {}).get("formative") or ())
    verdicts = {c["lv"]: {i["code"]: i["verdict"] for i in c["items"]} for c in formative_table(result, boot)} \
        if formative and shown else {}
    for n in nodes:
        n["indicators"] = _indicators(n, loadings.get(n["name"]) or [], statements, n["name"] in formative,
                                      verdicts.get(n["name"])) if n["latent"] else []
    # the space reserved above for the arcs is more than their tops need: the picture starts at the highest arc or
    # label (viewBox from "top"), not with an empty band
    tops = [y for _, y in pos.values()] + [e["ly"] - 14 for e in edges] + [e["apex"] for e in edges if "apex" in e]
    top = max(0.0, min(tops) - 20)
    # for moving the variables on the page (static/sem_drag.js): the drawing's places are these positions plus shift
    # (the centre of a variable in the study plan), without a drawing the automatic arrangement is taken over
    shift = None
    if drawn:
        shift = [round(left - 30), round(top_drawn - 30)]
    return {"width": width, "height": height - top, "top": top, "nodes": nodes, "edges": edges,
            "movable": result.get("mode") != "measurement", "shift": shift}


def drag_data(d: Result) -> Result:
    """What static/sem_drag.js reads to move the variables of the diagram (d from diagram()): the nodes in the order
    of the page with their positions, the edges with what they join; shift turns a position into a place of the
    drawing of the study plan (None: the automatic arrangement, taken over at the first move)."""
    return {"shift": d.get("shift"), "w": NODE_W, "h": NODE_H,
            "nodes": [{"name": n["name"], "code": n["code"], "x": round(n["x"], 1), "y": round(n["y"], 1),
                       "latent": bool(n["latent"]), "label": n["label"]} for n in d["nodes"]],
            "edges": [{"kind": e.get("kind"), "a": e.get("a"), "b": e.get("b"), "x": e.get("x")} for e in d["edges"]]}


def sources(result: Result | None) -> list[tuple[str, list[str]]]:
    """[(heading, [citations])] for the one fold of the results page."""
    if not result or result.get("error") == "few" and not result.get("fit"):
        return []
    out = []
    if result.get("method") == "pls":
        out.append((de_en("Strukturgleichungsmodell (PLS)", "Structural equation model (PLS)"), list(sem.PLS_SOURCES)))
    else:
        out.append((de_en("Strukturgleichungsmodell (kovarianzbasiert)", "Structural equation model (covariance-based)"),
                    list(sem.CB_SOURCES)))
    out.append((de_en("Strukturgleichungsmodell: Messmodell (AVE, HTMT)", "Structural equation model: measurement model (AVE, HTMT)"),
                list(sem.QUALITY_SOURCES)))
    if any(e.get("indirect") for e in (result.get("hyps") or {}).values()):
        out.append((de_en("Strukturgleichungsmodell: indirekte Effekte", "Structural equation model: indirect effects"),
                    [sem.MACKINNON, sem.PREACHER, sem.SOBEL]))
    hyps = (result.get("hyps") or {}).values()
    if any(e.get("moderation") or e.get("groups") for e in hyps):
        found = [sem.MARSH, sem.LIN] if any(e.get("moderation") for e in hyps) else []
        if any(e.get("groups") for e in hyps):
            found.append(sem.MEREDITH)
        if result.get("method") == "pls":
            found.append(sem.HAIR)
        if any(e.get("modmed") for e in hyps) or result.get("binary"):  # moderated mediation, effects per group
            found.append(sem.HAYES)
        if any(e.get("moderation") for e in hyps) and result.get("method") != "pls":  # the region of significance
            found.append(sem.JOHNSON_NEYMAN)
        out.append((de_en("Strukturgleichungsmodell: Moderation", "Structural equation model: moderation"), found))
    out.append((de_en("Strukturgleichungsmodell: Stichprobengröße", "Structural equation model: sample size"), [sem.WOLF]))
    out.append((de_en("Strukturgleichungsmodell: Zahl der Bootstrap-Ziehungen", "Structural equation model: number of bootstrap draws"),
                [sem.STREUKENS]))
    # what the SEM extensions of 2026-10-17 cite on the page, each only where it is shown
    fit = result.get("fit") or {}
    if result.get("method") == "pls" and fit:
        out.append((de_en("Strukturgleichungsmodell (PLS): f², Vorhersagekraft, Diskriminanz",
                          "Structural equation model (PLS): f², predictive power, discriminant validity"),
                    [sem.COHEN_1988, sem.SHMUELI, sem.FRANKE_SARSTEDT]))
    elif fit.get("quality", {}).get("htmt"):
        out.append((de_en("Strukturgleichungsmodell: HTMT mit Bootstrap-Grenze", "Structural equation model: HTMT with bootstrap bound"),
                    [sem.FRANKE_SARSTEDT]))
    if fit:  # the two steps, α, ρ_A, R² in words, total effects (two-step check 2026-10-26)
        out.append((de_en("Strukturgleichungsmodell: Bewertung in zwei Schritten", "Structural equation model: evaluation in two steps"),
                    [sem.HAIR, sem.HAIR_2011, sem.HAIR_2019] + ([sem.DIJKSTRA] if result.get("method") == "pls" else [])))
    if (result.get("spec") or {}).get("higher") and result.get("method") == "pls":  # higher-order constructs
        out.append((de_en("Strukturgleichungsmodell (PLS): Konstrukte höherer Ordnung", "Structural equation model (PLS): higher-order constructs"),
                    [sem.BECKER_2012, sem.SARSTEDT_2019]))
    if fit.get("formative"):  # the check of formative constructs (formative check 2026-10-26)
        out.append((de_en("Strukturgleichungsmodell (PLS): formative Konstrukte", "Structural equation model (PLS): formative constructs"),
                    list(sem.FORMATIVE_SOURCES)))
    if result.get("single"):
        out.append((de_en("Strukturgleichungsmodell: Einzelfragen mit Reliabilität", "Structural equation model: single questions with a reliability"),
                    [sem.PETRESCU]))
    if result.get("missing") == "fiml":
        out.append((de_en("Strukturgleichungsmodell: fehlende Werte (FIML, MLR)", "Structural equation model: missing values (FIML, MLR)"),
                    list(sem_means.FIML_SOURCES)))
    if result.get("ordinal"):
        out.append((de_en("Strukturgleichungsmodell: geordnete Kategorien (WLSMV)", "Structural equation model: ordered categories (WLSMV)"),
                    list(sem_ordinal.SOURCES)))
    if result.get("weighted"):
        out.append((de_en("Strukturgleichungsmodell: Gewichte", "Structural equation model: weights"), [sem.ASPAROUHOV_2005]))
    if result.get("invariance") and not (result.get("invariance") or {}).get("error"):
        out.append((de_en("Strukturgleichungsmodell: Messinvarianz", "Structural equation model: measurement invariance"),
                    list(sem_means.SOURCES)))
    if result.get("compare") and not (result.get("compare") or {}).get("error"):
        out.append((de_en("Strukturgleichungsmodell: Konkurrenzmodell", "Structural equation model: competing model"),
                    [sem_means.SATORRA_BENTLER_2001, sem.BURNHAM]))
    return out
