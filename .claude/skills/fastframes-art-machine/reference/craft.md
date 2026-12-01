# What has been measured to work

These come from about 280 test films on one Mac. Each rule says what was seen. They are findings about one
model, not laws: break one on purpose when the piece needs it, and look at the frames.

## The aim

- Non-realistic, synesthetic films. The interest comes from **repeating shapes and patterns** that the model
  dresses as something: discs become umbrellas, skirts, lily pads, lanterns, drumheads.
- The human paints the pattern and the sequence; the model chooses how to fill it. A film where the two visibly
  pull against each other is the goal. A mask that shows through as a drawing is a failure.
- A piece should build: more bodies, faster hits and more disorder towards its peak, then a clear ending.
- A sequence must read as a pattern, not as randomness. A piece in several parts needs one element that connects them.

## The mask

| Rule | What was measured |
|---|---|
| Write with masses, not lines or bands | Discs and held shapes: agreement 0.5 to 0.8. Travelling rings 0.17 to 0.31, wipes 0.17. |
| Masses of 0.3 heights or more | Agreement 0.57 at size 0.3, 0.39 at 0.2, 0.26 at 0.14 |
| Up to about 8 bodies at once | More are drawn as a texture or an even scatter, not as separate things |
| On fast hits, switch or step a held shape | A held switch is followed down to 0.3 s. A swell (`pulse`) every 0.6 s never leaves the picture; every 1.2 s it reads. |
| Keep the action in the middle of the frame | A disc moved to the far left or right is ignored at the edges |
| Round things in a ring are the strongest ground | The best films are rings and crowds of discs |
| One shape per subject | A shape is read when the subject can take it (a star became a flower, five lobes a hand). Otherwise only its mass is read. |
| Give an accent colour real area | A third colour lands only where the mask gives it a body of its own |
| Colour in the mask is followed | Pink on green, orange on green and similar pairs landed where the mask put them |
| A fresh filling keeps the rhythm | The same mask and music with new words gives a different film with the same timing |

The film answers each mask picture within one or two frames (0.06 to 0.12 s). The limit is the four pictures a
second, not the model.

## The words

The model was trained on long, ordered descriptions (about 85 words). It has no negative prompt, so never write
"no X": name what is there. Write each section's `moment` in this order:

1. **Time and place**: "A city square at night in the rain, seen from directly above."
2. **Subject, with count, size, colour and where it is**: "One person stands alone in the centre of the frame
   under a round umbrella of crimson red, a perfect glossy disc on wet black paving stones."
3. **What happens**: "First, … Then, …". This gives change inside the section.
4. **Camera**: "The camera looks straight down, perfectly still." Camera words are followed.
5. **Surroundings**: "Dark wet stone fills the rest of the frame."
6. **Look, last**: "Soft streetlight on wet black stone, long reflections, gentle film grain, dreamlike."

Rules for the words:

- **Say what the mask draws.** The count, the size ("large"), the colour words and the place in the words must
  match the mask's bodies. Put each subject on a body the mask draws.
- **One clear subject per section**, on a mask body of its own. A second animal or person named at the frame's
  edge or in a busy section is usually dropped.
- **People appear when each has a mask body of their own**, and when a visible human element is described
  (arms, a face, a red cap). Otherwise they read as abstract discs.
- **Name the ground as dark** ("black water", "wet black stone") so the scene keeps the mask's contrast.
- **Leave the subject open and the model picks glossy objects on a dark table.** It follows the pattern but adds
  no story. Give it a subject.
- Keep the scene and camera sentences the same across sections so the film is one place; change the subject and
  the action.

## The first section

The opening is the weak point: its subject is the one most often missing or replaced by a later section's.

- Give the first section `born` (2 to 3 s). The film then opens on a dark scene and the first subject arrives
  with its mask.
- Make the first subject one large, simple thing in the middle.
- Do not name a later section's subject early, even as background.

## Music

- Tempo 120, 80 or 60, so every beat is shown the same way.
- Leave `lead` at 0.0625.
- The orchestra kit with the calm arrangement in `composition.md` is the tested default. Muffled, sparse
  percussion was heard as orchestral; busy percussion was heard as pop.
- An agent cannot hear the track. Ask the user to listen to `films/NAME_mask.mp4` before a render when the music matters.

## When a film goes wrong

| What the frames show | What to change |
|---|---|
| A section ignores the mask (agreement near 0.2) | Larger and fewer bodies; hold shapes instead of swelling them; move them towards the centre |
| The right pattern, the wrong subject | The words: name the subject first, with its count and colour; remove other nouns |
| The opening subject is missing | `born` on the first section; one large body; simpler words |
| A later subject arrives early | It is named too early, or the words blend for too long: lower the `blend` of the section before it |
| An even carpet of small things | Too many or too small bodies, or the words describe a field |
| Colour drifts | Use the theme's colour words in the text; give the colour a mask body |
| Good pattern but dull | Try `--seed 1`, 2, 3: each is another take with the same timing |
