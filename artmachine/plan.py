"""Turn an exported composition into a score that feeds its mask pictures to the model's memory.

Picture wNNN is planted on latent frame NNN: every quarter-second the mask picture is mixed into the model's
memory of its newest frame at weight 0.8, rising to 1.0 on a kick and falling back over 0.75 s; the mix is buried
in noise (level 930 of 1000) and redrawn under the section's words, from the same noise each time. So the mask
decides how much, where and when; the words decide what. These numbers are the ones every film in the project
was made with; change them here to experiment.
"""
import json

from . import paths
from .timing import lf

PULSE = dict(every=0.25, hold=1, fold="none", weight=0.8, swell=1.0, fall=0.75, digest=930, steady=7)


def write(name, seed=0):
    """Write ``scores/NAME.json`` from ``compositions/NAME.export.json``. Returns its path."""
    export = json.loads((paths.COMPS / f"{name}.export.json").read_text())
    total = int(export["duration"] * 4)
    names = {f"w{f:03d}": f"{export['masks']}/w{f:03d}.png" for f in range(1, export["frames"] + 1)}
    # a text that starts with "~" is used alone, with no ground words added to it
    scenes = [dict(name=s["name"], at=s["at"], text="~" + s["text"].lstrip("~"), morph=max(0.25, float(s.get("morph", 2))))
              for s in export["scenes"]]
    edges = [lf(s["at"]) if s["at"] else 0 for s in scenes] + [total]
    for scene, begin, end in zip(scenes, edges[:-1], edges[1:]):
        after = 0.25 if begin == 0 else 0.0                       # the first plant of the film lands on frame 2
        moment, deck = begin / 4 + after, []
        while moment < end / 4 - 0.25:
            deck.append(f"w{min(export['frames'], lf(moment)):03d}")
            moment += 0.25
        scene["pulse"] = dict(PULSE, after=after, deck=deck)
    score = dict(title=export.get("title") or name, about="A mask written in the mask studio, fed to the model's memory.",
                 track=export["track"], seed=seed, references=names, hits=dict(low="none", mid="none", high="none"), scenes=scenes)
    paths.SCORES.mkdir(parents=True, exist_ok=True)
    target = paths.SCORES / f"{name}.json"
    target.write_text(json.dumps(score, indent=1))
    return target
