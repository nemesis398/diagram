# diagram

A skill for [Claude Code](https://claude.com/claude-code) that draws one idea as an [Excalidraw](https://excalidraw.com) file for [Obsidian](https://obsidian.md), and looks at the result before it's called done.

![A diagram called "One vault, many readers": a notes vault in the middle, with five readers around it](docs/hub.webp)

## Why

A drawing in a note should stay a drawing that you can move around by hand. A picture from a model can't be edited, and a Mermaid block decides the layout on its own. An Excalidraw file opens in Obsidian like any other drawing.

The second reason is that a model doesn't see what it draws. Labels run out of their boxes and arrows cross the text. So the skill renders every drawing, measures it, and Claude looks at the picture and fixes it first.

## What it does

- Claude writes a small JSON model of one idea: its kind, a title, a caption
  that states the takeaway, and short labels.
- `scripts/diagram.py build` lays the model out and writes an
  `.excalidraw.md` file: frontmatter, a `## Text Elements` section with an
  eight-character anchor per text, and the drawing as plain JSON.
- `scripts/diagram.py render` draws the file as PNG and reports every label
  that overflows its shape and every overlap. Claude looks at the PNG and
  fixes the model until the diagram reads cleanly.

Labels are capped at 40 characters;
a longer label is refused, never shrunk.

## The six kinds

| | |
| --- | --- |
| ![flow: how a change reaches production, in five steps](docs/flow.webp) | ![stack: what a web request passes through, in four layers](docs/stack.webp) |
| `flow`: steps in their order | `stack`: layers on top of each other |
| ![compare: three places to keep a secret, side by side](docs/compare.webp) | ![before-after: a notes vault before and after a cleanup](docs/before-after.webp) |
| `compare`: options side by side | `before-after`: what a change did |
| ![timeline: a release week with four dates](docs/timeline.webp) | ![hub: a notes vault and its five readers](docs/hub.webp) |
| `timeline`: what happens when | `hub`: one thing and what hangs on it |

The skill's own renderer drew all six.

## Install

```text
/plugin marketplace add nemesis398/diagram
/plugin install diagram@diagram
```

The scripts need Python 3.10 or later and nothing else. Rendering needs
`rsvg-convert` from librsvg:

| System | Command |
| --- | --- |
| NixOS | `nix shell nixpkgs#librsvg` |
| Debian or Ubuntu | `apt install librsvg2-bin` |
| macOS | `brew install librsvg` |

`DIAGRAM_RSVG` points the skill at another `rsvg-convert` binary.

## The renderer

The render turns the drawing's elements into SVG and hands it to
`rsvg-convert`. It needs no browser and no network, so it runs headless on a
server and in a cloud sandbox. It draws clean strokes where Excalidraw draws
hand-drawn ones; positions, sizes, colors and words are the ones Obsidian
loads. Font metrics differ a little between the two, so the layout leaves
room around every label.

## Palettes

A palette profile is a JSON file:

```json
{
  "name": "catppuccin",
  "font_family": 2,
  "background": "#eff1f5",
  "text": "#4c4f69",
  "muted": "#6c6f85",
  "line": "#7c7f93",
  "accents": ["#1e66f5", "#8839ef", "#179299", "#fe640b", "#40a02b", "#d20f39"],
  "tint": 0.2,
  "roles": {"primary": 0, "secondary": 1, "before": 5, "after": 4}
}
```

`catppuccin` (Latte) ships with the skill. `--profile <name>` looks for
`<name>.json` in the folders listed in `DIAGRAM_PROFILES`, then in the
`diagram-profiles/` folder of every installed Claude Code plugin. So a
private plugin adds its own palette by shipping
`diagram-profiles/<name>.json` at its root. A missing or broken profile falls
back to `catppuccin` with a warning.

The `catppuccin` palette uses the Latte colors of
[Catppuccin](https://github.com/catppuccin/catppuccin).

## Tests

```bash
python3 -m unittest discover -s tests
```

The render test runs when `rsvg-convert` is on `PATH`, for example inside
`nix shell nixpkgs#librsvg`, and is skipped otherwise.

## License

MIT, see [LICENSE](LICENSE).
