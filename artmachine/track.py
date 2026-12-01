"""Listen to a music track and report what a film needs to follow it.

    uv run python -m artmachine.track path/to/track.mp3            # what was heard (from the saved file if there is one)
    uv run python -m artmachine.track path/to/track.mp3 --fresh    # listen again and overwrite the saved file

What is heard is saved beside the track as ``<track>.heard.json`` and reused while the track does not
change. That file can be edited by hand - move the drop, rename a section, delete a false hit - and the
edits are what every film then uses.

``analyse`` finds, with times in seconds:

* drum hits in three bands - low (kick), middle (snare) and high (hats) - each with a strength 0..1;
* the tempo;
* the level, four times a second, with little smoothing (``level``) and with two seconds of it (``loud``);
* the drop (the moment the track gets suddenly and lastingly bigger), the silence before it if
  there is one, the point where a steady beat first arrives, and the point where the track falls
  away again after the drop.

NumPy only; ffmpeg decodes the file.
"""
import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

SR, HOP, WIN = 44100, 441, 2048           # one analysis frame every 10 ms
RATE = SR / HOP
LISTENER = 5                              # raise when the analysis changes, so saved files are refreshed
BANDS = dict(kick=(30, 150), snare=(1500, 6000), hat=(7000, 16000))
GAP = dict(kick=0.11, snare=0.11, hat=0.055)   # shortest time between two hits of one kind


def load(path):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le",
                          "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype="<f4").astype(np.float64)


def spectrogram(x):
    count = 1 + (len(x) - WIN) // HOP
    index = np.arange(WIN)[None, :] + HOP * np.arange(count)[:, None]
    return np.abs(np.fft.rfft(x[index] * np.hanning(WIN), axis=1))


def running(values, seconds, fn=np.median):
    half = int(seconds * RATE / 2)
    return np.array([fn(values[max(0, i - half):i + half + 1]) for i in range(len(values))])


def hits(flux, gap):
    """Peaks of an onset curve that stand clear of their surroundings: [(time, strength)]."""
    floor = running(flux, 1.0)
    spread = running(np.abs(flux - floor), 1.0) + 1e-9
    score = (flux - floor) / spread
    strong = flux / (np.percentile(flux, 99) + 1e-9)
    out, last = [], -1e9
    for i in np.argsort(-flux):
        if score[i] < 6 or strong[i] < 0.12:
            continue
        if flux[i] < flux[max(0, i - 2):i + 3].max():
            continue
        out.append(i)
    kept = []
    for i in sorted(out, key=lambda i: -flux[i]):
        if all(abs(i - j) >= gap * RATE for j in kept):
            kept.append(i)
    return sorted((round((i * HOP + WIN / 2) / SR, 3), round(float(min(1.0, strong[i])), 3)) for i in kept)


def analyse(path):
    x = load(path)
    duration = len(x) / SR
    mag = spectrogram(x)
    freqs = np.fft.rfftfreq(WIN, 1 / SR)
    log = np.log1p(40 * mag / (mag.max() + 1e-9))
    rise = np.maximum(0, np.diff(log, axis=0, prepend=log[:1]))
    out = dict(duration=round(duration, 3))
    energy = {}
    for name, (low, high) in BANDS.items():
        band = (freqs >= low) & (freqs < high)
        out[name] = hits(rise[:, band].sum(1), GAP[name])
        energy[name] = (mag[:, band] ** 2).sum(1)
    low = np.array([t for t, _ in out["kick"]])           # a kick's click is not a snare
    out["snare"] = [(t, v) for t, v in out["snare"] if v >= 0.5 or not len(low) or np.abs(low - t).min() > 0.03]
    loud = np.sqrt((mag ** 2).sum(1))
    times = (np.arange(len(loud)) * HOP + WIN / 2) / SR
    sounding = np.nonzero(loud > 0.02 * loud.max())[0]     # a generated track can end early: drop the dead air
    duration = min(duration, times[sounding[-1]] + 2.0)
    out["duration"] = round(float(duration), 3)

    # tempo: the lag at which the onset curve best repeats, between 70 and 180 BPM
    flux = rise.sum(1) - rise.sum(1).mean()
    lags = np.arange(int(RATE * 60 / 180), int(RATE * 60 / 70))
    fit = np.array([np.dot(flux[:-lag], flux[lag:]) for lag in lags])
    out["bpm"] = round(float(60 * RATE / lags[fit.argmax()]), 1)

    # the drop: the start of a big stretch of the track that stands far above the moment just before it
    # (a held breath counts for a lot) and that comes after a busy three seconds (the build)
    span = int(3 * RATE)
    total = np.cumsum(np.concatenate([[0], loud + 3 * np.sqrt(energy["kick"])]))
    mean = lambda a, b: (total[b] - total[a]) / max(1, b - a)  # noqa: E731
    best, drop = 0, None
    for i in range(int(0.2 * len(loud)), int(0.85 * len(loud))):
        after = mean(i, min(len(loud), i + int(4 * RATE)))
        breath = mean(max(0, i - int(0.6 * RATE)), max(1, i - int(0.1 * RATE)))
        before = mean(max(0, i - span), i)
        # a drop follows a build: a busy stretch, a dip, then the big section
        gain = after * (after - breath) * (1 + min(1.0, before / (after + 1e-9)))
        if gain > best:
            best, drop = gain, i
    kicks = np.array([t for t, _ in out["kick"]])
    strengths = {t: s for t, s in out["kick"]}
    drop_t = times[drop]
    near = kicks[np.abs(kicks - drop_t) < 0.6] if len(kicks) else []
    if len(near):  # land it on the hit itself: the strongest kick close by
        drop_t = max(near, key=lambda t: strengths[t] - abs(t - drop_t))

    # a true silence of half a second or more that the music comes back from loudly beats all that:
    # the drop is the first strong low hit after it
    top = np.percentile(loud, 95)
    hush = running(loud, 0.2, np.mean) < 0.08 * top
    start, held = None, []
    for i in range(int(0.2 * len(loud)), int(0.85 * len(loud))):
        if hush[i] and start is None:
            start = i
        elif not hush[i] and start is not None:
            back = loud[i:i + int(4 * RATE)].mean() / top
            if i - start >= 0.5 * RATE and back >= 0.4:
                held.append((back, start, i))
            start = None
    if held:
        _, start, end = max(held)
        after = [t for t in kicks if times[end] - 0.3 <= t < times[end] + 1.5 and strengths[t] >= 0.5]
        drop_t = after[0] if after else times[end]
        out["silence"] = round(float(times[start]), 3)
    out["drop"] = round(float(drop_t), 3)

    # silence before the drop: the last stretch quieter than a quarter of what follows it
    i = int(np.searchsorted(times, drop_t))
    level = loud[i:i + span].mean()
    j = i - 3
    while j > 0 and loud[j] < 0.25 * level:
        j -= 1
    if not held:
        out["silence"] = round(float(times[j + 1]), 3) if i - j > 0.15 * RATE else None

    # where a steady beat first arrives: at least four kicks in the next four seconds
    out["beat"] = next((float(t) for t in kicks if ((kicks >= t) & (kicks < t + 4)).sum() >= 4), None)

    # where it falls away after the drop: two seconds running at under 40% of the drop's level
    smooth = running(loud, 2.0, np.mean)
    after = np.nonzero((times > drop_t + 6) & (smooth < 0.4 * level))[0]
    out["fall"] = round(float(times[after[0]]), 3) if len(after) else None
    out["loud"] = [round(float(v), 4) for v in np.interp(np.arange(0, duration, 0.25), times, smooth / (smooth.max() + 1e-9))]
    # the level moment by moment (a third of a second of smoothing), for anything that should move with the music
    quick = running(loud, 0.3, np.mean)
    out["level"] = [round(float(v), 4) for v in np.clip(np.interp(np.arange(0, duration, 0.25), times,
                                                                  quick / (np.percentile(quick, 95) + 1e-9)), 0, 1)]
    out["sections"] = sections(out, times, loud, energy, mag, freqs)
    return out


def sections(out, times, loud, energy, mag, freqs, shortest=3.0):
    """Cut the track where its character changes: [{start, end, energy 0..1, density, label}].

    Four things are followed twice a second - loudness, low-end weight, brightness and how many
    hits there are - and a boundary goes wherever the four seconds after a moment differ most from
    the four seconds before it. Labels: silence, intro, quiet, rise, build, drop, loud, fall, outro.
    """
    step, duration = 0.5, out["duration"]
    grid = np.arange(0, duration, step)
    pick = lambda values: np.array([values[(times >= t) & (times < t + step)].mean() if  # noqa: E731
                                    ((times >= t) & (times < t + step)).any() else 0.0 for t in grid])
    level = pick(loud)
    level = level / (np.percentile(level, 95) + 1e-9)
    low = pick(np.sqrt(energy["kick"]))
    low = low / (low.max() + 1e-9)
    bright = pick((mag * freqs).sum(1) / (mag.sum(1) + 1e-9)) / 8000
    every = np.array(sorted(t for key in ("kick", "snare", "hat") for t, _ in out[key]))
    busy = np.array([((every >= t) & (every < t + step)).sum() for t in grid]) / 8.0
    feats = np.stack([1.6 * np.sqrt(level), low, bright * (level > 0.05), np.minimum(busy, 1.0)], 1)
    span = int(4 / step)
    novelty = np.zeros(len(grid))
    for i in range(2, len(grid) - 2):
        before, after = feats[max(0, i - span):i], feats[i:i + span]
        novelty[i] = np.abs(after.mean(0) - before.mean(0)).sum()
    cuts = [0.0]
    for i in np.argsort(-novelty):
        t = float(grid[i])
        if novelty[i] < 0.45 or t < shortest or t > duration - shortest:
            continue
        if all(abs(t - c) >= shortest for c in cuts):
            cuts.append(t)
    marks = [out["drop"]] + ([out["silence"]] if out.get("silence") else [])
    cuts = sorted(c for c in cuts if all(abs(c - m) >= 1.5 for m in marks)) + marks   # the listener's own marks win
    kicks = np.array([t for t, v in out["kick"] if v >= 0.5])
    snapped = []
    for c in sorted(cuts):                                # land a cut on a strong low hit when one is close
        near = kicks[np.abs(kicks - c) < 0.3] if len(kicks) and c not in marks and c > 0 else []
        snapped.append(float(near[np.abs(near - c).argmin()]) if len(near) else c)
    snapped = sorted(set(round(c, 3) for c in snapped)) + [round(duration, 3)]
    result = []
    for begin, end in zip(snapped[:-1], snapped[1:]):
        inside = (grid >= begin - 0.25) & (grid < end - 0.25)
        if not inside.any():
            continue
        e = float(np.clip(level[inside].mean(), 0, 1))
        half = max(1, inside.sum() // 2)
        slope = float(level[inside][-half:].mean() - level[inside][:half].mean())
        density = float(((every >= begin) & (every < end)).sum() / (end - begin))
        result.append(dict(start=round(begin, 3), end=round(end, 3), energy=round(e, 3), slope=round(slope, 3),
                           density=round(density, 2)))
    top = max(r["energy"] for r in result)
    for i, r in enumerate(result):
        e = r["energy"] / (top + 1e-9)
        if e < 0.1:
            label = "silence"
        elif abs(r["start"] - out["drop"]) < 0.01:
            label = "drop"
        elif i == 0 and e < 0.6:
            label = "intro"
        elif i == len(result) - 1 and (e < 0.5 or r["slope"] < -0.2):
            label = "outro"
        elif r["end"] <= out["drop"] and r["slope"] > 0.15:
            label = "build"
        elif r["slope"] > 0.2:
            label = "rise"
        elif r["slope"] < -0.25:
            label = "fall"
        else:
            label = "loud" if e >= 0.6 else "quiet"
        r["label"] = label
    return result


def heard(path, fresh=False):
    """``analyse(path)``, saved beside the track and reused until the track changes. Hand edits are kept."""
    path = Path(path)
    saved = path.with_name(path.stem + ".heard.json")
    mark = hashlib.sha1(path.read_bytes()).hexdigest()
    if saved.exists() and not fresh:
        data = json.loads(saved.read_text())
        if data.get("track_hash") == mark:
            edited = data.get("heard") != data.get("as_heard")
            if data.get("listener") == LISTENER or edited:
                if edited and data.get("listener") != LISTENER:
                    print(f"note   {saved.name} has hand edits from an older listener; they are kept. "
                          "Delete the file to listen again.")
                return copy.deepcopy(data["heard"])
    result = json.loads(json.dumps(analyse(path)))       # as it will be read back
    saved.write_text(json.dumps(dict(track=path.name, track_hash=mark, listener=LISTENER,
                                     _about="Edit 'heard' to correct what the listener got wrong; 'as_heard' is its "
                                            "own answer, kept so edits can be told apart.",
                                     heard=result, as_heard=result), indent=1))
    return copy.deepcopy(result)


if __name__ == "__main__":
    result = heard(sys.argv[1], fresh="--fresh" in sys.argv)
    for key in ("duration", "bpm", "beat", "silence", "drop", "fall"):
        print(f"{key:>9}: {result[key]}")
    for key in BANDS:
        print(f"{key:>9}: {len(result[key])} hits")
    for i, part in enumerate(result["sections"]):
        print(f"  section {i}: {part['start']:6.2f} - {part['end']:6.2f}  {part['label']:<8} energy {part['energy']:.2f}  "
              f"{part['density']:.1f} hits/s")
