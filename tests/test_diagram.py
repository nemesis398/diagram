"""Tests for the diagram skill's builder and renderer.

Run from the repository root:  python3 -m unittest discover -s tests
The render test needs rsvg-convert on PATH (or DIAGRAM_RSVG); it is skipped
without it.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "diagram" / "scripts"
CLI = SCRIPTS / "diagram.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
KINDS = ["flow", "stack", "hub", "timeline", "compare", "before-after"]

sys.path.insert(0, str(SCRIPTS))


def run(args, env_extra=None, home=None):
    env = {k: v for k, v in os.environ.items() if k != "DIAGRAM_PROFILES"}
    if home is not None:
        env["HOME"] = str(home)
    env.update(env_extra or {})
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        capture_output=True, text=True, env=env, check=False,
    )


def split_file(text):
    """Return (frontmatter, text-elements section, drawing JSON)."""
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "no frontmatter"
    front = m.group(1)
    te = re.search(r"\n## Text Elements\n(.*?)\n%%\n## Drawing\n", text, re.S)
    assert te, "no '## Text Elements' section followed by '%%' and '## Drawing'"
    dr = re.search(r"\n## Drawing\n```json\n(.*)\n```\n%%\s*$", text, re.S)
    assert dr, "no json drawing block"
    return front, te.group(1), json.loads(dr.group(1))


class FormatTest(unittest.TestCase):
    """One fixture per kind produces a file the Obsidian plugin's format accepts."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def build(self, kind):
        out = self.tmp / f"{kind}.excalidraw.md"
        res = run(["build", str(FIXTURES / f"{kind}.json"), str(out)], home=self.tmp)
        self.assertEqual(res.returncode, 0, res.stderr)
        return out.read_text(encoding="utf-8")

    def test_every_kind(self):
        for kind in KINDS:
            with self.subTest(kind=kind):
                front, te_section, drawing = split_file(self.build(kind))
                self.assertIn("excalidraw-plugin: parsed", front)
                self.assertEqual(drawing["type"], "excalidraw")
                self.assertEqual(drawing["version"], 2)
                els = drawing["elements"]
                by_id = {e["id"]: e for e in els}
                self.assertEqual(len(by_id), len(els), "element ids are unique")
                for e in els:
                    self.assertRegex(e["id"], r"^[A-Za-z0-9]{8}$")
                    for key in ("x", "y", "width", "height", "angle", "seed",
                                "version", "versionNonce", "isDeleted",
                                "groupIds", "boundElements", "strokeColor",
                                "backgroundColor", "opacity"):
                        self.assertIn(key, e, f"{e['type']} lacks {key}")
                texts = [e for e in els if e["type"] == "text"]
                self.assertTrue(texts)
                # Every text element is listed with its eight-character anchor.
                for t in texts:
                    entry = f"{t['text']} ^{t['id']}\n"
                    self.assertIn(entry, te_section + "\n")
                    self.assertEqual(t["text"], t["originalText"])
                anchors = re.findall(r" \^([A-Za-z0-9]+)$", te_section, re.M)
                self.assertEqual(sorted(anchors), sorted(t["id"] for t in texts))
                self.assertTrue(all(len(a) == 8 for a in anchors))
                # Bindings point at real elements, in both directions.
                for t in texts:
                    if t["containerId"]:
                        box = by_id[t["containerId"]]
                        self.assertIn({"type": "text", "id": t["id"]},
                                      box["boundElements"])
                for a in (e for e in els if e["type"] == "arrow"):
                    self.assertEqual(len(a["points"]), 2)
                    for side in ("startBinding", "endBinding"):
                        b = a[side]
                        if b:
                            self.assertIn({"type": "arrow", "id": a["id"]},
                                          by_id[b["elementId"]]["boundElements"])

    def test_output_is_stable(self):
        self.assertEqual(self.build("flow"), self.build("flow"))

    def test_flow_has_arrows_and_stack_has_none(self):
        _, _, flow = split_file(self.build("flow"))
        _, _, stack = split_file(self.build("stack"))
        self.assertEqual(sum(e["type"] == "arrow" for e in flow["elements"]), 4)
        self.assertEqual(sum(e["type"] == "arrow" for e in stack["elements"]), 0)


class RefuseTest(unittest.TestCase):
    """A bad model is refused with a message that names the field."""

    def check(self, model, needle):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "m.json"
            src.write_text(json.dumps(model), encoding="utf-8")
            res = run(["build", str(src), str(Path(d) / "o.excalidraw.md")])
            self.assertEqual(res.returncode, 2, res.stderr)
            self.assertIn(needle, res.stderr)
            self.assertFalse((Path(d) / "o.excalidraw.md").exists())

    def test_unknown_kind(self):
        self.check({"kind": "pie", "steps": ["a", "b"]}, "kind")

    def test_too_many_columns(self):
        cols = [{"heading": f"h{i}", "items": ["x"]} for i in range(5)]
        self.check({"kind": "compare", "columns": cols}, "columns")

    def test_long_label(self):
        self.check({"kind": "flow", "steps": ["a" * 41, "b"]}, "steps[0]")

    def test_too_few_steps(self):
        self.check({"kind": "flow", "steps": ["only one"]}, "steps")


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "o.excalidraw.md"

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def colors(self):
        _, _, d = split_file(self.out.read_text(encoding="utf-8"))
        return d["appState"]["viewBackgroundColor"], {e["strokeColor"] for e in d["elements"]}

    def test_missing_private_profile_falls_back_with_warning(self):
        res = run(["build", str(FIXTURES / "flow.json"), str(self.out),
                   "--profile", "work"], home=self.tmp)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("warning", res.stderr.lower())
        self.assertIn("work", res.stderr)
        self.assertIn("catppuccin", res.stderr)
        catppuccin = json.loads((ROOT / "skills/diagram/profiles/catppuccin.json")
                                .read_text(encoding="utf-8"))
        self.assertEqual(self.colors()[0], catppuccin["background"])

    def test_private_profile_found_in_installed_plugin(self):
        pdir = self.tmp / ".claude/plugins/cache/some-market/some-plugin/1.0.0/diagram-profiles"
        pdir.mkdir(parents=True)
        catppuccin = json.loads((ROOT / "skills/diagram/profiles/catppuccin.json")
                                .read_text(encoding="utf-8"))
        prof = dict(catppuccin, name="work", background="#ffffff", text="#111111")
        (pdir / "work.json").write_text(json.dumps(prof), encoding="utf-8")
        res = run(["build", str(FIXTURES / "flow.json"), str(self.out),
                   "--profile", "work"], home=self.tmp)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("warning", res.stderr.lower())
        bg, strokes = self.colors()
        self.assertEqual(bg, "#ffffff")
        self.assertIn("#111111", strokes)


def _el(**kw):
    base = {"id": "x", "type": "rectangle", "x": 0, "y": 0, "width": 100, "height": 50}
    return dict(base, **kw)


def _txt(id, text, **kw):
    return _el(id=id, type="text", text=text, fontSize=20, textAlign="center",
               width=100, height=25, **kw)


class CheckTest(unittest.TestCase):
    def test_overflow_and_overlap_are_reported(self):
        import render
        scene = {"elements": [
            _el(id="a", x=0, y=0, width=60, height=40),
            _txt("ta", "A very long label that cannot fit", containerId="a"),
            _el(id="b", x=500, y=0),
            _el(id="c", x=520, y=10),
        ]}
        out = render.check(scene)
        self.assertTrue(any(l.startswith("overflow:") for l in out), out)
        self.assertTrue(any(l.startswith("overlap:") for l in out), out)

    def test_clean_scene_reports_nothing(self):
        import render
        scene = {"elements": [_el(id="a", width=200, height=60),
                              _txt("ta", "Hi", containerId="a"),
                              _el(id="b", x=400)]}
        self.assertEqual(render.check(scene), [])


class ProfileVersionTest(unittest.TestCase):
    def test_highest_version_wins_numerically(self):
        import diagram
        with tempfile.TemporaryDirectory() as d:
            for v in ("1.9.0", "1.10.0"):
                f = Path(d) / ".claude" / "plugins" / "cache" / "m" / "p" / v / "diagram-profiles"
                f.mkdir(parents=True)
                (f / "zz.json").write_text("{}")
            old = os.environ.get("HOME")
            os.environ["HOME"] = d
            try:
                got = diagram.find_profile("zz")
            finally:
                os.environ["HOME"] = old
            self.assertEqual(got.parent.parent.name, "1.10.0")


@unittest.skipUnless(os.environ.get("DIAGRAM_RSVG") or shutil.which("rsvg-convert"),
                     "rsvg-convert not installed")
class RenderTest(unittest.TestCase):
    def test_render_gives_png(self):
        with tempfile.TemporaryDirectory() as d:
            for kind in KINDS:
                with self.subTest(kind=kind):
                    md = Path(d) / f"{kind}.excalidraw.md"
                    png = Path(d) / f"{kind}.png"
                    self.assertEqual(run(["build", str(FIXTURES / f"{kind}.json"),
                                          str(md)], home=d).returncode, 0)
                    res = run(["render", str(md), str(png)], home=d)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    head = png.read_bytes()[:24]
                    self.assertEqual(head[:8], b"\x89PNG\r\n\x1a\n")
                    width = int.from_bytes(head[16:20], "big")
                    self.assertGreater(width, 300)
                    for word in ("overlap", "overflow", "broken"):
                        self.assertNotIn(word, res.stderr)


if __name__ == "__main__":
    unittest.main()
