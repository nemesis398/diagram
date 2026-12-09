"""Render an .excalidraw.md to PNG for a look, and check its layout.

The drawing becomes SVG here (the element types the builder writes: rectangle,
ellipse, diamond, arrow, line, text), and rsvg-convert from librsvg turns the
SVG into PNG. Strokes are drawn clean, not hand-drawn; positions, sizes,
colors and text are the ones Obsidian loads.
"""

import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

from excalidraw import LINE_HEIGHT, read_drawing, text_height, text_width

FONTS = {1: "Virgil, 'Comic Sans MS', cursive", 3: "'Cascadia Code', monospace",
         8: "'Comic Shanns', monospace"}
SANS = "Helvetica, Arial, 'Liberation Sans', 'DejaVu Sans', sans-serif"
HINT = ("rsvg-convert not found. Install librsvg (NixOS: nix shell nixpkgs#librsvg; "
        "Debian or Ubuntu: apt install librsvg2-bin; macOS: brew install librsvg) "
        "or point DIAGRAM_RSVG at the binary.")


class NoRenderer(Exception):
    """rsvg-convert is not there."""


class RenderFailed(Exception):
    """rsvg-convert ran and failed."""


class BadDrawing(ValueError):
    """The file is not a drawing this renderer can draw safely."""


# Every value that goes into an SVG attribute unquoted by escape() is checked:
# colors against this pattern (no quote, '<' or '&' can pass), numbers as numbers.
COLOR = re.compile(r"#[0-9a-fA-F]{3,8}|[a-zA-Z]{1,30}|(?:rgba?|hsla?)\([0-9.,%\s]*\)")


def _num(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v))


def _color(v, where):
    if not isinstance(v, str) or not COLOR.fullmatch(v):
        raise BadDrawing(f"{where} is not a color: {str(v)[:40]!r}")
    return v


def _validate(e, i):
    if not isinstance(e, dict) or not isinstance(e.get("type"), str):
        raise BadDrawing(f"element {i} is not an Excalidraw element")
    where = f"element {i} ({e['type']})"
    for k in ("x", "y", "width", "height"):
        if not _num(e.get(k)):
            raise BadDrawing(f"{where}: {k} is not a number")
    if e["type"] not in ("rectangle", "ellipse", "diamond", "arrow", "line", "text"):
        return
    _color(e.get("strokeColor"), f"{where}: strokeColor")
    _color(e.get("backgroundColor"), f"{where}: backgroundColor")
    if not _num(e.get("strokeWidth")):
        raise BadDrawing(f"{where}: strokeWidth is not a number")
    if e["type"] in ("arrow", "line"):
        pts = e.get("points")
        if not isinstance(pts, list) or len(pts) < 2 or not all(
                isinstance(p, list) and len(p) == 2 and all(map(_num, p)) for p in pts):
            raise BadDrawing(f"{where}: points must be two or more [x, y] numbers")
    if e["type"] == "text":
        if not isinstance(e.get("text"), str):
            raise BadDrawing(f"{where}: text is not text")
        if not _num(e.get("fontSize")) or e["fontSize"] <= 0:
            raise BadDrawing(f"{where}: fontSize is not a positive number")
        if not _num(e.get("lineHeight", LINE_HEIGHT)):
            raise BadDrawing(f"{where}: lineHeight is not a number")
        if e.get("textAlign", "left") not in ("left", "center", "right"):
            raise BadDrawing(f"{where}: textAlign is not left, center or right")
        if not isinstance(e.get("fontFamily", 2), int):
            raise BadDrawing(f"{where}: fontFamily is not a number")
        if e.get("containerId") is not None and not isinstance(e["containerId"], str):
            raise BadDrawing(f"{where}: containerId is not text")


def validate(drawing):
    """Raise BadDrawing unless every value to_svg and check use is safe and typed."""
    if not isinstance(drawing, dict) or not isinstance(drawing.get("elements"), list):
        raise BadDrawing("the drawing has no list of elements")
    els = [e for e in drawing["elements"] if not (isinstance(e, dict) and e.get("isDeleted"))]
    if not els:
        raise BadDrawing("the drawing has no elements")
    for i, e in enumerate(els):
        _validate(e, i)
        if not isinstance(e.get("id", ""), str):
            raise BadDrawing(f"element {i}: id is not text")
    app = drawing.get("appState", {})
    if not isinstance(app, dict):
        raise BadDrawing("appState is not an object")
    _color(app.get("viewBackgroundColor", "#ffffff"), "appState.viewBackgroundColor")


def _radius(e):
    if not e.get("roundness"):
        return 0
    m = min(e["width"], e["height"])
    return m * 0.25 if m <= 128 else 32


def _shape(e):
    x, y, w, h = e["x"], e["y"], e["width"], e["height"]
    paint = (f'stroke="{e["strokeColor"]}" stroke-width="{e["strokeWidth"]}" '
             f'fill="{e["backgroundColor"] if e["backgroundColor"] != "transparent" else "none"}"')
    if e.get("strokeStyle") == "dashed":
        paint += ' stroke-dasharray="8 6"'
    t = e["type"]
    if t == "rectangle":
        r = _radius(e)
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" {paint}/>'
    if t == "ellipse":
        return (f'<ellipse cx="{x + w / 2}" cy="{y + h / 2}" rx="{w / 2}" ry="{h / 2}" '
                f'{paint}/>')
    if t == "diamond":
        pts = f"{x + w / 2},{y} {x + w},{y + h / 2} {x + w / 2},{y + h} {x},{y + h / 2}"
        return f'<polygon points="{pts}" {paint}/>'
    if t in ("arrow", "line"):
        pts = [(x + px, y + py) for px, py in e["points"]]
        line = " ".join(f"{px},{py}" for px, py in pts)
        out = (f'<polyline points="{line}" fill="none" stroke="{e["strokeColor"]}" '
               f'stroke-width="{e["strokeWidth"]}" stroke-linecap="round"/>')
        heads = [(pts[-1], pts[-2], e.get("endArrowhead")),
                 (pts[0], pts[1], e.get("startArrowhead"))]
        for tip, prev, head in heads:
            if head:
                ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
                wing = [(tip[0] - 16 * math.cos(ang + s), tip[1] - 16 * math.sin(ang + s))
                        for s in (0.45, -0.45)]
                out += (f'<polyline points="{wing[0][0]},{wing[0][1]} {tip[0]},{tip[1]} '
                        f'{wing[1][0]},{wing[1][1]}" fill="none" '
                        f'stroke="{e["strokeColor"]}" stroke-width="{e["strokeWidth"]}" '
                        'stroke-linecap="round" stroke-linejoin="round"/>')
        return out
    if t == "text":
        size = e["fontSize"]
        family = FONTS.get(e.get("fontFamily"), SANS)
        anchor = {"left": "start", "center": "middle", "right": "end"}[e.get("textAlign", "left")]
        ax = {"start": x, "middle": x + w / 2, "end": x + w}[anchor]
        step = size * e.get("lineHeight", LINE_HEIGHT)
        spans = "".join(
            f'<tspan x="{ax}" y="{y + i * step + step / 2 + size * 0.35}">{escape(line)}</tspan>'
            for i, line in enumerate(e["text"].split("\n")))
        return (f'<text font-family="{escape(family)}" font-size="{size}" '
                f'fill="{e["strokeColor"]}" text-anchor="{anchor}">{spans}</text>')
    return ""


def to_svg(drawing, pad=20):
    els = [e for e in drawing["elements"] if not e.get("isDeleted")]
    xs, ys = [], []
    for e in els:
        if e["type"] in ("arrow", "line"):
            xs += [e["x"] + p[0] for p in e["points"]]
            ys += [e["y"] + p[1] for p in e["points"]]
        else:
            xs += [e["x"], e["x"] + e["width"]]
            ys += [e["y"], e["y"] + e["height"]]
    x0, y0 = min(xs) - pad, min(ys) - pad
    w, h = max(xs) - x0 + pad, max(ys) - y0 + pad
    bg = drawing.get("appState", {}).get("viewBackgroundColor", "#ffffff")
    body = "\n".join(_shape(e) for e in els)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" '
            f'viewBox="{x0} {y0} {w} {h}">\n'
            f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="{bg}"/>\n{body}\n</svg>\n')


def _box(e):
    if e["type"] == "text":
        tw = text_width(e["text"], e["fontSize"])
        th = text_height(e["text"], e["fontSize"])
        if e.get("textAlign") == "center":
            return e["x"] + e["width"] / 2 - tw / 2, e["y"], tw, th
        return e["x"], e["y"], tw, th
    return e["x"], e["y"], e["width"], e["height"]


def _hits(a, b, gap=0):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw + gap and bx < ax + aw + gap and ay < by + bh + gap and by < ay + ah + gap


def check(drawing):
    """Return a line per text that overflows its shape and per overlapping pair."""
    els = [e for e in drawing["elements"] if not e.get("isDeleted")]
    by_id = {e["id"]: e for e in els}
    out = []
    name = {}
    for e in els:
        if e["type"] == "text":
            name[e["id"]] = e["text"].split("\n")[0]
            if e.get("containerId"):
                name[e["containerId"]] = name[e["id"]]
    for t in (e for e in els if e["type"] == "text" and e.get("containerId")):
        box = by_id.get(t["containerId"])
        if box is None:
            out.append(f"broken: text '{name[t['id']]}' points at a missing container")
            continue
        room = 0.70 if box["type"] in ("ellipse", "diamond") else 1.0
        _, _, tw, th = _box(t)
        if tw > box["width"] * room - 10 or th > box["height"] * room - 10:
            out.append(f"overflow: text '{name[t['id']]}' does not fit its {box['type']}")
    solid = [e for e in els if e["type"] in ("rectangle", "ellipse", "diamond")
             or (e["type"] == "text" and not e.get("containerId"))]
    for i, a in enumerate(solid):
        for b in solid[i + 1:]:
            if _hits(_box(a), _box(b), gap=4):
                out.append(f"overlap: '{name.get(a['id'], a['type'])}' and "
                           f"'{name.get(b['id'], b['type'])}'")
    return out


def find_rsvg():
    exe = os.environ.get("DIAGRAM_RSVG") or shutil.which("rsvg-convert")
    if not exe:
        raise NoRenderer(HINT)
    return exe


def render(md_path, png_path, scale=2.0):
    """Render md_path to png_path and return the layout check's lines.

    Raises BadDrawing for a file that is not a drawing this module can draw,
    NoRenderer when rsvg-convert is missing, RenderFailed when it fails.
    """
    try:
        drawing = read_drawing(Path(md_path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise BadDrawing(f"cannot read it ({exc})") from exc
    except ValueError as exc:
        raise BadDrawing(str(exc)) from exc
    validate(drawing)
    svg_text = to_svg(drawing)
    exe = find_rsvg()
    with tempfile.TemporaryDirectory() as tmp:
        svg = Path(tmp) / "drawing.svg"
        svg.write_text(svg_text, encoding="utf-8")
        try:
            res = subprocess.run([exe, "-z", str(scale), "-o", str(png_path), str(svg)],
                                 capture_output=True, text=True, check=False)
        except OSError as exc:
            raise NoRenderer(f"cannot run {exe} ({exc}). {HINT}") from exc
    if res.returncode != 0:
        raise RenderFailed(f"rsvg-convert failed (exit {res.returncode}): "
                           f"{res.stderr.strip() or 'no message'}")
    return check(drawing)
