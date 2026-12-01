"""How well a film followed its mask: where its masses are, and whether each colour landed where the mask put it.

    uv run art-machine measure NAME        # writes measures/NAME.json in the workspace

Per section, over every latent frame after the mask is born:

* agreement - the correlation between the mask and the film as 26 x 15 maps of brightness above the dark ground
  (1: the film's bright masses are the mask's; about 0.2 is chance);
* colours - for each of the mask's colours that covers enough of the frame, the film's average colour inside that
  region is compared with the section's colours by hue; it "landed" if the nearest is the one the mask used.

This is a measurement of placement, not of beauty: a film can follow its mask closely and add nothing to it.
"""
import colorsys
import json
import subprocess

import numpy as np
from PIL import Image

from . import paths


def hue(rgb):
    return colorsys.rgb_to_hsv(*(float(c) / 255 for c in rgb))


def apart(a, b):
    """Distance between two colours for naming: hue (as an angle) where both are colourful, else lightness and saturation."""
    (h1, s1, v1), (h2, s2, v2) = hue(a), hue(b)
    turn = min(abs(h1 - h2), 1 - abs(h1 - h2)) * 2            # 0..1
    weight = min(s1, s2)                                       # hue means little for near-greys
    return weight * turn + (1 - weight) * (abs(s1 - s2) + 0.5 * abs(v1 - v2))


def measure(name, quiet=False):
    film = paths.FILMS / f"{name}.mp4"
    if not film.exists():
        raise SystemExit(f"There is no film called {name} yet (uv run art-machine render {name}).")
    export = json.loads((paths.COMPS / f"{name}.export.json").read_text())
    comp = json.loads((paths.COMPS / f"{name}.json").read_text())
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(film), "-vf", "scale=104:60", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    video = np.frombuffer(raw, dtype="uint8").reshape(-1, 60, 104, 3).astype("float32")
    frames = min(export["frames"], (len(video) + 1) // 4)
    small = lambda m: m.reshape(15, 4, 26, 4).mean((1, 3))                             # noqa: E731
    rows = []
    for part, s in zip(export["sections"], comp["sections"]):
        tones = [s["band"]] + list(s.get("tones") or [])
        ground = np.array(s["ground"], dtype="float32")
        agree, landed = [], {k: [0, 0] for k in range(len(tones))}
        for f in range(1, frames + 1):
            t = (4 * f - 1.5) / 16
            if not (part["start"] + s.get("born", 0) + 0.5 <= t < part["end"]):
                continue
            mask = np.asarray(Image.open(paths.WORK / export["masks"] / f"w{f:03d}.png").convert("RGB").resize((104, 60), Image.BILINEAR), dtype="float32")
            shot = video[min(len(video) - 1, 4 * f - 2)]
            a, b = small(np.abs(mask - ground).max(-1)).ravel(), small(shot.max(-1)).ravel()
            a, b = a - a.mean(), b - b.mean()
            agree.append(float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-9)))
            lit = np.abs(mask - ground).max(-1) > 40
            nearest = np.argmin(np.stack([np.abs(mask - np.array(c, dtype="float32")).sum(-1) for c in tones]), axis=0)
            for k in range(len(tones)):
                region = lit & (nearest == k)
                if region.sum() < 120:                                                # under 2% of the frame: too small to judge
                    continue
                inside = shot[region]
                inside = inside[inside.max(-1) > 50]                                  # the film's lit pixels there
                if len(inside) < 40:
                    continue
                landed[k][1] += 1
                landed[k][0] += int(np.argmin([apart(inside.mean(0), c) for c in tones]) == k)
        rows.append(dict(section=s["name"], agreement=round(float(np.mean(agree)), 3) if agree else None,
                         colours=[dict(colour=tones[k], frames=n, landed=round(hit / n, 2)) for k, (hit, n) in landed.items() if n]))
    paths.MEASURES.mkdir(parents=True, exist_ok=True)
    (paths.MEASURES / f"{name}.json").write_text(json.dumps(rows, indent=1))
    if not quiet:
        print(f"{name}: agreement with the mask (1 is identical, about 0.2 is chance)")
        for r in rows:
            print(f"  {r['section']:<16} {r['agreement'] if r['agreement'] is not None else '  - '}  "
                  + "  ".join(f"{tuple(c['colour'])} landed {c['landed']:.2f}" for c in r["colours"]))
    return rows
