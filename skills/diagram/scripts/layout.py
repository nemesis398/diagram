"""The six kinds of diagram. Each draws its figure at any origin; place() frames it."""

import math

from excalidraw import mix, text_height, text_width, wrap

LABEL, TITLE, CAPTION, SMALL = 20, 28, 18, 18
MARGIN = 40


def accent(profile, role):
    return profile["accents"][profile["roles"][role] % len(profile["accents"])]


def nth_accent(profile, i):
    return profile["accents"][i % len(profile["accents"])]


def fit(labels, size, min_w, min_h, pad_w=40, pad_h=32):
    w = max([min_w] + [text_width(t, size) + pad_w for t in labels])
    h = max([min_h] + [text_height(t, size) + pad_h for t in labels])
    return w, h


def flow(sc, m, p):
    horizontal = len(m["steps"]) <= 4
    labels = [wrap(s, 16 if horizontal else 30) for s in m["steps"]]
    w, h = fit(labels, LABEL, 160, 80)
    color = accent(p, "primary")
    boxes = []
    for i, label in enumerate(labels):
        x, y = (i * (w + 90), 0) if horizontal else (0, i * (h + 64))
        boxes.append(sc.box(x, y, w, h, label, color))
    for a, b in zip(boxes, boxes[1:]):
        if horizontal:
            start, end = (a["x"] + w + 8, a["y"] + h / 2), (b["x"] - 8, b["y"] + h / 2)
        else:
            start, end = (a["x"] + w / 2, a["y"] + h + 8), (b["x"] + w / 2, b["y"] - 8)
        sc.arrow(start, end, a, b)


def stack(sc, m, p):
    labels = [wrap(s, 36) for s in m["steps"]]
    w, h = fit(labels, LABEL, 380, 64, pad_h=28)
    for i, label in enumerate(labels):
        sc.box(0, i * (h + 10), w, h, label, nth_accent(p, i))


def hub(sc, m, p):
    center = wrap(m["center"], 18)
    cw = text_width(center, LABEL) * 1.42 + 48
    ch = text_height(center, LABEL) * 1.42 + 48
    labels = [wrap(b, 18) for b in m["branches"]]
    bw, bh = fit(labels, LABEL, 150, 64, pad_h=28)
    rx, ry = cw / 2 + bw / 2 + 150, ch / 2 + bh / 2 + 90
    hub_el = sc.box(-cw / 2, -ch / 2, cw, ch, center, accent(p, "secondary"), shape="ellipse")
    color = accent(p, "primary")
    n = len(labels)
    for i, label in enumerate(labels):
        angle = -math.pi / 2 + 2 * math.pi * i / n
        bx, by = rx * math.cos(angle), ry * math.sin(angle)
        box = sc.box(bx - bw / 2, by - bh / 2, bw, bh, label, color)
        # Leave the ellipse and enter the box along the line between centers.
        t_e = 1 / math.hypot(bx / (cw / 2), by / (ch / 2))
        t_b = min(bw / 2 / abs(bx) if bx else math.inf, bh / 2 / abs(by) if by else math.inf)
        length = math.hypot(bx, by)
        g = 8 / length
        start = (bx * (t_e + g), by * (t_e + g))
        end = (bx * (1 - t_b - g), by * (1 - t_b - g))
        sc.arrow(start, end, hub_el, box, head=False)


def timeline(sc, m, p):
    whens = [wrap(pt["when"], 16) for pt in m["points"]]
    labels = [wrap(pt["label"], 16) for pt in m["points"]]
    spacing = max([190] + [text_width(t, SMALL) + 40 for t in labels + whens])
    n = len(labels)
    sc.arrow((-60, 0), ((n - 1) * spacing + 70, 0), head=True)
    color = accent(p, "primary")
    for i, (when, label) in enumerate(zip(whens, labels)):
        x = i * spacing
        sc.dot(x, 0, 9, color)
        ww, wh = text_width(when, SMALL), text_height(when, SMALL)
        sc.text(x - ww / 2, -20 - wh, when, SMALL, color=color, align="center")
        lw = text_width(label, SMALL)
        sc.text(x - lw / 2, 22, label, SMALL, align="center")


def _columns(sc, p, headings, items, gap, colors):
    heads = [wrap(h, 18) for h in headings]
    cells = [[wrap(it, 22) for it in col] for col in items]
    flat = [c for col in cells for c in col]
    w, hh = fit(heads + flat, LABEL, 220, 56, pad_h=24)
    rows = max(len(col) for col in cells)
    row_h = [max([56] + [text_height(col[r], SMALL) + 24 for col in cells if r < len(col)])
             for r in range(rows)]
    tint = p.get("tint", 0.2) / 2
    for c, (head, col) in enumerate(zip(heads, cells)):
        x = c * (w + gap)
        sc.box(x, 0, w, hh, head, colors[c])
        y = hh + 14
        for r, cell in enumerate(col):
            box = sc.box(x, y, w, row_h[r], cell, colors[c], size=SMALL)
            box["backgroundColor"] = mix(colors[c], p["background"], tint)
            y += row_h[r] + 10
    return w, hh, sum(row_h) + 10 * (rows - 1)


def compare(sc, m, p):
    cols = m["columns"]
    _columns(sc, p, [c["heading"] for c in cols], [c["items"] for c in cols], 40,
             [nth_accent(p, i) for i in range(len(cols))])


def before_after(sc, m, p):
    as_list = [v if isinstance(v, list) else [v] for v in (m["before"], m["after"])]
    labels = m.get("labels") or ["Before", "After"]
    w, hh, body = _columns(sc, p, labels, as_list, 130,
                           [accent(p, "before"), accent(p, "after")])
    y = hh + 14 + body / 2
    sc.arrow((w + 20, y), (w + 110, y), head=True)


KINDS = {"flow": flow, "stack": stack, "hub": hub, "timeline": timeline,
         "compare": compare, "before-after": before_after}


def place(sc, m, p):
    """Draw the figure, then put the title above it and the caption below it."""
    KINDS[m.get("kind", "flow")](sc, m, p)
    x0, y0, x1, y1 = sc.bbox()
    top = MARGIN
    title = m.get("title")
    if title:
        top += text_height(title, TITLE) + 28
    sc.shift(MARGIN - x0, top - y0)
    if title:
        sc.text(MARGIN, MARGIN, title, TITLE)
    caption = m.get("caption")
    if caption:
        width = max(x1 - x0, text_width(title or "", TITLE))
        chars = max(60, int(width / (CAPTION * 0.56)))
        sc.text(MARGIN, top + (y1 - y0) + 32, wrap(caption, chars), CAPTION, color=p["muted"])
