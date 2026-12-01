"""Render a film from a score: one file (JSON or YAML) holding the music, the scenes, the references and the cues.

    uv run python -m artmachine.score scores/NAME.json            # check, plan, render films/NAME.mp4
    uv run python -m artmachine.score scores/NAME.json --check    # check it and print the resolved timeline
    uv run python -m artmachine.score scores/NAME.json --plan     # also write films/NAME.plan.json; render nothing
    uv run python -m artmachine.score films/NAME.plan.json        # render a saved plan exactly as it is

Most films never touch this file directly: ``art-machine render NAME`` writes the score from a composition
(``plan.py``) and calls this. Three stages, each handing the next a file:

* check  - ``config.py`` names every unknown key, wrong value and missing file before anything loads;
* plan   - the score and what was heard in the music become a plan: for every latent frame, what each of
           the model's inputs is given. The plan is plain data and is saved beside the film;
* render - reads only the plan. The score is not consulted again, so the two cannot disagree.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import yaml

from . import config, patterns, paths
from . import track as listen
from .timing import FADE_IN, FADE_OUT, FPS, LATENT, SR, effects, lf, mux, timeline, vf

OUT = paths.FILMS
POST = {  # frame effects: the shape of one hit, scaled by its strength and the action's amount
    "zoom": 0.045 * np.array([1, 0.55, 0.25, 0.08]),
    "flash": 0.26 * np.array([1, 0.4, 0.12]),
    "split": 7 * np.array([1, 0.5, 0.2]),
    "shimmer": 3 * np.array([1, 0.4]),
}
HITS = dict(low=[], mid=[], high=[])   # no frame effects by default: only what a score asks for
BANDS = dict(low="kick", mid="snare", high="hat")


# ----------------------------------------------------------------------------- shapes, from their descriptions
def window(spec):
    """A travelling ring or band as a ``[60, 104]`` map, from its description in a plan."""
    if spec["shape"] == "ring" and "radius" in spec:
        return patterns.circle(LATENT, spec["radius"], tuple(spec["centre"]), spec["width"],
                               spec.get("sides", 0), spec.get("turn", 0.0), spec.get("star", 0.0))
    if spec["shape"] == "ring":
        return patterns.ring(LATENT, spec["progress"], tuple(spec["centre"]), spec["width"])
    return patterns.band(LATENT, spec["progress"], spec["angle"], spec["width"])


def bend(specs):
    """The displacement field ``[60, 104, 2]`` of the ripples and waves on one frame."""
    total = 0
    for spec in specs:
        if spec["shape"] == "ripple":
            field = patterns.ring_bend(LATENT, spec["progress"], tuple(spec["centre"]), spec["width"], spec["amount"])
        else:
            field = patterns.wave_bend(LATENT, spec["phase"], spec["angle"], spec["wavelength"], spec["amount"])
        total = total + np.asarray(field, dtype="float32")
    return total


def side(spec):
    """Where the second world is on one frame: a ``[60, 104]`` map, 1 inside it."""
    return patterns.wipe(LATENT, spec["place"], spec["angle"], spec["soft"], spec["wobble"]).astype("float32")


# ----------------------------------------------------------------------------- reading a score
def moment(spec, heard):
    """Seconds for ``12.5``, ``drop``, ``silence``, ``end``, ``section 3``, ``loud 2``, each with ``+1.5`` / ``-2``."""
    if isinstance(spec, (int, float)):
        return float(spec)
    match = re.fullmatch(r"\s*([a-z]+)\s*(\d+)?\s*(?:([+-])\s*([\d.]+))?\s*", str(spec).lower())
    if not match:
        raise SystemExit(f"Cannot read the time '{spec}'.")
    name, count, sign, shift = match.groups()
    parts = heard.get("sections", [])
    if name == "start":
        seconds = 0.0
    elif name == "end":
        seconds = heard["duration"]
    elif name in ("drop", "silence", "beat", "fall") and count is None:
        if heard.get(name) is None:
            raise SystemExit(f"The time '{spec}' needs a track with a {name}; this one has none.")
        seconds = heard[name]
    elif name == "section":
        if int(count or 0) >= len(parts):
            raise SystemExit(f"'{spec}': the track has only {len(parts)} sections.")
        seconds = parts[int(count or 0)]["start"]
    else:
        found = [p for p in parts if p["label"] == name]
        if len(found) < int(count or 1):
            labels = ", ".join(sorted({p["label"] for p in parts})) or "none (no track)"
            raise SystemExit(f"'{spec}': no such section. Labels in this track: {labels}.")
        seconds = found[int(count or 1) - 1]["start"]
    return seconds + (float(shift) if sign == "+" else -float(shift) if sign else 0.0)


def actions(spec):
    """A list of actions from ``zoom``, ``[zoom, {do: stamp, brush: enso}]`` or ``none``."""
    if spec in (None, "none", False):
        return []
    return [dict(do=item) if isinstance(item, str) else dict(item) for item in (spec if isinstance(spec, list) else [spec])]


class Plan:
    """Everything the score does, laid out per latent frame and per video frame."""

    def __init__(self, score, heard, base=None):
        self.score, self.heard = score, heard
        self.refs, _ = config.references(score, base)     # everything the score can paint with, by name
        self.total = int(heard["duration"] * 4)
        self.post = {key: np.zeros(4 * self.total + 32) for key in POST}
        self.clock, self.pins = {}, set()
        self.pulls, self.stains, self.memory, self.seeds, self.words, self.under = {}, {}, {}, {}, {}, {}
        self.bends = {}                              # frame -> the ripples and waves on it
        self.keeps, self.sides = {}, {}              # frame -> snapshot name; frame -> (text, where the second world is)
        self.texts = []                              # extra prompts (words inside a brush, words underneath)
        self.last = {}                               # (action, band) -> last time it fired, for ``gap``
        scenes = sorted(score["scenes"], key=lambda scene: moment(scene.get("at", 0), heard))
        times = [max(0.0, moment(scene.get("at", 0), heard)) for scene in scenes]
        times[0] = 0.0
        edges = [lf(t) if t else 0 for t in times] + [self.total]
        self.scenes = []
        for scene, begin, end in zip(scenes, edges[:-1], edges[1:]):
            if end - begin < 4:
                raise SystemExit(f"Scene '{scene.get('name', '?')}' is shorter than a second.")
            morph = min(int(round(4 * float(scene.get("morph", 4)))), (end - begin) // 2)
            item = dict(scene, frames=end - begin, morph=max(1, morph), begin=begin, end=end)
            if scene.get("cut"):
                item["lean"] = 0.45
            self.scenes.append(item)
        self.weights, self.starts = timeline(self.scenes)
        for scene in self.scenes:
            self.scene(scene)
        for band, key in BANDS.items():
            for seconds, strength in heard.get(key, []):
                scene = self.at(seconds)
                table = {**HITS, **(score.get("hits") or {}), **(scene.get("hits") or {})}
                for action in actions(table.get(band)):
                    self.act(action, seconds, strength, band)
        for cue in score.get("cues") or []:
            for action in actions(cue.get("do")):
                self.act({**{k: v for k, v in cue.items() if k not in ("at", "do")}, **action},
                         moment(cue["at"], heard), 1.0, "cue")
        for name, ref in self.refs.items():          # a snapshot declared under references is kept at its time
            if ref["kind"] == "snapshot" and name not in self.keeps.values() and ref.get("at") is not None:
                self.keeps[min(self.total - 1, lf(moment(ref["at"], heard)))] = name

    def at(self, seconds):
        frame = min(self.total - 1, lf(seconds))
        return next(scene for scene in reversed(self.scenes) if scene["begin"] <= frame)

    def text(self, words):
        if words not in self.texts:
            self.texts.append(words)
        return self.texts.index(words)

    # ---- a scene's own settings
    def scene(self, scene):
        begin, end = scene["begin"], scene["end"]
        rate = scene.get("clock")
        if rate is not None:
            a, b = (rate if isinstance(rate, list) else [rate, rate])
            for frame in range(begin, end):
                self.clock[frame] = a + (b - a) * (frame - begin) / max(1, end - begin - 1)
        if scene.get("push"):
            a, b = vf(begin), vf(end)
            self.post["zoom"][a:b] += float(scene["push"]) * np.linspace(0, 1, b - a, endpoint=False) ** 2
        if scene.get("hold"):
            self.pins.add(min(end - 1, begin + 8))
        if scene.get("under"):
            which = self.text(scene["under"])
            for frame in range(begin, end):
                self.under[frame] = (which, int(scene.get("depth", 3)))
        if scene.get("pulse"):
            # A pulse on a timer, for music with few hits: {every: 1.8, fold: ..., weight: ...}
            timer = dict(scene["pulse"])
            every = float(timer.pop("every", 2.0))
            moment_ = begin / 4 + float(timer.pop("after", every))
            # ``swell`` is the weight on a hit of the music (``on``: low, mid or high); it falls back to
            # ``weight`` over ``fall`` seconds, so the reference presses hardest on the beat and lets go after.
            swell, fall = timer.pop("swell", None), float(timer.pop("fall", 0.75))
            beats = [t for t, _ in self.heard.get(BANDS[timer.pop("on", "low")], [])]
            rest = float(timer.get("weight", 0.8))
            while moment_ < end / 4 - 0.25:
                if swell is not None:
                    since = min((moment_ - t for t in beats if t <= moment_ + 0.13), default=99.0)
                    timer["weight"] = round(rest + (float(swell) - rest) * max(0.0, 1 - max(0.0, since) / fall), 4)
                self.act(dict(do="pulse", **timer), moment_, float(timer.get("strength", 1.0)), ("timer", begin))
                moment_ += every
        if scene.get("walk"):
            self.walk(scene["walk"], begin, end)
        if scene.get("beside"):
            # A second world shares the frame: inside a moving boundary the picture reads other words.
            b = scene["beside"]
            which = self.text(b["text"])
            start = float(b.get("from", b.get("at", 0.5)))
            stop = float(b.get("to", start))
            turn0 = float(b.get("angle", 0.0))
            turn1 = float(b.get("angle_to", turn0))
            for frame in range(begin, end):
                t = (frame - begin) / max(1, end - begin - 1)
                seconds = (frame - begin) / 4
                place = start + (stop - start) * t + float(b.get("sway", 0.0)) * np.sin(
                    2 * np.pi * seconds / float(b.get("period", 4.0)))
                self.sides[frame] = (which, dict(place=float(np.clip(place, 0.0, 1.0)), angle=turn0 + (turn1 - turn0) * t,
                                                 soft=float(b.get("soft", 0.2)), wobble=float(b.get("wobble", 0.0))))
        for stroke in scene.get("paint") or []:
            self.stroke(stroke, begin, end)

    def walk(self, walk, begin, end):
        """Walk through the faces between a list of seeds, at the pace of the music.

        Every plant is a fresh draw from a point on the path between two neighbouring seeds. How far along
        the path the film is depends on how much the music has done so far: distance is spent in proportion
        to the level (raised to ``power``), each hit adds a step, and below ``rest`` the walk stands still.
        ``weight`` below 1 makes it a glide as well: the picture is moved only part of the way to each draw
        and redrawn, more firmly the louder the music (``[quiet, loud]``).
        """
        path = [int(v) for v in walk["seeds"]]
        first = max(1, begin)
        frames = list(range(first, end))
        level = self.heard.get("level") or self.heard.get("loud") or []
        at = lambda f: float(level[min(len(level) - 1, f)]) if level else 1.0      # noqa: E731
        rest, power = float(walk.get("rest", 0.06)), float(walk.get("power", 1.5))
        if walk.get("drive", "music") == "time" or not level:
            flow = np.ones(len(frames))
        else:
            flow = np.array([max(0.0, at(f) - rest) ** power for f in frames])
        steps = np.zeros(len(frames))
        for key in BANDS.values():                   # every hit is a step forward on its own instant
            for seconds, strength in self.heard.get(key, []):
                f = lf(seconds)
                if first <= f < end and at(f) > rest:
                    steps[f - first] += strength
        share = float(walk.get("hits", 0.25)) if steps.sum() else 0.0     # how much of the road the hits cover
        travel = (1 - share) * flow / (flow.sum() + 1e-9) + share * steps / (steps.sum() + 1e-9)
        place = np.clip(np.cumsum(travel) / (travel.sum() + 1e-9), 0, 1) * (len(path) - 1)
        weight = walk.get("weight", 1.0)
        soft, firm = weight if isinstance(weight, list) else (weight, weight)
        every = max(1, int(round(4 * float(walk.get("every", 0.25)))))
        gliding = min(float(soft), float(firm)) < 1
        words = self.text(walk["text"]) if walk.get("text") else None
        settle, waited, last = int(walk.get("settle", 4)), 0, None
        for i, f in enumerate(frames):
            if i % every:
                continue
            # Standing still: after a few more plants to arrive, leave the memory alone, so the face rests
            # instead of being redrawn (and shimmering) every quarter-second.
            waited = waited + 1 if last is not None and abs(place[i] - last) < 1e-4 else 0
            last = place[i]
            if waited > settle:
                continue
            leg = min(len(path) - 2, int(place[i]))
            self.memory[f] = dict(
                brush=None, fold={}, move=None, form=False, soften=0, wander=0.0, text=words,
                fresh=dict(a=path[leg], b=path[leg + 1], t=float(place[i] - leg)),
                weight=float(soft) + (float(firm) - float(soft)) * min(1.0, at(f)),
                digest=walk.get("digest", 900.0 if gliding else None), steady=1000 if gliding else None)
        self.walked = dict(frames=frames, place=[float(v) for v in place])        # for measuring against the film

    def stroke(self, stroke, begin, end):
        """Hold a brush against the picture from ``begin`` to ``end`` (latent frames)."""
        name, way = stroke["brush"], stroke.get("way", "pull")
        if name not in self.refs:
            raise SystemExit(f"A stroke uses '{name}', which is not a reference.")
        fresh = self.refs[name]["seed"] if self.refs[name]["kind"] == "seed" else None
        if fresh is not None and way != "memory":
            raise SystemExit(f"The seed reference '{name}' can only be used with way: memory, or in a pulse.")
        into = stroke.get("into")                    # a morph: from this reference to another over the stroke
        if into is not None:
            if way != "memory" or into not in self.refs:
                raise SystemExit(f"'into: {into}' needs way: memory and a declared reference.")
            if (self.refs[into]["kind"] == "seed") != (fresh is not None):
                raise SystemExit(f"A morph from '{name}' into '{into}' needs two seeds, or two pictures; not one of each.")
        a = begin + int(4 * float(stroke.get("from", 0)))
        b = min(end, begin + int(4 * float(stroke["to"]))) if "to" in stroke else end
        fade = max(1, int(4 * float(stroke.get("fade", 1.5))))
        weight = float(stroke.get("weight", dict(pull=0.3, stain=0.5, seed=1.0, memory=0.8).get(way, 1.0)))
        loud = self.heard.get("loud") or []
        every = int(4 * float(stroke["every"])) if stroke.get("every") else None
        for frame in range(a, b):
            seconds = (frame - a) / 4
            move = dict(rotate=float(stroke.get("turn", 0)) + float(stroke.get("spin", 0)) * seconds,
                        zoom=float(stroke.get("size", 1)) * (1 + float(stroke.get("grow", 0))) ** seconds,
                        dx=float(stroke.get("drift", [0, 0])[0]) * seconds,
                        dy=float(stroke.get("drift", [0, 0])[1]) * seconds)
            level = weight * min(1.0, (frame - a + 1) / fade, (b - frame) / fade)
            if stroke.get("follow") == "loud" and loud:
                level *= loud[min(len(loud) - 1, frame)]
            mark = dict(brush=name, weight=level, form=stroke.get("form", False), move=move,
                        soften=stroke.get("soften", 0), wander=stroke.get("wander", 0.0),
                        digest=stroke.get("digest", 937.0))
            if way == "pull":
                self.pulls.setdefault(frame, []).append(mark)
            elif way == "stain":
                self.stains.setdefault(frame, []).append(mark)
            elif way == "seed":
                self.seeds[frame] = dict(mark, steps=stroke.get("steps"))
            elif way == "words":
                self.words[frame] = dict(mark, text=self.text(stroke["text"]), form=stroke.get("form", True))
            elif way == "memory":
                if frame == max(1, a) or (every and (frame - a) % every == 0 and frame > 0):
                    self.memory[frame] = dict(mark, weight=weight)
                    along = (frame - a) / max(1, b - a - 1)
                    if fresh is not None and into is not None:   # a point on the way between two seeds
                        self.memory[frame].update(brush=None, fold={}, move=None, digest=stroke.get("digest"),
                                                  fresh=dict(a=fresh, b=self.refs[into]["seed"], t=along))
                    elif fresh is not None:            # another draw of the scene's subject
                        self.memory[frame].update(brush=None, fresh=fresh, fold={}, move=None)
                    elif into is not None:             # a blend of two pictures, further along each time
                        # redrawn with the same noise each time, so the face changes only as the blend does
                        self.memory[frame].update(into=into, along=along, steady=1000)
            else:
                raise SystemExit(f"Unknown way '{way}' (pull, stain, memory, seed or words).")

    # ---- something that happens at one moment: a hit in the music, or a cue
    def act(self, action, seconds, strength, band):
        do = action["do"]
        if strength < float(action.get("over", 0)):
            return
        if "gap" in action:
            key = (do, band, action.get("brush"))
            if seconds - self.last.get(key, -99) < float(action["gap"]):
                return
            self.last[key] = seconds
        amount = float(action.get("amount", 1.0)) * strength
        frame = min(self.total - 1, lf(seconds))
        if do in POST:
            q = int(round(seconds * FPS))
            values = (amount * POST[do])[:max(0, len(self.post[do]) - q)]
            self.post[do][q:q + len(values)] = np.maximum(self.post[do][q:q + len(values)], values)
        elif do == "lurch":
            self.clock[frame] = float(action.get("rate", 5.0))
        elif do == "clock":
            for f in range(frame, min(self.total, frame + int(4 * float(action.get("for", 1))))):
                self.clock[f] = float(action["rate"])
        elif do == "hold":
            self.pins.add(frame)
        elif do == "memory":
            self.memory[max(1, frame)] = dict(brush=action["brush"], weight=float(action.get("weight", 0.8)),
                                              form=False, move=self.spin(action), soften=action.get("soften", 0),
                                              wander=action.get("wander", 0.0), digest=action.get("digest", 937.0))
        elif do == "keep":
            self.keeps[frame] = action["name"]     # a snapshot of the film, usable later as a brush
        elif do == "pulse":
            # The beat reshapes the scene: it is redrawn towards a reference (a brush, the next card of a
            # deck, or a folded copy of itself) and remembers the redrawing.
            count = self.last[("pulses", band)] = self.last.get(("pulses", band), -1) + 1
            deck = action.get("deck")
            brush = deck[(count // int(action.get("hold", 4))) % len(deck)] if deck else action.get("brush")
            brush = None if brush in (None, "self") else brush
            seeds = action.get("seeds", action.get("seed"))
            fresh = None
            words = action.get("text")
            if seeds is not None:                  # another draw of the same subject, from its own seed
                turn = count // int(action.get("hold", 1))
                fresh = seeds[turn % len(seeds)] if isinstance(seeds, list) else int(seeds) + turn
                brush = None
            elif brush is not None and self.refs.get(brush, {}).get("kind") == "seed":   # the same, by name
                fresh, words, brush = self.refs[brush]["seed"], words or self.refs[brush].get("text"), None
            level = action.get("digest", None if fresh is not None and float(action.get("weight", 0.8)) >= 1 else 937.0)
            if level == "loud":
                loud = self.heard.get("loud") or [1.0]
                level = 833.0 + 140.0 * loud[min(len(loud) - 1, frame)]
            shape = action.get("fold", "none" if fresh is not None else "mirror")
            if isinstance(shape, list):            # a cycle of folds, one per pulse
                shape = shape[count % len(shape)]
            shape = dict(mirror="x") if shape == "mirror" else dict(kaleido=6) if shape == "kaleido" else \
                {} if shape in ("none", None, False) else dict(shape)
            shape["rotate"] = shape.get("rotate", 0.0) + count * float(action.get("step", 0))
            self.memory[max(1, frame)] = dict(
                brush=brush, fold=shape, form=action.get("form", False) if brush else False, digest=level,
                soften=action.get("soften", 0), fresh=fresh, steady=action.get("steady"),
                inside=bool(action.get("inside")) and bool(brush), full=action.get("full") if brush else None,
                text=self.text(words) if words else None, side=action.get("side"),
                wander=action.get("wander", 0.0), move=self.spin(action) if brush else None,
                weight=min(1.0, float(action.get("weight", 0.8)) * (0.5 + 0.5 * strength)))
        elif do == "material":
            which = self.text(action["text"])
            for f in range(frame, min(self.total, frame + max(1, int(round(4 * float(action.get("for", 0.5))))))):
                self.under[f] = (which, int(action.get("depth", 1)))
        elif do in ("ring", "band"):
            # A travelling shape of one colour, drawn into the half-finished frame so the model paints it
            # in the scene's own material (bubbles, petals, sparks). It is laid on the picture: an overlay.
            colour = action.get("colour", [255, 215, 150])
            if action.get("colours"):              # a palette, one pigment per hit
                turn = self.last[("pigment", band, do)] = self.last.get(("pigment", band, do), -1) + 1
                colour = action["colours"][turn % len(action["colours"])]
            if isinstance(colour, str) and self.refs.get(colour, {}).get("kind") == "colour":
                colour = self.refs[colour]["rgb"]      # a colour reference, by name
            colour = config.rgb(colour)
            span = int(action.get("frames", 3))
            steady = do == "ring" and any(k in action for k in ("speed", "from", "outline", "outlines"))
            outline = action.get("outline", "circle")
            if action.get("outlines"):             # a list of outlines, each used for ``per`` hits in a row
                turn = self.last[("outline", band, do)] = self.last.get(("outline", band, do), -1) + 1
                outline = action["outlines"][(turn // int(action.get("per", 1))) % len(action["outlines"])]
            if outline not in patterns.OUTLINES:
                raise SystemExit(f"Unknown outline '{outline}' ({', '.join(patterns.OUTLINES)}).")
            sides, turned, star = patterns.OUTLINES[outline]
            for k in range(span):
                paint = float(action.get("weight", 0.7)) * min(1.0, strength + 0.3)
                if steady:
                    # A ring that leaves on the hit and grows at one speed, measured from the hit's own time
                    # and not from the frame it fell in, so rings from a steady beat stay evenly spaced:
                    # several are in the picture at once, one inside the other.
                    age = (4 * (frame + k) - 1.5) / FPS - seconds
                    if age < 0:
                        continue
                    shape = dict(shape="ring", centre=list(action.get("centre", (0, 0))),
                                 radius=round(float(action.get("from", 0.0)) + float(action.get("speed", 0.55)) * age, 4),
                                 width=float(action.get("width", 0.13)))
                    if sides:                      # ``spin`` turns the outline as it grows, in degrees a second
                        shape.update(sides=sides, star=star,
                                     turn=round(turned + float(action.get("turn", 0)) + float(action.get("spin", 0)) * age, 2))
                    paint *= max(0.0, 1 - age / (span / 4)) ** float(action.get("fade", 0.0))
                elif do == "ring":
                    shape = dict(shape="ring", progress=(k + 1) / (span + 1), centre=list(action.get("centre", (0, 0))),
                                 width=float(action.get("width", 0.13)))
                else:
                    shape = dict(shape="band", progress=0.04 + 0.92 * (k + 1) / span, angle=float(action.get("angle", 0)),
                                 width=float(action.get("width", 0.14)))
                if frame + k < self.total:
                    self.pulls.setdefault(frame + k, []).append(dict(
                        colour=colour, window=shape, stay=float(action.get("stay", 0.0)),
                        weight=round(paint, 4) if steady else paint))
        elif do in ("ripple", "wave"):
            # The picture itself is displaced, like a ripple crossing water; nothing is painted on it.
            span = int(action.get("frames", 4))
            turn = self.last[("waves", band)] = self.last.get(("waves", band), -1) + 1
            for k in range(span):
                fade = min(1.0, strength + 0.3) * (1 - k / (span + 1))
                if do == "ripple":
                    shape = dict(shape="ripple", progress=(k + 1) / (span + 1), centre=list(action.get("centre", (0, 0))),
                                 width=float(action.get("width", 0.22)), amount=fade * float(action.get("amount", 0.08)))
                else:
                    shape = dict(shape="wave", phase=0.25 * k + 0.5 * turn, angle=float(action.get("angle", 0)),
                                 wavelength=float(action.get("wavelength", 0.7)),
                                 amount=fade * float(action.get("amount", 0.04)))
                if frame + k < self.total:
                    self.bends.setdefault(frame + k, []).append(shape)
        elif do == "stamp":
            span = int(action.get("frames", 3))
            through = action.get("through", "form")
            for k in range(span):
                mark = dict(brush=action["brush"], move=self.spin(action), form=through == "form",
                            weight=float(action.get("weight", 0.6)) * min(1.0, strength + 0.3))
                if through == "ring":
                    mark["window"] = dict(shape="ring", progress=(k + 1) / (span + 1),
                                          centre=list(action.get("centre", (0, 0))), width=float(action.get("width", 0.14)))
                elif through == "band":
                    mark["window"] = dict(shape="band", progress=0.04 + 0.92 * (k + 1) / span,
                                          angle=float(action.get("angle", 0)), width=0.16)
                else:
                    mark["weight"] *= (1 - k / span)
                if frame + k < self.total:
                    self.pulls.setdefault(frame + k, []).append(mark)
        else:
            raise SystemExit(f"Unknown action '{do}'.")

    def spin(self, action):
        """Each stamp of a brush can land turned a little further than the last."""
        key = ("turned", action.get("brush"))
        self.last[key] = self.last.get(key, float(action.get("turn", 0)) - float(action.get("step", 0))) \
            + float(action.get("step", 0))
        return dict(rotate=self.last[key], zoom=float(action.get("size", 1)), dx=0.0, dy=0.0)

    def describe(self):
        heard = self.heard
        lines = [f"{heard['duration']:.1f} s, {self.total} latent frames"]
        if heard.get("sections"):
            lines.append("music: " + "  ".join(f"{p['start']:.1f} {p['label']}" for p in heard["sections"]))
            lines.append(f"       drop {heard.get('drop')}  silence {heard.get('silence')}  "
                         f"hits low/mid/high {len(heard['kick'])}/{len(heard['snare'])}/{len(heard['hat'])}")
        for scene in self.scenes:
            b, e = scene["begin"], scene["end"]
            count = lambda table: sum(1 for f in table if b <= f < e)  # noqa: E731
            strokes = ", ".join(f"{s['brush']}:{s.get('way', 'pull')}" for s in scene.get("paint") or []) or "-"
            lines.append(f"{vf(b) / FPS:6.1f} s  {scene.get('name', '?'):<14} {(e - b) / 4:5.1f} s  "
                         f"{'cut' if scene.get('cut') else 'morph %.1f s' % (scene['morph'] / 4):<12} paint: {strokes}  "
                         f"[pull frames {count(self.pulls)}, bend {count(self.bends)}, sides {count(self.sides)}, keeps {count(self.keeps)}, memory {count(self.memory)}, clock {count(self.clock)}]")
        return "\n".join(lines)


def read(path):
    """A score as a dictionary, from JSON or YAML (the keys are the same)."""
    text = Path(path).read_text()
    return json.loads(text) if str(path).endswith(".json") else yaml.safe_load(text)


def export(plan, name, seed, ground="", source=None):
    """The plan as plain data: the contract between planning and rendering, saved beside the film.

    ``frames`` has an entry for every latent frame on which something is set, keyed by its number:

    * ``words``   - how much of each scene's text the model reads (given only when it changes);
    * ``clock``   - how far the model's clock advances;
    * ``memory``  - what is planted in the pinned memory slot: the reference (``brush``, a ``fresh`` seed,
                    or the frame itself folded), the pressure, the ``digest`` noise level, the text to redraw under;
    * ``pulls``, ``stains``, ``bends`` - what is done to the half-drawn frame;
    * ``side``, ``under``, ``inside`` - other words for a region or for the deeper layers;
    * ``start``   - an image the frame starts from instead of noise;
    * ``keep`` / ``pin`` - a snapshot taken, or the newest frame pinned.
    """
    ground = (ground or "").strip()
    # a text that starts with "~" is used alone, without the film's ground words
    worded = lambda text: text[1:].strip() if text.startswith("~") else (ground + " " + text).strip()   # noqa: E731
    frames, previous = {}, None
    for f in range(plan.total):
        row = {}
        if plan.weights[f] != previous:
            row["words"] = previous = plan.weights[f]
        for key, table in (("clock", plan.clock), ("memory", plan.memory), ("pulls", plan.pulls), ("stains", plan.stains),
                           ("start", plan.seeds), ("inside", plan.words), ("bends", plan.bends), ("keep", plan.keeps)):
            if f in table:
                row[key] = table[f]
        if f in plan.sides:
            row["side"] = dict(plan.sides[f][1], text=plan.sides[f][0])
        if f in plan.under:
            row["under"] = dict(text=plan.under[f][0], layer=plan.under[f][1])
        if f in plan.pins:
            row["pin"] = True
        if row:
            frames[str(f)] = dict(seconds=round(vf(f) / FPS, 4), **row)
    heard = plan.heard
    return dict(
        kind="fastframes-plan", version=1, name=name, source=str(source) if source else None, seed=int(seed),
        seconds=heard["duration"], latent_frames=plan.total, seconds_per_latent_frame=0.25, video_frames_per_latent_frame=4,
        track=heard.get("path"), sections=heard.get("sections", []), references=plan.refs,
        scenes=[dict(name=scene.get("name", str(i)), begins=round(vf(scene["begin"]) / FPS, 4), said=scene["text"],
                     given=worded(scene["text"])) for i, scene in enumerate(plan.scenes)],
        texts=[dict(said=text, given=worded(text)) for text in plan.texts],
        frames=frames,
        effects={key: [[i, float(v)] for i, v in enumerate(values) if v] for key, values in plan.post.items() if values.any()})


class Program:
    """A saved plan, opened for the renderer: every table looked up by latent frame."""

    def __init__(self, data):
        if data.get("kind") != "fastframes-plan":
            raise SystemExit("This is not a plan file (write one with: python -m artmachine.score SCORE --plan).")
        self.data, self.total = data, data["latent_frames"]
        self.name, self.seed, self.refs = data["name"], data["seed"], data["references"]
        self.clock, self.memory, self.pulls, self.stains, self.start, self.inside = {}, {}, {}, {}, {}, {}
        self.bends, self.sides, self.under, self.keeps, self.pins, self.weights = {}, {}, {}, {}, set(), []
        tables = dict(clock=self.clock, memory=self.memory, pulls=self.pulls, stains=self.stains, start=self.start,
                      inside=self.inside, bends=self.bends, side=self.sides, under=self.under, keep=self.keeps)
        current = None
        for f in range(self.total):
            row = data["frames"].get(str(f), {})
            current = row.get("words", current)
            self.weights.append(current)
            for key, table in tables.items():
                if key in row:
                    table[f] = row[key]
            if row.get("pin"):
                self.pins.add(f)
        self.post = {key: np.zeros(4 * self.total + 32) for key in POST}
        for key, pairs in data.get("effects", {}).items():
            for index, value in pairs:
                self.post[key][index] = value


def digest(score, heard):
    """What a score compiles to, reduced to comparable values: two scores with the same digest make the same film."""
    import hashlib

    def h(array):
        return hashlib.sha1(np.round(np.asarray(array, dtype=np.float64), 5).astype("float32").tobytes()).hexdigest()[:12]

    def clean(value):
        if isinstance(value, dict):
            return {str(k): clean(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
        if isinstance(value, (list, tuple)):
            return [clean(v) for v in value]
        if isinstance(value, (np.floating, float)):
            return round(float(value), 6)
        return int(value) if isinstance(value, np.integer) else value

    program = Program(json.loads(json.dumps(export(Plan(score, heard), "digest", 0))))   # through the file format
    said = lambda i: program.data["texts"][i]["said"] if i is not None else None          # noqa: E731
    out = {}
    for f in range(program.total):
        row = dict(words=[round(w, 6) for w in program.weights[f]])
        if f in program.clock:
            row["clock"] = round(float(program.clock[f]), 6)
        if f in program.memory:
            m = dict(program.memory[f])
            m["text"] = said(m.get("text"))
            for key in ("fresh", "fold", "side", "text"):
                m.setdefault(key, None)
            row["memory"] = clean(m)
        if f in program.pulls:
            marks = []
            for m in program.pulls[f]:
                if "colour" in m:
                    marks.append(dict(colour=list(m["colour"]), map=h(m["weight"] * window(m["window"])),
                                      stay=round(m.get("stay", 0.0), 6)))
                else:
                    marks.append(clean(dict(brush=m["brush"], weight=m["weight"], form=m.get("form", False), move=m["move"],
                                            window=h(window(m["window"])) if "window" in m else None)))
            row["pulls"] = marks
        if f in program.stains:
            row["stains"] = [clean(dict(brush=m["brush"], weight=m["weight"], form=m["form"], move=m["move"]))
                             for m in program.stains[f]]
        if f in program.start:
            m = program.start[f]
            row["start"] = clean(dict(brush=m["brush"], weight=m["weight"], move=m["move"], steps=m.get("steps")))
        if f in program.inside:
            m = program.inside[f]
            row["inside"] = clean(dict(brush=m["brush"], weight=m["weight"], form=m["form"], move=m["move"], text=said(m["text"])))
        if f in program.bends:
            row["bend"] = h(bend(program.bends[f]))
        if f in program.sides:
            row["side"] = dict(text=said(program.sides[f]["text"]), mask=h(side(program.sides[f])))
        if f in program.under:
            row["under"] = dict(text=said(program.under[f]["text"]), layer=int(program.under[f]["layer"]))
        if f in program.keeps:
            row["keep"] = program.keeps[f]
        if f in program.pins:
            row["pin"] = True
        out[str(f)] = row
    return dict(total=program.total, frames=out, post={k: h(v[:4 * program.total]) for k, v in program.post.items()})


def hear(score, base):
    if score.get("track"):
        path = (base / score["track"]) if not Path(score["track"]).is_absolute() else Path(score["track"])
        if not path.exists():
            path = paths.WORK / score["track"]
        heard = listen.heard(path)                   # saved beside the track; hand edits there are used
        heard["path"] = str(path)
        if score.get("length"):
            heard["duration"] = min(heard["duration"], float(score["length"]))
        heard["duration"] += float(score.get("tail", 0))     # picture that runs on in silence after the music
        return heard
    if not score.get("length"):
        raise SystemExit("A score needs a track or a length (seconds).")
    return dict(duration=float(score["length"]), kick=[], snare=[], hat=[], sections=[], loud=[])


# ----------------------------------------------------------------------------- rendering
class Brush:
    """A reference image: its latent, and maps of where its forms are."""

    def __init__(self, pixels, latent):
        import torch
        import torch.nn.functional as F
        self.latent = latent
        luma = F.interpolate((pixels.float().mean(-1) / 255)[None, None], size=LATENT, mode="area")[0, 0]
        figure = (luma - luma.median()).abs()
        self.forms = {True: (figure / (figure.max() + 1e-6)).clamp(0, 1) ** 0.7, "light": luma, "dark": 1 - luma,
                      False: torch.ones(LATENT)}
        self.mean = latent.float().mean(dim=(-1, -2), keepdim=True)

    def placed(self, move):
        """The latent and a function giving a form map, both moved as the stroke says."""
        from .engine import warp
        still = not move or (move["rotate"] == 0 and move["zoom"] == 1 and move["dx"] == 0 and move["dy"] == 0)
        latent = self.latent if still else warp(self.latent, **move)

        def form(mode):
            base = self.forms[mode if mode in (False, "light", "dark") else True]
            return base if still or mode is False else warp(base[None, None, None], **move)[0, 0, 0].clamp(0, 1)
        return latent, form


class Snapshot(Brush):
    """A frame of the film itself, kept to be used as a brush later in the same film."""

    def __init__(self, latent):
        import torch
        self.latent = latent
        self.forms = {key: torch.ones(LATENT) for key in (True, False, "light", "dark")}
        self.mean = latent.float().mean(dim=(-1, -2), keepdim=True)


def compile_score(path, seed=None):
    """Check a score, listen to its track and plan it: ``[(variation name, plan as plain data, summary)]``.

    A score without ``vary`` gives one plan, named after the file. With it, one per variation, named
    ``<file>_<variation>``.
    """
    path = Path(path)
    score = read(path)
    config.report(path, score)
    out = []
    for label, version in config.variations(score):
        heard = hear(version, path.parent)
        plan = Plan(version, heard, path.parent)
        name = path.stem if label is None else f"{path.stem}_{label}"
        data = export(plan, name, version.get("seed", 0) if seed is None else seed, version.get("ground"), path)
        out.append((label, data, plan.describe()))
    return out


def render(data, verbose=False):
    """Render a plan (the data ``export`` makes, or the file it was saved to). Nothing else is consulted."""
    import torch
    from PIL import Image
    from .engine import Engine, Mp4Writer, blend, distort

    plan = Program(data)
    name, seed = plan.name, plan.seed
    engine = Engine()
    tour = engine.encode([scene["given"] for scene in data["scenes"]])
    extras = engine.encode([text["given"] for text in data["texts"]]) if data["texts"] else []
    solid = lambda rgb: torch.tensor(rgb, dtype=torch.uint8).expand(480, 832, 3)     # noqa: E731
    names, images, saved = [], [], {}
    for ref_name, ref in plan.refs.items():
        if ref["kind"] == "latent":                  # a frame saved as the model holds it
            saved[ref_name] = torch.load(ref["file"]).to(engine.device, torch.bfloat16)
        elif ref["kind"] in ("image", "colour"):
            names.append(ref_name)
            images.append(solid(ref["rgb"]) if ref["kind"] == "colour" else torch.from_numpy(np.asarray(
                Image.open(ref["file"]).convert("RGB").resize((832, 480), Image.LANCZOS)).copy()))
    brushes = {n: Brush(p, l) for n, p, l in zip(names, images, engine.encode_pixels(images))} if names else {}
    brushes.update({n: Snapshot(l) for n, l in saved.items()})
    colours = sorted({tuple(m["colour"]) for marks in plan.pulls.values() for m in marks if "colour" in m})
    glows = dict(zip(colours, engine.encode_pixels([solid(list(c)) for c in colours]))) if colours else {}
    weights, total = plan.weights, 4 * plan.total - 3
    (OUT / "work").mkdir(parents=True, exist_ok=True)
    writer = Mp4Writer(OUT / "work" / f"{name}.mp4")
    state = {"count": 0}

    def next_embeds(frame):
        if frame == 0 or weights[frame] == weights[frame - 1]:
            return None
        return blend(tour, weights[frame]), False

    def on_chunk(frame, pixels, seconds, mps_gb):
        pixels = effects(pixels, state["count"], plan.post)
        index = state["count"] + torch.arange(len(pixels))
        gain = torch.minimum((index + 1) / FADE_IN, (total - index) / FADE_OUT).clamp(0, 1)
        writer.write((pixels.float() * gain.view(-1, 1, 1, 1)).round().to(torch.uint8))
        state["count"] += len(pixels)
        if verbose or frame % 32 == 0:
            print(f"  {frame / 4:5.1f} s of {plan.total / 4:.0f}  {seconds * 1000:.0f} ms/frame  {mps_gb:.1f} GB", flush=True)

    def fx(frame):  # a clock change shows one frame later, so it is set on the frame before its cue
        controls = dict(clock_rate=plan.clock[frame + 1]) if frame + 1 in plan.clock else {}
        shape = {}
        pulls = []
        for mark in plan.pulls.get(frame, []):
            if "colour" in mark:
                area = torch.from_numpy((mark["weight"] * window(mark["window"])).astype("float32"))
                glow = glows[tuple(mark["colour"])]
                pulls.append((glow, area))
                if mark.get("stay"):               # the paint is also remembered, so the scene grows from it
                    shape.setdefault("ghost", []).append((glow, mark["stay"] * area))
                continue
            latent, form = brushes[mark["brush"]].placed(mark["move"])
            area = torch.from_numpy(window(mark["window"]).astype("float32")) if "window" in mark else form(mark["form"])
            pulls.append((latent, (mark["weight"] * area).clamp(0, 1)))
        if pulls:
            shape["pull"] = pulls
        for mark in plan.stains.get(frame, []):
            brush = brushes[mark["brush"]]
            latent, form = brush.placed(mark["move"])
            lift = mark["weight"] * form(mark["form"]) * (latent.float() - brush.mean)[0].cpu()
            shape["lift"] = lift if "lift" not in shape else shape["lift"] + lift
        if frame in plan.bends:
            shape["bend"] = torch.from_numpy(bend(plan.bends[frame]))
        if shape:
            controls["shape"] = shape
        if frame in plan.memory and plan.memory[frame]["brush"] in (None, *brushes):   # a snapshot may not exist yet
            mark = plan.memory[frame]
            if mark["brush"] is None:
                latent, form = None, lambda mode: torch.ones(LATENT)
            else:
                latent, form = brushes[mark["brush"]].placed(mark["move"])
            if mark.get("into") in brushes:        # part of the way from one picture to another
                other = brushes[mark["into"]].placed(mark["move"])[0].float()
                latent = (latent.float() + mark["along"] * (other - latent.float())).to(latent.dtype)
            if latent is not None and (mark.get("soften") or mark.get("wander")):
                latent = distort(latent, mark.get("soften", 0), mark.get("wander", 0.0), seed=frame)
            level = mark.get("digest")
            only = None
            if mark.get("inside"):                 # redraw only where the reference has its forms; the rest
                import torch.nn.functional as F    # of the frame is remembered as the model drew it
                only = F.max_pool2d(form(mark["form"])[None, None].float(), 5, 1, 2)[0, 0].clamp(0, 1)
            if mark.get("side") and frame in plan.sides:   # reshape one of the two worlds only
                inside = torch.from_numpy(side(plan.sides[frame]))
                only = inside if mark["side"] == "beside" else 1 - inside
            controls["memory"] = dict(
                image=latent, fold=mark.get("fold"), region=only, fresh=mark.get("fresh"), steady=mark.get("steady"),
                embeds=extras[mark["text"]] if mark.get("text") is not None else None,
                pressure=(mark["weight"] * form(mark["form"])).clamp(0, 1) if not mark.get("full") else
                torch.maximum((mark["weight"] * form(mark["form"])).clamp(0, 1), form(mark["full"]).clamp(0, 1)),
                digest=float(level) if level not in (None, False, "none") else None)
        if frame in plan.start:
            mark = plan.start[frame]
            controls["feedback"] = dict(source=brushes[mark["brush"]].placed(mark["move"])[0], mix=mark["weight"],
                                        steps=mark["steps"])
        if frame in plan.inside:
            mark = plan.inside[frame]
            mask = brushes[mark["brush"]].placed(mark["move"])[1](mark["form"])
            mask = torch.nn.functional.interpolate(mask[None, None], size=(30, 52), mode="area")[0, 0]
            controls["region"] = (extras[mark["text"]], (mark["weight"] * mask).clamp(0, 1))
        if frame in plan.sides and "region" not in controls:
            mask = torch.from_numpy(side(plan.sides[frame]))
            small = torch.nn.functional.interpolate(mask[None, None], size=(30, 52), mode="area")[0, 0]
            controls["region"] = (extras[plan.sides[frame]["text"]], small.clamp(0, 1))
        if frame in plan.under:
            controls["deep"] = (extras[plan.under[frame]["text"]], plan.under[frame]["layer"])
        return controls

    def on_latent(frame, latent):
        if frame in plan.keeps:
            brushes[plan.keeps[frame]] = Snapshot(latent.clone())

    engine.rollout_endless(tour[0], seed, on_chunk, next_embeds=next_embeds, max_frames=plan.total, fx=fx,
                           on_latent=on_latent if plan.keeps else None,
                           reanchor=(lambda frame: frame in plan.pins) if plan.pins else None)
    writer.close()
    seconds = state["count"] / FPS
    video, final = OUT / "work" / f"{name}.mp4", OUT / f"{name}.mp4"
    if data.get("track"):
        sound(data["track"], seconds, OUT / "work" / f"{name}.wav")
        mux(video, OUT / "work" / f"{name}.wav", final)
    else:
        final.write_bytes(video.read_bytes())
    sheet(final, seconds)
    print(final)
    return final


def sound(source, seconds, out):
    """The track as the film's sound: levelled to -15.5 LUFS, faded, trimmed to the picture."""
    text = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(source), "-af", "ebur128", "-f", "null", "-"],
                          capture_output=True, text=True).stderr
    level = float(text.rsplit("I:", 1)[1].split()[0])
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(source), "-t", f"{seconds}", "-af",
                    f"volume={min(6.0, -15.5 - level):.1f}dB,afade=t=in:d=1.5,afade=t=out:st={seconds - 3.5}:d=3.5,"
                    f"apad=whole_dur={seconds}", "-ar", str(SR), str(out)], check=True)


def sheet(film, seconds, columns=6):
    """A contact sheet beside the film: one frame every two seconds."""
    count = int(seconds // 2)
    rows = -(-count // columns)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(film), "-vf",
                    f"fps=1/2:start_time=1,scale=312:180,tile={columns}x{rows}", "-frames:v", "1", "-q:v", "4",
                    str(film.with_name(film.stem + "_sheet.jpg"))], check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("score", nargs="?", help="a score (YAML or JSON), or a saved plan (.plan.json)")
    parser.add_argument("--check", action="store_true", help="check the score, print the resolved timeline and stop")
    parser.add_argument("--plan", action="store_true", help="write the plan beside the film and stop")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--only", nargs="+", metavar="NAME", help="render only these variations of a score with 'vary'")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    if not args.score:
        parser.error("give a score file")
    if args.score.endswith(".plan.json"):            # a saved plan renders as it is
        return render(json.loads(Path(args.score).read_text()), args.verbose)
    plans = compile_score(args.score, args.seed)
    if args.only:
        plans = [item for item in plans if item[0] in args.only]
        if not plans:
            raise SystemExit(f"No variation called {', '.join(args.only)} in {args.score}.")
    OUT.mkdir(parents=True, exist_ok=True)
    for label, data, summary in plans:
        print(f"\n== {data['name']}" if label is not None else "", flush=True)
        print(summary, flush=True)
        if args.check:
            continue
        saved = OUT / f"{data['name']}.plan.json"
        saved.write_text(json.dumps(data, indent=1))
        print(saved)
        if args.plan:
            continue
        if len(plans) > 1:
            # One process per variation: the model's memory is only given back for certain when a process ends,
            # and the memory guard refuses to load a second model beside the first.
            done = subprocess.run([sys.executable, "-m", "artmachine.score", str(saved)] + (["--verbose"] if args.verbose else []))
            if done.returncode:
                raise SystemExit(f"{data['name']} did not render; stopping before the remaining variations.")
        else:
            render(json.loads(saved.read_text()), args.verbose)   # from the file, so film and plan cannot differ


if __name__ == "__main__":
    main()
