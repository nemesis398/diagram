---
name: diagram
description: >-
  Draw one idea as an Excalidraw diagram that opens in Obsidian, in one of six
  kinds (flow, stack, hub, timeline, compare, before and after), in a named
  palette, and render and look at it before calling it done. Use this when the
  user wants something drawn, diagrammed, sketched or visualized, asks how the
  parts of something connect, wants a figure for a note or a slide, or wants an
  existing drawing from this skill redone. Prefer this over ASCII art or a
  Mermaid block when the result belongs in an Obsidian vault.
---

# diagram

You turn one idea into one small diagram. You write a model in JSON, a script
lays it out and writes an `.excalidraw.md` file that the Obsidian Excalidraw
plugin opens, and you render that file to PNG and look at it before you say
the diagram is done.

The scripts are in `scripts/` next to this file (`${CLAUDE_SKILL_DIR}` in
Claude Code). They need Python 3.10 or later and nothing else; the render
step also needs `rsvg-convert` from librsvg.

## Step 1: know the idea before you draw it

Read the thing you are drawing in this turn: the note, the code, the config,
the page. Never draw from memory a plausible picture of something you did not
read. When you cannot read it, say so and ask.

## Step 2: one idea, one kind

One diagram carries one idea. If a reader needs a paragraph to read it, it is
two diagrams. Write the idea down as a single sentence first; that sentence
becomes the caption.

Pick the kind by how the parts relate, not by how much each part says:

| Kind | The idea's shape | Fields |
| --- | --- | --- |
| `flow` | ordered steps, each leading to the next | `steps`, 2 to 7 |
| `stack` | layers, top layer first | `steps`, 2 to 6 |
| `hub` | parts that all hang off one center | `center`, `branches` 2 to 8 |
| `timeline` | dated events | `points`: `[{"when": "", "label": ""}]`, 2 to 8 |
| `compare` | options weighed on the same points | `columns`: `[{"heading": "", "items": [""]}]`, 2 to 4 columns, 1 to 6 items |
| `before-after` | a change | `before`, `after` (text or 1 to 6 lines), optional `labels`, two headings |

Only a `flow` has arrows between parts, because an arrow claims that one step
leads to the next. Parts that do not lead to each other are a `hub` or a
`stack`, even if you are tempted to connect them.

## Step 3: write the model

Write the model to a file in a scratch folder, never into the vault:

```json
{"kind": "flow", "title": "How a change reaches production",
 "caption": "Every change passes review before anything is deployed.",
 "steps": ["Branch from main", "Open a pull request", "Merge", "Deploy"]}
```

- `title` names the topic (up to 60 characters), `caption` states the one
  thing the reader should conclude (up to 120).
- A label holds up to 40 characters, a `when` up to 20, a heading up to 30.
  The script refuses a longer label rather than shrink the type; shorten the
  text or split the diagram.
- Write the labels in the language of the note the diagram belongs to.

## Step 4: build

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/diagram.py" build model.json "Name.excalidraw.md" --profile catppuccin
```

Exit 2 means the model was refused; the message names each field. A text with
a line break, a control character or a `^` after a space is refused as well,
because it could forge a line of the file. Fix the model and build again.

`--profile` picks the palette. `catppuccin` ships with this skill. Any other
name is looked up as `<name>.json` in the folders listed in
`DIAGRAM_PROFILES`, then as `diagram-profiles/<name>.json` in the installed
Claude Code plugins, so a private plugin can add its own palette. When the profile is missing or broken, the
build prints a warning and uses `catppuccin`; tell the user about that warning
instead of passing the diagram off as done in their palette.

## Step 5: render and look, every time

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/diagram.py" render "Name.excalidraw.md" scratch/name.png
```

The PNG goes to the scratch folder. The command also prints a line for every
label that overflows its shape and for every pair of shapes or texts that
overlap. Then open the PNG with your image reading tool and look at it. A
diagram is done only when all of these hold:

- the render printed no `overflow`, `overlap` or `broken` line;
- every label reads in full and sits inside its shape;
- the reading direction is obvious: top to bottom or left to right;
- the caption says the idea in one sentence, and the figure shows it;
- nothing in the figure needs the surrounding text to make sense.

When one fails, change the model (shorter labels, fewer parts, another kind,
or two diagrams) and build and render again. After three rounds, stop and
tell the user what still looks wrong. Never report a diagram as done without
having looked at its render in this session.

Exit 3 means `rsvg-convert` is missing. Install librsvg (NixOS:
`nix shell nixpkgs#librsvg`; Debian or Ubuntu: `apt install librsvg2-bin`;
macOS: `brew install librsvg`) or set `DIAGRAM_RSVG` to the binary. Without
a render the diagram is not done; say so.

Exit 4 means `rsvg-convert` is there but failed on this drawing. Installing
librsvg does not help: read the message it printed, and tell the user the
diagram was not looked at. Exit 2 from `render` means the file is not a
drawing the renderer can draw, such as a compressed drawing or one with a
color or a number it does not accept.

In a chat, without a disk or without `rsvg-convert` on the machine, build and
render in the code-execution sandbox when it has `rsvg-convert` or can
install librsvg there. Otherwise, hand over the file and say that the diagram
was not looked at.

The render draws clean strokes instead of Excalidraw's hand-drawn ones, and
its font metrics are close to Obsidian's but not identical. Positions, sizes,
colors and words are the same as in Obsidian.

## Step 6: place it

Save the `.excalidraw.md` where the user keeps drawings, and ask once when
you do not know. Embed it in its note with `![[Name.excalidraw]]` before the
text that explains it: the figure comes first, the prose follows. Delete the
model and the PNG from the scratch folder when you are done.

To change a diagram this skill made, edit its model and build again. Do not
hand-edit the JSON in the file: the text section and the drawing must agree,
and the script keeps them in step.
