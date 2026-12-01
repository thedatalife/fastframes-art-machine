"""Collect recorded instruments for the orchestra kit from the sound library GarageBand installs on this Mac.

    uv run art-machine samples        # writes samples/*.mp3, *.wav and manifest.json in the workspace

Strings, horns, trombones, tuba, plucked bass and glockenspiel are single notes; the drums are single hits cut out
of the library's drum files (the low toms stand in for timpani, which the library does not have).

The recordings are Apple's. They are read from your own installed copy and stay in your workspace, which git
ignores: they are licensed to you for making your own music with, not for passing on as files. Nothing here
downloads or redistributes them. Without them the orchestra kit plays synthesized stand-ins.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from . import paths

LIB = Path("/Library/Application Support/GarageBand/Instrument Library/Sampler/Sampler Files")
KIT = Path("/Library/Application Support/Logic/EXS Factory Samples/Drum Kit Designer Consolidated")
NAMES = dict(zip(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"], range(12)))
NEEDS = {                             # what each instrument is read from; all of them must be there
    "strings": LIB / "String Ensemble",
    "horns": LIB / "French Horns/French Horns_nA_sus_f",
    "horns_short": LIB / "French Horns/French Horns_stac_f1",
    "trombones": LIB / "Trombones/Trombones_nA_sus_ff",
    "tuba_short": LIB / "Tuba Solo/Tuba_stac_ff1",
    "pluck": LIB / "Upright Jazz Bass",
    "glock": LIB / "Glockenspiel/Glockenspiel_Pla_mf1",
    "low_drum": KIT / "Drum Kit Designer/Stereo/SoCal Kit Toms_consolidated.caf",
    "bass_drum": KIT / "Drum Kit Designer/Stereo/SoCal Kit Kick_consolidated.caf",
    "snare": KIT / "Drum Kit Designer/Stereo/SoCal Kit Snare_consolidated.caf",
    "sticks": KIT / "Drum Kit Designer Sticks/AP v1 Sticks_consolidated.caf",
    "shaker": KIT / "Drum Kit Designer Shaker/AP v1 Shaker_consolidated.caf",
    "tambourine": KIT / "Drum Kit Designer Tambourine/AP v1 Tambourine_consolidated.caf",
}


def missing():
    """The instruments whose recordings are not on this Mac, with where they were looked for."""
    return {key: source for key, source in NEEDS.items() if not source.exists()}


def ready():
    """Whether the workspace already has a complete set."""
    manifest = paths.SAMPLES / "manifest.json"
    if not manifest.exists():
        return False
    data = json.loads(manifest.read_text())
    return set(data) >= set(NEEDS) and all((paths.SAMPLES / item["file"]).exists() for items in data.values() for item in items)


def midi(text):
    name, octave = re.search(r"([A-G]#?)(-?\d)(?: M)?$", text).groups()
    return 12 * (int(octave) + 2) + NAMES[name]                   # the library counts C3 as middle C (note 60)


def save(source, target, seconds=None, start=0.0):
    extra = (["-ss", f"{start:.4f}"] if start else []) + (["-t", f"{seconds:.3f}"] if seconds else [])
    subprocess.run(["ffmpeg", "-v", "error", "-y", *extra, "-i", str(source), "-ac", "1", "-ar", "44100",
                    *(["-c:a", "pcm_s16le"] if target.endswith(".wav") else ["-c:a", "libmp3lame", "-q:a", "3"]),
                    str(paths.SAMPLES / target)], check=True)


def notes(folder, pattern, tag, seconds):
    found = []
    for file in sorted(folder.glob(pattern)):
        note = midi(file.stem)
        save(file, f"{tag}_{note}.mp3", seconds)
        found.append(dict(midi=note, file=f"{tag}_{note}.mp3"))
    return found


def true_notes(files, tag, seconds, name_of=lambda f: f.stem):
    """Notes whose file names count C4 as middle C (measured: the glockenspiel and the plucked bass do)."""
    found = {}
    for file in sorted(files):
        letter, octave = re.search(r"([A-G]#?)(-?\d)", name_of(file)).groups()
        note = 12 * (int(octave) + 1) + NAMES[letter]
        if note not in found:                                  # one take of each note
            save(file, f"{tag}_{note}.mp3", seconds)
            found[note] = dict(midi=note, file=f"{tag}_{note}.mp3")
    return [found[k] for k in sorted(found)]


def hits(file, tag, count, lowest=False):
    """The clearest single hits in one of the library's drum files: the loudest, or the lowest in pitch."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(file), "-ac", "1", "-ar", "44100", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype="float32")
    level = np.sqrt(np.convolve(x ** 2, np.ones(441) / 441, "same"))
    loud = level > 0.02 * level.max()
    edges = np.flatnonzero(np.diff(loud.astype(int)))
    starts = [a for a, b in zip(edges[::2], edges[1::2]) if b - a > 2205]
    pieces = []
    for a in starts:
        end = min(len(x), a + int(44100 * 2.0))
        later = [s for s in starts if s > a + 4410]
        if later:
            end = min(end, later[0] - 441)
        part = x[max(0, a - 220):end]
        spec = np.abs(np.fft.rfft(part[:22050] * np.hanning(min(len(part), 22050)), 22050))
        centre = float((np.arange(len(spec)) * 2 * spec).sum() / (spec.sum() + 1e-9))
        pieces.append((centre, float(np.abs(part).max()), a, end))
    pieces = [p for p in pieces if p[1] > 0.5 * max(q[1] for q in pieces)]            # the hard hits
    pieces.sort(key=(lambda p: p[0]) if lowest else (lambda p: -p[1]))
    found = []
    for i, (centre, peak, a, end) in enumerate(pieces[:count]):
        name = f"{tag}_{i}.wav"                              # drum hits are kept uncompressed: an mp3 would pad the attack
        save(file, name, (end - a) / 44100 + 0.005, max(0, a - 220) / 44100)
        found.append(dict(file=name, centre=round(centre)))
    return found


def collect():
    """Write the whole set, or nothing: the page plays the recordings only when every instrument is there."""
    gone = missing()
    if gone:
        lines = "\n".join(f"  {key:<12} {source}" for key, source in gone.items())
        raise SystemExit("These recordings are not on this Mac, so the orchestra kit will play its synthesized stand-ins:\n"
                         f"{lines}\nInstall GarageBand from the App Store, open it once, and download its sound library "
                         "(GarageBand > Sound Library > Download All Available Sounds). Then run this again.")
    if paths.SAMPLES.exists():
        shutil.rmtree(paths.SAMPLES)
    paths.SAMPLES.mkdir(parents=True)
    manifest = dict(
        strings=notes(NEEDS["strings"], "??f*.wav", "strings", 7.0),
        horns=notes(NEEDS["horns"], "*.wav", "horns", 6.0),
        horns_short=notes(NEEDS["horns_short"], "*.wav", "horns_short", 1.5),
        trombones=notes(NEEDS["trombones"], "*.wav", "trombones", 6.0),
        tuba_short=notes(NEEDS["tuba_short"], "*.wav", "tuba_short", 1.5),
        low_drum=hits(NEEDS["low_drum"], "low_drum", 4, lowest=True),
        bass_drum=hits(NEEDS["bass_drum"], "bass_drum", 3),
        snare=hits(NEEDS["snare"], "snare", 4),
        sticks=hits(NEEDS["sticks"], "sticks", 4),
        pluck=true_notes([f for f in NEEDS["pluck"].iterdir() if f.name.startswith("KBLON")], "pluck", 3.5,
                         name_of=lambda f: re.sub(r"^KBLONS\d", "", f.name)),
        glock=true_notes(NEEDS["glock"].glob("*.wav"), "glock", 5.0, name_of=lambda f: f.stem.split("_")[-1]),
        shaker=hits(NEEDS["shaker"], "shaker", 4),
        tambourine=hits(NEEDS["tambourine"], "tambourine", 4),
    )
    empty = [key for key, items in manifest.items() if not items]
    if empty:
        shutil.rmtree(paths.SAMPLES)
        raise SystemExit(f"No recordings were found for: {', '.join(empty)}. The sound library on this Mac is laid out "
                         "differently from the one this was written for; the orchestra kit will play its synthesized stand-ins.")
    (paths.SAMPLES / "manifest.json").write_text(json.dumps(manifest, indent=1))
    for key, items in manifest.items():
        print(f"{key:<12} {len(items):>3}  " + (f"notes {min(i['midi'] for i in items)} to {max(i['midi'] for i in items)}"
                                                 if "midi" in items[0] else f"centres {[i['centre'] for i in items]} Hz"))
    print(f"{sum(f.stat().st_size for f in paths.SAMPLES.glob('*.*')) // 1024} KB in {paths.SAMPLES}")
