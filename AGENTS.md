# For agents

FastFrames Art Machine: an agentic framework for creating local generative art. It makes short films with Apple's FastFrames-S on a Mac from one composition file.

Read `.claude/skills/fastframes-art-machine/SKILL.md` first, then the two files in `.claude/skills/fastframes-art-machine/reference/`.
They hold the working loop, every key of the composition file, and the measured rules for masks and words.

- Run `uv run art-machine doctor --json` before anything else. Report what is missing; ask before any download.
- Edit only `workspace/compositions/NAME.json`. Everything else is made from it.
- Never work around the memory guard. Render one film at a time.
- You cannot hear the music or watch motion. Judge from the frame sheet and the measurements, and say so.
- Do not commit or share `workspace/` or `vendor/`. See `LICENSES.md`.
