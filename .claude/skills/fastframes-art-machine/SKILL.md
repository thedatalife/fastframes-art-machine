---
name: fastframes-art-machine
description: Make a short film with Apple's FastFrames-S on a Mac by writing one composition file (music, mask animation and words) and rendering it. Use when the user asks to make, change, re-render or review an Art Machine film or composition, to set up or check this project on their Mac, or mentions the art machine, art-machine, a composition file, the mask, or the false-memory method.
---

# FastFrames Art Machine

The Art Machine makes films with a text-to-video model (Apple's FastFrames-S) by giving it a false memory. You write
one JSON file, a **composition**. From that one file the tools make the music, a mask animation drawn from the
same notes, and the words the model reads. Each quarter-second, the mask picture is planted in the model's memory
of its last frame, so the model redraws it as the subject you named.

**The mask decides how much, where and when. The words decide what. The model decides how to fill the space.**
The art is the pull between the pattern you impose and what the model wants to draw. Do not aim for realism or
for a film that copies its mask exactly.

All commands run from the repository root with `uv run art-machine …`.

## Before anything else: check the Mac

```bash
uv run art-machine doctor --json
```

- If `ready` is true, go on.
- If something is `missing`, **tell the user what is missing and show the `fix` command. Do not run a fix that
  downloads or installs anything until the user says yes.** Each download is someone else's work under its own
  licence (`LICENSES.md`); running the command is the user's agreement to it. The three weight downloads are
  about 17 GB together.
- Items marked `optional` do not block a film. Without the instrument recordings the orchestra kit plays
  synthesized stand-ins; say so, and offer `uv run art-machine samples` (it only reads the user's own GarageBand
  library).
- First-time order: `uv sync`, `doctor`, `setup-model`, the three `hf download` commands doctor prints, `samples`.

## The loop

1. **Write** `workspace/compositions/NAME.json`. Start from an example: `uv run art-machine new NAME --like umbrellas`
   (`uv run art-machine list` shows the examples), or write the short form yourself.
   Read [reference/composition.md](reference/composition.md) for every key, and
   [reference/craft.md](reference/craft.md) for what has been measured to work, before you write a first piece.
2. **Check**: `uv run art-machine check NAME`. It fills in defaults, rewrites the short form in full, names every
   error, and prints the timeline. Fix every `error`. Read every `note`: each one is a measured reason the film
   may not read well. Keep a note's warning only on purpose.
3. **Export** (optional on its own; `render` does it when needed): `uv run art-machine export NAME`. About five
   seconds, no model. It writes the track, one mask picture per quarter-second, and `films/NAME_mask.mp4`.
   Look at mask pictures (`workspace/masks/NAME/wNNN.png`) to confirm the mask is what you meant before you spend
   a render on it.
4. **Render**: `uv run art-machine render NAME`. About four to six minutes for 30 seconds of film on the Mac this
   was built on. Run it in the background. It ends by measuring the film.
5. **Look**: open `workspace/films/NAME_sheet.jpg` (one frame every two seconds) and read the agreement numbers.
   Then decide what to change: the mask, the words, or the seed (`--seed 1` is another take of the same film).
6. **Hand over for fine tuning**: `uv run art-machine ui` serves the page at http://127.0.0.1:8010. The user edits
   the same file there by ear and eye. After they change it, run `check` and `render` again; the export is redone
   only when the file's content changed.

## Rules that are not negotiable

- **Never work around the memory guard.** If a render stops with a memory message, report what it said and what
  is using memory. Do not close the user's apps, lower the reserve, or retry in a loop. One render at a time.
- **You cannot hear the music or watch motion.** Judge a film from its frame sheet, its mask pictures and the
  measurements, and say so. Ask the user to listen and watch for what you cannot check.
- **Do not put the workspace in git or share it.** It holds the user's films, the model's weights are elsewhere,
  and `workspace/samples` holds Apple's recordings, which may not be passed on.
- **This project is for personal art.** If the user wants to publish or sell a film, point them to `LICENSES.md`;
  do not tell them it is allowed.
- Edit the composition file, not the files made from it (`*.export.json`, `scores/`, `films/*.plan.json`). They
  are rewritten on every export and render.

## What the numbers mean

`agreement` is the correlation between mask and film as coarse maps of brightness, per section: 1 is identical,
about 0.2 is chance. Middle sections of films that worked sit between 0.5 and 0.8. A closing section that fades
to dark scores near zero and that is fine. High agreement is not the goal: a film can follow its mask exactly and
add nothing. Use the number to find a section the model ignored, then look at the frames to see why.

## Files

| Path (under `workspace/`) | What it is |
|---|---|
| `compositions/NAME.json` | The composition. The only file you edit. |
| `compositions/NAME.export.json` | Where the export put things, section times, and the scenes with their words |
| `masks/NAME/wNNN.png` | Mask picture for latent frame NNN (one per quarter-second, 832 x 480) |
| `tracks/NAME.mp3` | The music |
| `films/NAME_mask.mp4` | The mask with the music: what the user previews |
| `films/NAME.mp4`, `NAME_sheet.jpg` | The film, and its frame sheet |
| `measures/NAME.json` | Agreement and colour placement per section |
