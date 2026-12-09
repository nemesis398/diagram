"""Excalidraw elements and the .excalidraw.md file the Obsidian plugin opens.

The file is Markdown with frontmatter, a "## Text Elements" section that lists
every text element as "<text> ^<id>", and the drawing as uncompressed JSON
under "## Drawing". The plugin uses each element id as the anchor of its text,
so every id here is exactly eight letters and digits.
"""

import hashlib
import json

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
LINE_HEIGHT = 1.25
CHAR_WIDTH = 0.56  # average glyph width of a sans font, as a share of the size
SOURCE = "https://github.com/zsviczian/obsidian-excalidraw-plugin"


def text_width(text, size):
    return max((len(line) for line in text.split("\n")), default=0) * size * CHAR_WIDTH


def text_height(text, size):
    return (text.count("\n") + 1) * size * LINE_HEIGHT


def wrap(text, max_chars):
    """Wrap at word boundaries so no line is longer than max_chars."""
    lines = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            if line and len(line) + 1 + len(word) > max_chars:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}" if line else word
        lines.append(line)
    return "\n".join(lines)


def mix(color, base, share):
    """Blend share of color into base; both are #rrggbb."""
    c = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(base[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(b[i] + (c[i] - b[i]) * share):02x}" for i in range(3))


class Scene:
    """Collects elements with stable ids, so the same model gives the same file."""

    def __init__(self, profile, salt):
        self.profile = profile
        self.salt = salt
        self.count = 0
        self.elements = []

    def _hash(self):
        self.count += 1
        return int.from_bytes(hashlib.sha256(f"{self.salt}:{self.count}".encode()).digest()[:12], "big")

    def _id(self):
        n, out = self._hash(), ""
        for _ in range(8):
            n, r = divmod(n, 62)
            out += ALPHABET[r]
        return out

    def _base(self, kind, x, y, w, h, stroke, fill="transparent", **extra):
        el = {
            "id": self._id(), "type": kind,
            "x": round(x, 2), "y": round(y, 2), "width": round(w, 2), "height": round(h, 2),
            "angle": 0, "strokeColor": stroke, "backgroundColor": fill,
            "fillStyle": "solid", "strokeWidth": 2, "strokeStyle": "solid",
            "roughness": self.profile.get("roughness", 0), "opacity": 100,
            "groupIds": [], "frameId": None, "roundness": None,
            "seed": self._hash() % 2_000_000_000, "version": 1,
            "versionNonce": self._hash() % 2_000_000_000, "isDeleted": False,
            "boundElements": [], "updated": 1, "link": None, "locked": False,
        }
        el.update(extra)
        self.elements.append(el)
        return el

    def text(self, x, y, text, size, color=None, align="left", width=None, container=None):
        w = width if width is not None else text_width(text, size)
        return self._base(
            "text", x, y, w, text_height(text, size), color or self.profile["text"],
            text=text, originalText=text, fontSize=size,
            fontFamily=self.profile.get("font_family", 2), textAlign=align,
            verticalAlign="middle" if container else "top",
            containerId=container, autoResize=True, lineHeight=LINE_HEIGHT,
        )

    def box(self, x, y, w, h, label, accent, size=20, shape="rectangle", align="center"):
        """A shape with its label bound inside, centered."""
        fill = mix(accent, self.profile["background"], self.profile.get("tint", 0.2))
        extra = {"roundness": {"type": 3}} if shape == "rectangle" else {}
        shape_el = self._base(shape, x, y, w, h, accent, fill, **extra)
        tw, th = text_width(label, size), text_height(label, size)
        tx = x + (w - tw) / 2 if align == "center" else x + 16
        t = self.text(tx, y + (h - th) / 2, label, size, align=align, container=shape_el["id"])
        shape_el["boundElements"].append({"type": "text", "id": t["id"]})
        return shape_el

    def arrow(self, start, end, a=None, b=None, head=True, color=None):
        (x1, y1), (x2, y2) = start, end
        el = self._base(
            "arrow", x1, y1, abs(x2 - x1), abs(y2 - y1), color or self.profile["line"],
            points=[[0, 0], [round(x2 - x1, 2), round(y2 - y1, 2)]],
            lastCommittedPoint=None, startArrowhead=None,
            endArrowhead="arrow" if head else None, elbowed=False,
            roundness={"type": 2},
            startBinding={"elementId": a["id"], "focus": 0, "gap": 6} if a else None,
            endBinding={"elementId": b["id"], "focus": 0, "gap": 6} if b else None,
        )
        for shape in (a, b):
            if shape:
                shape["boundElements"].append({"type": "arrow", "id": el["id"]})
        return el

    def dot(self, cx, cy, r, accent):
        return self._base("ellipse", cx - r, cy - r, 2 * r, 2 * r, accent, accent)

    def bbox(self):
        xs, ys = [], []
        for e in self.elements:
            if e["type"] == "arrow":
                for px, py in e["points"]:
                    xs.append(e["x"] + px)
                    ys.append(e["y"] + py)
            else:
                xs += [e["x"], e["x"] + e["width"]]
                ys += [e["y"], e["y"] + e["height"]]
        return min(xs), min(ys), max(xs), max(ys)

    def shift(self, dx, dy):
        for e in self.elements:
            e["x"] = round(e["x"] + dx, 2)
            e["y"] = round(e["y"] + dy, 2)


def to_markdown(scene):
    texts = [e for e in scene.elements if e["type"] == "text"]
    drawing = {
        "type": "excalidraw", "version": 2, "source": SOURCE,
        "elements": scene.elements,
        "appState": {"gridSize": None, "viewBackgroundColor": scene.profile["background"]},
        "files": {},
    }
    parts = [
        "---\n\nexcalidraw-plugin: parsed\ntags: [excalidraw]\n\n---\n",
        "\n# Excalidraw Data\n\n## Text Elements\n",
        "".join(f"{t['text']} ^{t['id']}\n\n" for t in texts),
        "%%\n## Drawing\n```json\n",
        json.dumps(drawing, indent=1, ensure_ascii=False),
        "\n```\n%%\n",
    ]
    return "".join(parts)


def read_drawing(text):
    """Return the drawing dict from an .excalidraw.md written by to_markdown.

    to_markdown writes the drawing last, so the last block is the real one even
    if a text above it happens to read like a block.
    """
    head = "\n## Drawing\n```json\n"
    start = text.rfind(head)
    end = text.find("\n```", start + len(head)) if start >= 0 else -1
    if end < 0:
        raise ValueError("no uncompressed '## Drawing' json block; decompress the file in Obsidian first")
    try:
        return json.loads(text[start + len(head):end])
    except ValueError as exc:
        raise ValueError(f"the '## Drawing' block is not valid JSON ({exc})") from exc
