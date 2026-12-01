# The composition file

`workspace/compositions/NAME.json`. One object. You may write the **short form** shown here; `uv run art-machine
check NAME` rewrites it in the full form the page uses and reports anything wrong. The tables of gestures,
shapes, instruments and themes are in `artmachine/tables.json`.

## Time

- The model draws 4 pictures a second. One mask picture is made for each.
- A bar is `steps` sixteenth notes (16 is 4/4). A sixteenth lasts `15 / bpm` seconds.
- **Pick a tempo where a beat is a whole number of quarter-seconds: 120 (a beat is 2 pictures), 80 (3), 60 (4).**
  At other tempos beats fall between pictures and show unevenly.
- A section lasts `bars` bars. At 80 bpm a 4/4 bar is 3 s; at 120 it is 2 s.
- The film is the sections end to end, plus `tail` seconds in which the mask fades to dark.

## Top level

| Key | Meaning | Default |
|---|---|---|
| `name` | The file's name: lower-case letters, digits, `_` | required |
| `title`, `about`, `pattern` | For people: a title, one line on the idea, one line on the mask pattern | |
| `bpm` | Tempo | required |
| `steps` | Sixteenths in a bar: 16 is 4/4, 12 is 3/4, 20 is 5/4, 14 is 7/8 | 16 |
| `key` | MIDI note of pitch 0 for the bass; the lead sounds two octaves above | 33 (A) |
| `kit` | `orchestra`, `synth` or `cyber` | orchestra |
| `arrangement` | Orchestra kit only: an instrument for each voice (table below) | the kit's own |
| `levels` | Loudness per voice, 0 to 1: `kick`, `snare`, `hat`, `bass`, `lead`, `fx`, `bed`, `duck`, `master` | |
| `theme` | A named palette: sets every section's `ground`, three colours and colour words unless the section gives its own | none |
| `soft` | Blur of the mask in pixels. Soft edges read as forms, hard edges as drawings | 14 |
| `blend` | Seconds over which the mask's colours cross from one section to the next | 1.0 |
| `tail` | Seconds after the music, fading to dark | 3 |
| `lead` | Seconds the sound is set later than the mask, so a hit lands on the frame where its picture first shows | 0.0625 |
| `opening` | Words for the dark scene before the first mask appears (used when the first section has `born`) | a plain darkness text |
| `bed` | A file in `workspace/tracks/` to play under the piece | none |
| `worlds` | Settings shared by sections: `[{name, text, action}]`. `{colours}` in a text is replaced by the section's colour words | one empty world, `scene` |
| `sections` | The piece, in order | required |

## A section

```json
{
 "name": "Ring of five",
 "bars": 3,
 "patternBars": 1,
 "moment": "A still pond at night, seen from directly above. Five round paper lanterns …",
 "patterns": {
  "kick":  "x.......x.......",
  "snare": "....o.......o...",
  "bass":  [[0, 0, 4], [8, 5, 4]],
  "lead":  [[0, 7, 16]]
 },
 "mask": {
  "kick": {"type": "masses", "count": 5, "spread": 0.62, "size": 0.3, "step": 0.5}
 }
}
```

| Key | Meaning |
|---|---|
| `name` | Unique in the piece. Measurements are kept by it. |
| `bars` | How long the section lasts |
| `patternBars` | How many bars the patterns are written for; they repeat to fill the section. Default 1. |
| `patterns` | What each voice plays (below). A voice left out is silent. |
| `mask` | What each voice draws (below). A voice left out draws nothing. |
| `moment` | The words the model reads in this section. See `craft.md` for their shape. |
| `world` | Which world's `text` comes before `moment`. With the default empty world, `moment` is the whole prompt. |
| `ground` | The mask's background colour, `[r, g, b]`. Keep it near black. |
| `band`, `tones` | Colour 1, and up to two more colours: `"tones": [[r,g,b],[r,g,b]]`. A gesture picks one with `tone`. |
| `colours` | The colour words for `{colours}` in a world's text |
| `blend` | Seconds over which the words blend into the next section's words. Default 2. |
| `born` | Seconds of empty ground before this section's mask appears. On the first section it also opens the film on a dark scene. |
| `life` | `[from, to]`: the whole section's mask is scaled about the centre, from one size to the other. `[0.4, 1]` grows; `[1, 0.35]` shrinks away. |
| `invert` | `true` swaps shape and ground in this section |
| `level` | Loudness of the section, 0 to 1 |
| `riser`, `impact` | `true` adds a rising sweep through the section, or a hit at its start |

### Patterns

- **Drums** (`kick`, `snare`, `hat`): text, one character per sixteenth. `x` is a full hit, `o` a soft one (0.55),
  anything else a rest. Spaces and `|` are ignored, so `"x... .... x... ...."` is fine. The length must be
  `patternBars × steps`.
- **Notes** (`bass`, `lead`): a list of `[step, pitch, length]`. `step` is the sixteenth it starts on, `pitch` is
  semitones above `key` (0 to 12 shows in the page), `length` is in sixteenths.
- A voice can be made `silent` in the `arrangement` and still drive the mask. That is how you draw something on
  a rhythm nobody hears.

### Orchestra arrangement

| Voice | Choices |
|---|---|
| `kick` | `timpani` low drum and bass drum, `deep` bass drum alone, `tom` low drum alone, `silent` |
| `snare` | `snare`, `tambourine`, `rim` low wood knock, `shaker`, `silent` |
| `hat` | `sticks`, `shaker`, `tambourine`, `glock` one glockenspiel note, `pluck` one plucked note, `silent` |
| `bass` | `section` low strings with brass, `bowed` cellos, `pizz` plucked double bass, `tremolo`, `spiccato` short bowed, `drone` a held fifth |
| `lead` | `horns` with violins above, `violins`, `octaves`, `pizz`, `spiccato`, `glock`, `tremolo`, `harmonics` very high soft strings |

A calm arrangement that a machine listener heard as orchestral: `kick: deep`, `snare: rim`, `hat: glock` or
`pluck`, `bass: pizz` or `bowed`, `lead: violins`, with `levels` of kick 0.5, snare 0.3, hat 0.4, bass 0.8, lead 0.7.

## The mask: gestures

Each voice can draw one gesture per section, driven by that voice's hits **in that section**. Sizes and distances
are in **heights**: 1 is half the frame's height, so a disc of `size` 1 touches the top and bottom. The frame is
about 3.5 wide by 2 tall in these units. `"tone": 0, 1 or 2` picks the colour.

Shapes for the gestures that take one: `circle`, `triangle`, `diamond`, `square`, `pentagon`, `hexagon`, `flower`, `star`.

| `type` | What it draws | Settings |
|---|---|---|
| `masses` | `count` discs on a ring of radius `spread`, all present. Every hit moves them `step` of a place round. `spread: 0, count: 1` is one disc in the centre. With `hold` they show only for that long after a hit. | `count`, `spread`, `size`, `step`, `turn`, `hold` |
| `chase` | `count` places on a ring; `start` of them are lit, evenly spaced. Every hit moves the lights one place round. | `count`, `start`, `spread`, `size`, `turn`, `hold` |
| `gate` | A centre shape that is on for `hold` seconds after each hit, then off. Reads on fast hits. | `shape`, `size`, `hold` |
| `flip` | A centre shape that switches on with one hit and off with the next | `shape`, `size` |
| `pulse` | A centre shape that jumps to `size` on a hit and shrinks to nothing over `decay` seconds. Only reads when hits are 1.2 s or more apart. | `shape`, `size`, `decay` |
| `flock` | `count` bodies trailing a point that moves to a new place on every hit; they burst apart on the hit and close up. | `count`, `size`, `spread`, `decay` |
| `cells` | One cell; on every hit each cell splits in two, up to `count` cells | `count`, `size`, `spread`, `decay`, `turn`, `start` |
| `branches` | `count` arms from the centre; on every hit each tip forks | `count`, `size`, `spread`, `decay`, `turn`, `start` |
| `spiral` | A seed is born at the centre on every hit and pushes the others out | `count`, `size`, `spread`, `decay`, `turn`, `start` |
| `coil` | One thick spiral arm, a third of a turn longer on every hit, up to `count` turns | `count`, `size`, `spread`, `decay`, `turn`, `start` |
| `growth` | A colony: `count` new bodies settle against the old ones on every hit | `count`, `size`, `decay`, `start` |
| `size` | Notes only: a centre shape sized by pitch, large for low notes | `shape`, `size` |
| `position` | Notes only: a disc placed by pitch, low at the left | `size`, `spread` |
| `rings` | A ring leaves the centre on every hit and grows at `speed`. The model reads these only at the centre. | `shape`, `speed`, `spin` |
| `sweep` | A wipe across the frame on every hit. The model does not follow the moving edge. | `decay` |

`start` (for `cells`, `branches`, `spiral`, `coil`, `growth`) counts hits as already done when the section begins,
so a section can pick up where the last one stopped. `decay` on these is the seconds a step takes to grow.

Gestures of one colour share one picture: where two of them overlap they cut a hole. The organic ones (`flock` to
`growth`) join instead. Later colours paint over earlier ones.

## Themes

`lotus`, `wildfire`, `meadow`, `monarch`, `forest_floor`, `glacier`, `rain`, `dervish`, `clay`, `moon_jelly`,
`firefly`, `ember`. Each has a near-black ground, three colours and three colour words, listed in
`artmachine/tables.json` under `THEMES`. **Name the same colours in the words that the mask draws in.**

## What is made from it

Section `i` becomes a scene whose text is that section's prompt; neighbouring sections with identical words are
one scene. Mask picture `wNNN` is planted on latent frame `NNN`, at weight 0.8 rising to 1.0 on a kick. The
planting numbers are in `artmachine/plan.py`.
