# diagram

A skill for Claude Code that draws one idea per diagram as an Excalidraw file
the Obsidian Excalidraw plugin opens, and renders and looks at every diagram
before it reports it done.

## What it does

- Claude writes a small JSON model of one idea: its kind, a title, a caption
  that states the takeaway, and short labels.
- `scripts/diagram.py build` lays the model out and writes an
  `.excalidraw.md` file: frontmatter, a `## Text Elements` section with an
  eight-character anchor per text, and the drawing as plain JSON.
- `scripts/diagram.py render` draws the file as PNG and reports every label
  that overflows its shape and every overlap. Claude looks at the PNG and
  fixes the model until the diagram reads cleanly.

Six kinds cover the shapes an idea usually has: `flow`, `stack`, `hub`,
`timeline`, `compare` and `before-after`. Labels are capped at 40 characters;
a longer label is refused, never shrunk.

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
