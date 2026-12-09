#!/usr/bin/env python3
"""Build an Excalidraw diagram from a small JSON model, and render it to PNG.

  diagram.py build MODEL.json OUT.excalidraw.md [--profile NAME]
  diagram.py render IN.excalidraw.md OUT.png [--scale 2]

Exit codes: 0 done, 2 the model or profile is refused, 3 no renderer found.
Python 3.10 or later, standard library only.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from excalidraw import Scene, to_markdown  # noqa: E402
import layout  # noqa: E402

BUNDLED = Path(__file__).resolve().parent.parent / "profiles"
DEFAULT_PROFILE = "catppuccin"
PLUGIN_GLOBS = ("cache/*/*/*/diagram-profiles", "marketplaces/*/diagram-profiles",
                "marketplaces/*/plugins/*/diagram-profiles")
LIMITS = {"label": 40, "when": 20, "heading": 30, "title": 60, "caption": 120}
COUNTS = {"flow": (2, 7), "stack": (2, 6), "hub": (2, 8), "timeline": (2, 8),
          "compare": (2, 4), "items": (1, 6), "before-after": (1, 6)}


class Refused(Exception):
    pass


def warn(msg):
    print(f"warning: {msg}", file=sys.stderr)


# --- the model ---------------------------------------------------------------

def validate(m):
    errs = []

    def text(path, v, limit):
        if not isinstance(v, str) or not v.strip():
            errs.append(f"{path}: must be non-empty text")
        elif len(v) > limit:
            errs.append(f"{path}: {len(v)} characters, the limit is {limit}; shorten it "
                        "or split the diagram")

    def many(path, seq, key):
        lo, hi = COUNTS[key]
        if not isinstance(seq, list) or not lo <= len(seq) <= hi:
            errs.append(f"{path}: needs a list of {lo} to {hi} entries")
            return False
        return True

    if not isinstance(m, dict):
        raise Refused("the model must be a JSON object")
    kind = m.get("kind", "flow")
    if kind not in layout.KINDS:
        raise Refused(f"kind: '{kind}' is not one of {', '.join(layout.KINDS)}")
    for key in ("title", "caption"):
        if key in m:
            text(key, m[key], LIMITS[key])
    if kind in ("flow", "stack") and many("steps", m.get("steps"), kind):
        for i, s in enumerate(m["steps"]):
            text(f"steps[{i}]", s, LIMITS["label"])
    elif kind == "hub":
        text("center", m.get("center"), LIMITS["label"])
        if many("branches", m.get("branches"), "hub"):
            for i, s in enumerate(m["branches"]):
                text(f"branches[{i}]", s, LIMITS["label"])
    elif kind == "timeline" and many("points", m.get("points"), "timeline"):
        for i, pt in enumerate(m["points"]):
            pt = pt if isinstance(pt, dict) else {}
            text(f"points[{i}].when", pt.get("when"), LIMITS["when"])
            text(f"points[{i}].label", pt.get("label"), LIMITS["label"])
    elif kind == "compare" and many("columns", m.get("columns"), "compare"):
        for i, col in enumerate(m["columns"]):
            col = col if isinstance(col, dict) else {}
            text(f"columns[{i}].heading", col.get("heading"), LIMITS["heading"])
            if many(f"columns[{i}].items", col.get("items"), "items"):
                for j, it in enumerate(col["items"]):
                    text(f"columns[{i}].items[{j}]", it, LIMITS["label"])
    elif kind == "before-after":
        for side in ("before", "after"):
            v = m.get(side)
            v = [v] if isinstance(v, str) else v
            if many(side, v, "before-after"):
                for j, it in enumerate(v):
                    text(f"{side}[{j}]" if isinstance(m[side], list) else side, it,
                         LIMITS["label"])
        if "labels" in m:
            if isinstance(m["labels"], list) and len(m["labels"]) == 2:
                for j, it in enumerate(m["labels"]):
                    text(f"labels[{j}]", it, LIMITS["heading"])
            else:
                errs.append("labels: needs exactly two entries, before and after")
    if errs:
        raise Refused("\n".join(errs))
    return kind


# --- profiles ----------------------------------------------------------------

def find_profile(name):
    bundled = BUNDLED / f"{name}.json"
    if bundled.is_file():
        return bundled
    for d in filter(None, os.environ.get("DIAGRAM_PROFILES", "").split(os.pathsep)):
        if (Path(d) / f"{name}.json").is_file():
            return Path(d) / f"{name}.json"
    root = Path.home() / ".claude" / "plugins"
    hits = [p for g in PLUGIN_GLOBS for p in root.glob(f"{g}/{name}.json")]
    return max(hits, key=_plugin_rank) if hits else None


def _plugin_rank(path):
    """Highest version wins; a version folder that is not numbers ranks by age."""
    try:
        ver = tuple(int(x) for x in path.parent.parent.name.split("."))
    except ValueError:
        ver = None
    return (ver is not None, ver or (), path.stat().st_mtime)


def load_profile(name):
    if not re.fullmatch(r"[a-z0-9-]+", name):
        raise Refused(f"profile: '{name}' is not a profile name (letters, digits, hyphens)")
    base = json.loads((BUNDLED / f"{DEFAULT_PROFILE}.json").read_text(encoding="utf-8"))
    path = find_profile(name)
    if path is None:
        warn(f"profile '{name}' was not found in DIAGRAM_PROFILES or in an installed "
             f"plugin's diagram-profiles folder; using {DEFAULT_PROFILE} instead")
        return base
    try:
        prof = json.loads(path.read_text(encoding="utf-8"))
        colors = [prof[k] for k in ("background", "text", "muted", "line")] + prof["accents"]
        if len(prof["accents"]) < 6 or not all(
                isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in colors):
            raise ValueError("needs background, text, muted, line and six or more "
                             "accents as #rrggbb")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        warn(f"profile '{name}' at {path} is unusable ({exc}); using {DEFAULT_PROFILE} instead")
        return base
    return {**base, **prof}


# --- commands ----------------------------------------------------------------

def build(args):
    try:
        model = json.loads(Path(args.model).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"model: cannot read {args.model}: {exc}") from exc
    kind = validate(model)
    profile = load_profile(args.profile)
    scene = Scene(profile, salt=json.dumps(model, sort_keys=True) + profile["name"])
    layout.place(scene, {**model, "kind": kind}, profile)
    out = Path(args.out)
    if not out.name.endswith(".excalidraw.md"):
        raise Refused("out: the file name must end in .excalidraw.md")
    out.write_text(to_markdown(scene), encoding="utf-8")
    print(out)


def render(args):
    import render as r
    try:
        lines = r.render(Path(args.drawing), Path(args.png), args.scale)
    except r.NoRenderer as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(3)
    for line in lines:
        print(line, file=sys.stderr)
    print(args.png)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="model JSON to .excalidraw.md")
    b.add_argument("model")
    b.add_argument("out")
    b.add_argument("--profile", default=DEFAULT_PROFILE)
    r = sub.add_parser("render", help=".excalidraw.md to PNG, with layout checks")
    r.add_argument("drawing")
    r.add_argument("png")
    r.add_argument("--scale", type=float, default=2.0)
    args = ap.parse_args(argv)
    try:
        (build if args.cmd == "build" else render)(args)
    except Refused as exc:
        print(f"refused:\n{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
