# FastFrames Art Machine

**[See the films and how it works: thedatalife.github.io/fastframes-art-machine](https://thedatalife.github.io/fastframes-art-machine/)**

An agentic framework for creating local generative art with Apple's FastFrames text-to-video model. It makes
films by giving the model a false memory. For Macs with Apple silicon only.

You write one file, a **composition**: a short piece of music, a mask animation drawn from the same notes, and a
few sentences per section. The Art Machine plays the music, draws the mask, and plants one mask picture in the
model's memory every quarter-second. The model (Apple's FastFrames-S) redraws each picture as the subject your
words name. The mask decides how much, where and when; the words decide what; the model fills the space.

It is built for an AI agent to write the composition and run the tools, and for a person to fine-tune the same
file by ear and eye in a browser page.

**This is for personal art.** The repository holds only this project's code and agent skill. The model, its
weights and the instrument recordings belong to others and are brought in by you under their terms. Read
[LICENSES.md](LICENSES.md) before you download anything or share a film.

## What you need

| | |
|---|---|
| A Mac with Apple silicon | Built and tested on one machine: an M5 Max with 36 GB. 16 GB is the least the memory check accepts; nothing below 36 GB has been tried. |
| About 20 GB of disk | For the weights |
| [uv](https://docs.astral.sh/uv/), git, ffmpeg | `brew install uv ffmpeg` |
| Chrome, Chromium, Edge or Brave | Renders the music and mask without opening a window |
| GarageBand with its sound library (optional) | Real recorded instruments for the orchestra kit. Without it, synthesized stand-ins play. |

## Set up

With an agent (Claude Code or another that can run commands): open this folder and say *"set up the Art Machine"*.
The skill in `.claude/skills/fastframes-art-machine/` tells it to check the Mac, report what is missing and ask before each
download.

By hand:

```bash
uv sync
```

```bash
uv run art-machine doctor
```

`doctor` lists what is missing with the command that fixes each item. On a new Mac that is, in order:

```bash
uv run art-machine setup-model
```

then the three `uv run hf download …` commands that `doctor` prints (about 17 GB), then, if you have GarageBand:

```bash
uv run art-machine samples
```

Run `doctor` again until it says **Ready to make films**.

## Make a film

```bash
uv run art-machine new lanterns
```

```bash
uv run art-machine render lanterns
```

The first command copies the starter example to `workspace/compositions/lanterns.json`. The second checks it,
makes the music and the mask, renders the film and measures it: about four to six minutes for 30 seconds of film.
The result is `workspace/films/lanterns.mp4`, with a frame sheet beside it.

To change the piece, edit the JSON (or ask your agent to), or open the page:

```bash
uv run art-machine ui
```

Then render again. Other examples: `uv run art-machine list`, then `uv run art-machine new NAME --like umbrellas`.

| Command | What it does |
|---|---|
| `doctor [--json]` | What this Mac still needs |
| `setup-model` | Clone Apple's FastFrames code and apply the Mac patch. No weights. |
| `samples` | Collect instrument recordings from your own GarageBand library |
| `list` | Your compositions, and the examples |
| `new NAME [--like EXAMPLE]` | Start a composition from an example |
| `check NAME` | Fill in defaults, name every problem, print the timeline |
| `export NAME` | Make the track, the mask pictures and the mask video. Five seconds, no model. |
| `render NAME [--seed N]` | Check, export if needed, render, measure |
| `measure NAME` | How closely the film followed its mask, per section |
| `ui [--port N]` | Serve the page for fine tuning |

## How it is laid out

```
artmachine/            the code
  cli.py               the commands above
  composition.py       the composition file: short form, checks, timeline
  web/                 the page; engine.js makes the sound and draws the mask, for the page and for exports alike
  export.py            runs that same engine in a headless browser
  plan.py              composition -> score: which mask picture is planted when, and how hard
  score.py             score -> plan -> film
  engine.py            the model on Metal, with the memory guard
  measure.py           agreement between film and mask
  doctor.py            prerequisites
  samples.py           instrument recordings from GarageBand's library
.claude/skills/fastframes-art-machine/   the agent skill: the loop, every key of the file, and what has been measured to work
examples/              ten compositions that worked, and a starter in the short form
patches/               the changes Apple's code needs to run on a Mac
workspace/             everything you make (ignored by git)
vendor/ml-fastframes/  Apple's code and the weights (ignored by git)
```

`ART_MACHINE_HOME` moves the workspace. `FASTFRAMES_DIR` points at a clone of ml-fastframes you already have.

## Memory

The text encoder needs about 12.4 GB free and a render about 11 GB. Before loading, the memory guard compares
that with what is free and refuses to start if it does not fit; during a render it stops before the Mac swaps.
If it refuses, close other apps and run the command again. Render one film at a time.

## What the patch changes

Apple's code targets Linux with an NVIDIA GPU. `patches/ml-fastframes-mps.patch` (75 added lines in 7 files, against
commit `a655ef0`) does two things. It makes the code run on Metal: device selection, number types Metal lacks, and
loading the text encoder without a 22 GB spike. It also adds the hooks the false-memory method uses: a memory
slot that can be written separately from the frame's position, a per-frame callback for the memory guard, and a
second prompt for a region. The weights are not changed.

## Limits

- One machine has run this. A different Mac, macOS, PyTorch or Chrome version may behave differently.
- 832 x 480 at 16 frames a second, FastFrames-S only.
- The agreement number measures placement, not quality.
- An agent cannot hear the music or watch motion. It judges from frames and numbers and should say so.
