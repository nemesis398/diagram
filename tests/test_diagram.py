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


class ForgeTest(unittest.TestCase):
    """Text that could forge a line of the file is refused, in every text field."""

    def refused(self, model, needle):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "m.json"
            src.write_text(json.dumps(model), encoding="utf-8")
            out = Path(d) / "o.excalidraw.md"
            res = run(["build", str(src), str(out)], home=d)
            self.assertEqual(res.returncode, 2, res.stderr)
            self.assertIn("refused", res.stderr.lower())
            self.assertIn(needle, res.stderr)
            self.assertFalse(out.exists())

    def test_forged_drawing_block(self):
        self.refused({"kind": "flow", "steps": ["a\n%%\n## Drawing\n```json\n{}\n```", "b"]},
                     "steps[0]")

    def test_forged_anchor(self):
        self.refused({"kind": "flow", "steps": ["fake ^abcdefgh\nreal", "b"]}, "steps[0]")

    def test_anchor_forged_by_wrapping(self):
        # wrap() breaks after '^abcdefgh', which would end a line like an anchor.
        self.refused({"kind": "flow", "steps": ["aaa ^abcdefgh bbbbbbbbbbbbbbbb", "b"]},
                     "steps[0]")

    def test_control_characters_in_every_field(self):
        bad = {"tab": "a\tb", "cr": "a\rb", "nul": "a\x00b", "line separator": "a\u2028b",
               "paragraph separator": "a\u2029b"}
        for name, s in bad.items():
            models = {
                "title": ({"kind": "flow", "title": s, "steps": ["a", "b"]}, "title"),
                "caption": ({"kind": "flow", "caption": s, "steps": ["a", "b"]}, "caption"),
                "center": ({"kind": "hub", "center": s, "branches": ["a", "b"]}, "center"),
                "when": ({"kind": "timeline", "points": [{"when": s, "label": "a"},
                                                          {"when": "b", "label": "c"}]},
                         "points[0].when"),
                "heading": ({"kind": "compare", "columns": [{"heading": s, "items": ["a"]},
                                                            {"heading": "b", "items": ["c"]}]},
                            "columns[0].heading"),
                "labels": ({"kind": "before-after", "before": "a", "after": "b",
                            "labels": ["x", s]}, "labels[1]"),
            }
            for field, (model, needle) in models.items():
                with self.subTest(char=name, field=field):
                    self.refused(model, needle)

    def test_non_string_kind(self):
        self.refused({"kind": ["flow"], "steps": ["a", "b"]}, "kind")

    def test_missing_output_folder(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "nowhere" / "o.excalidraw.md"
            res = run(["build", str(FIXTURES / "flow.json"), str(out)], home=d)
            self.assertEqual(res.returncode, 2, res.stderr)
            self.assertIn("refused", res.stderr.lower())
            self.assertIn("nowhere", res.stderr)

    def test_reader_takes_the_last_drawing_block(self):
        from excalidraw import read_drawing
        text = ("## Text Elements\nx\n## Drawing\n```json\n{\"forged\": 1}\n```\n ^abcdefgh\n\n"
                "%%\n## Drawing\n```json\n{\"real\": 1}\n```\n%%\n")
        self.assertEqual(read_drawing(text), {"real": 1})


class BadProfileTest(unittest.TestCase):
    """A profile with bad roles, tint or font falls back to catppuccin with a warning."""

    def test_bad_fields_fall_back(self):
        catppuccin = json.loads((ROOT / "skills/diagram/profiles/catppuccin.json")
                                .read_text(encoding="utf-8"))
        bad = {"partial roles": {"roles": {"primary": 0}},
               "roles not a mapping": {"roles": [0, 1]},
               "role not a number": {"roles": dict(catppuccin["roles"], before="red")},
               "tint not a number": {"tint": "lots"},
               "font not a number": {"font_family": "Comic Sans"},
               "name not text": {"name": 5},
               "not an object": None}
        for case, change in bad.items():
            with self.subTest(case=case), tempfile.TemporaryDirectory() as d:
                prof = [1, 2] if change is None else dict(
                    catppuccin, **{"name": "work", "background": "#ffffff", **change})
                (Path(d) / "work.json").write_text(json.dumps(prof), encoding="utf-8")
                out = Path(d) / "o.excalidraw.md"
                res = run(["build", str(FIXTURES / "before-after.json"), str(out),
                           "--profile", "work"], env_extra={"DIAGRAM_PROFILES": d}, home=d)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn("warning", res.stderr.lower())
                self.assertIn("catppuccin", res.stderr)
                _, _, drawing = split_file(out.read_text(encoding="utf-8"))
                self.assertEqual(drawing["appState"]["viewBackgroundColor"],
                                 catppuccin["background"])


class RenderRefuseTest(unittest.TestCase):
    """A foreign or tampered drawing is refused before anything is rendered."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.md = self.tmp / "flow.excalidraw.md"
        self.png = self.tmp / "flow.png"
        res = run(["build", str(FIXTURES / "flow.json"), str(self.md)], home=self.tmp)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.text = self.md.read_text(encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def render(self, rsvg=None, png=None):
        env = {"DIAGRAM_RSVG": rsvg or shutil.which("true") or "/bin/true"}
        return run(["render", str(self.md), str(png or self.png)], env_extra=env,
                   home=self.tmp)

    def refused(self, needle, **kw):
        res = self.render(**kw)
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("refused", res.stderr.lower())
        self.assertIn(needle, res.stderr)
        self.assertNotIn("Traceback", res.stderr)

    def tamper(self, old, new):
        self.assertIn(old, self.text)
        self.md.write_text(self.text.replace(old, new, 1), encoding="utf-8")

    def test_foreign_file(self):
        self.md.write_text("# Just a note\n\nNo drawing here.\n", encoding="utf-8")
        self.refused("Drawing")

    def test_drawing_that_is_not_json(self):
        self.tamper('"type": "excalidraw"', '"type": excalidraw')
        self.refused("drawing")

    def test_stroke_color_cannot_inject_markup(self):
        self.tamper('"strokeColor": "#1e66f5"',
                    '"strokeColor": "#1e66f5\\"/><script>alert(1)</script><x a=\\""')
        self.refused("strokeColor")

    def test_fill_color_cannot_inject_markup(self):
        self.tamper('"backgroundColor": "transparent"',
                    '"backgroundColor": "red\\" onload=\\"x"')
        self.refused("backgroundColor")

    def test_background_cannot_inject_markup(self):
        self.tamper('"viewBackgroundColor": "#eff1f5"',
                    '"viewBackgroundColor": "#fff\\"/><image href=\\"x\\"/><rect fill=\\"#fff"')
        self.refused("viewBackgroundColor")

    def test_position_must_be_a_number(self):
        self.tamper('"x": ', '"x": "0\\"/><script/>", "_old_x": ')
        self.refused("x")

    def test_missing_png_folder(self):
        self.refused("nowhere", png=self.tmp / "nowhere" / "o.png")

    def test_failed_rsvg_has_its_own_exit_code(self):
        res = self.render(rsvg=shutil.which("false") or "/bin/false")
        self.assertEqual(res.returncode, 4, res.stderr)
        self.assertIn("rsvg-convert failed", res.stderr)

    def test_renderer_that_does_not_exist_is_missing(self):
        res = self.render(rsvg=str(self.tmp / "no-such-rsvg"))
        self.assertEqual(res.returncode, 3, res.stderr)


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
