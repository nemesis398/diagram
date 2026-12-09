# Changelog

## 0.1.0

- The `diagram` skill: one idea per diagram in six kinds (flow, stack, hub,
  timeline, compare, before and after), written as an `.excalidraw.md` file
  that the Obsidian Excalidraw plugin opens.
- `scripts/diagram.py render` draws the file to PNG through librsvg and
  reports overflowing labels and overlaps; the skill looks at every render
  before it reports a diagram done.
- Palette profiles: `catppuccin` ships with the skill, and an installed
  plugin can add its own under `diagram-profiles/`; a missing profile falls
  back to `catppuccin` with a warning.
