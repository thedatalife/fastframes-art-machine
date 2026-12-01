# Licences: what is ours, what is not, and what you may do

The FastFrames Art Machine is for making personal art. This repository holds only its own code, its agent skill and a few
example composition files. Everything else a film needs belongs to other people and is fetched or read by you,
on your own Mac, under their terms. Nothing of theirs is redistributed here.

This page is a plain summary, not legal advice. Where it and a licence disagree, the licence is right. Read the
linked terms before you download anything, and before you share a film anywhere.

## What is in this repository

| Part | Owner | Terms |
|---|---|---|
| The code in `artmachine/`, the skill in `.claude/skills/`, the examples in `examples/` | The FastFrames Art Machine author | [LICENSE](LICENSE): personal, non-commercial use |
| `patches/ml-fastframes-mps.patch` | A modification of Apple's FastFrames code | Apple Sample Code License (below). The patch contains lines of Apple's code as context; Apple's licence permits redistribution with modifications. |

## What you bring yourself

`uv run art-machine doctor` lists each of these and the command that fetches it. Running that command is your
agreement to the owner's terms, so an agent must ask you before it runs one.

| Part | Where it comes from | Terms, as stated by the owner | Size |
|---|---|---|---|
| FastFrames code | `github.com/apple-aiml-research/ml-fastframes` | Apple Sample Code License (`LICENSE` in that repository). It grants a personal licence to use, modify and redistribute the code, and does not allow Apple's name to endorse derived work. | about 120 MB |
| FastFrames-S refiner and pixel decoder | `huggingface.co/apple/FastFrames-S` | The terms on that model card. **Read them there; they are not restated here.** | about 1 GB |
| Causal Forcing++ generator | `huggingface.co/zhuhz22/Causal-Forcing` | Apache-2.0, according to Apple's installation guide | about 5 GB |
| Wan 2.1 text encoder (umT5-XXL) and VAE | `huggingface.co/Wan-AI/Wan2.1-T2V-1.3B` | Apache-2.0. The model card adds that you are accountable for what you make and must not share content that breaks the law or harms people. | about 11 GB |
| Instrument recordings | Your own installed copy of GarageBand's sound library | Apple's software licence for GarageBand. See the next section. | 6 MB after collection |
| ffmpeg | Homebrew or ffmpeg.org | LGPL or GPL, depending on the build | |
| A Chromium-family browser | Google, Microsoft, Brave or the Chromium project | Each vendor's terms | |
| Python packages (PyTorch and others) | PyPI, installed by `uv sync` | Each package's own licence | |

## The GarageBand recordings

The orchestra kit can play real recorded notes and drum hits. `uv run art-machine samples` reads them from the
sound library that GarageBand installed on your Mac, cuts single notes and hits, and saves them in your
workspace. Git ignores the workspace.

- The recordings are Apple's. Apple licenses them to you for use in your own music.
- They are **not** licensed for passing on as sample files. Do not commit, upload or share the `samples` folder,
  and do not package it with anything.
- The music in a film you make is your own composition that uses those sounds. Read the GarageBand software
  licence agreement that came with your copy (also at `apple.com/legal/sla`) for what you may do with it.
- If GarageBand's library is not installed, nothing is downloaded. The kit plays synthesized stand-ins.

## The films you make

- This project is built and shared for personal art. Its own licence does not permit commercial use of the code.
- A film is made by Apple's research model, a Wan 2.1 text encoder and a Causal Forcing++ generator together.
  Whether you may publish or sell a film depends on **all** of their terms, above all the FastFrames-S model
  card. Check them yourself before you do either. Nothing here grants that right.
- You are responsible for what you make and share.
- Do not present a film as Apple's work or as endorsed by Apple, and do not use Apple's name or marks to promote it.

## What is not yet verified

- The exact terms on the FastFrames-S model card were not read when this page was written.
- Apple's licence for the GarageBand sound content was summarised from general knowledge of its terms, not from
  the current text.

Read both before you rely on this page.
