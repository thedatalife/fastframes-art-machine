"""The composition file: what an agent writes, what the page edits, and the only thing a film is made from.

    uv run art-machine check NAME        # fill in what is left out, name every problem, print the timeline

``compositions/NAME.json`` holds a piece of music and the mask drawn from the same events, section by section,
with the words the model reads for each section. ``tidy`` accepts a short form (drum patterns as text, notes as
triples, gestures with only the settings that matter) and writes the full form the page uses. ``check`` returns
errors (the piece cannot be made) and notes (it can, but something we measured says it will not read well).

The tables of what exists (gestures, shapes, kits, instruments, themes) are the page engine's own, copied into
``tables.json`` by ``tools/make_tables.mjs``.
"""
import copy
import hashlib
import json
import re

from . import paths

T = json.loads((paths.PACKAGE / "tables.json").read_text())
VOICES, DRUMS, NOTES = T["VOICES"], T["DRUMS"], T["NOTES"]
NAME = re.compile(r"^[a-z0-9_]{1,40}$")
TOP = {"name", "title", "about", "pattern", "theme", "bpm", "steps", "key", "kit", "arrangement", "soft", "blend", "tail",
       "lead", "bed", "levels", "worlds", "sections", "opening"}
SECTION = {"name", "bars", "patternBars", "level", "band", "tones", "ground", "world", "colours", "moment", "blend", "patterns",
           "mask", "born", "life", "invert", "riser", "impact"}
DEFAULTS = dict(steps=16, key=33, kit="orchestra", soft=14, blend=1.0, tail=3, lead=0.0625, bed=None, levels={})


def path(name):
    return paths.COMPS / f"{name}.json"


def load(name):
    file = path(name)
    if not file.exists():
        raise SystemExit(f"There is no composition called {name} in {paths.COMPS}.")
    try:
        return json.loads(file.read_text())
    except json.JSONDecodeError as error:
        raise SystemExit(f"{file} is not valid JSON: {error}")


def fingerprint(name):
    """A mark of the composition's content, whatever its spacing or key order: an export belongs to one mark."""
    return hashlib.sha1(json.dumps(load(name), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def colour(value):
    """``[r, g, b]`` from a list or from ``#rrggbb``."""
    if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return [int(value[i:i + 2], 16) for i in (1, 3, 5)]
    return value


def tidy(comp):
    """The full form of a composition written in the short form. Nothing that is already there is changed."""
    comp = copy.deepcopy(comp)
    for key, value in DEFAULTS.items():
        comp.setdefault(key, copy.deepcopy(value))
    comp.setdefault("title", str(comp.get("name", "")).replace("_", " ").title())
    theme = T["THEMES"].get(comp.get("theme") or "")
    if not comp.get("worlds"):
        comp["worlds"] = [dict(name="scene", text="", action="")]
    for world in comp["worlds"]:
        world.setdefault("text", "")
        world.setdefault("action", "")
    steps = comp["steps"] if isinstance(comp["steps"], int) else 16
    for s in comp.get("sections") or []:
        if not isinstance(s, dict):
            continue
        s.setdefault("patternBars", 1)
        if theme:                                             # a theme gives the dark ground and the three shape colours
            s.setdefault("ground", list(theme["ground"]))
            s.setdefault("band", list(theme["tones"][0]))
            s.setdefault("tones", [list(theme["tones"][1]), list(theme["tones"][2])])
            s.setdefault("colours", ", ".join(theme["words"]))
        for key in ("ground", "band"):
            if key in s:
                s[key] = colour(s[key])
        if isinstance(s.get("tones"), list):
            s["tones"] = [colour(c) for c in s["tones"]]
        s.setdefault("world", comp["worlds"][0]["name"])
        s.setdefault("moment", "")
        s.setdefault("blend", 2)
        patterns = s.setdefault("patterns", {}) if isinstance(s.get("patterns", {}), dict) else {}
        loop = (s["patternBars"] if isinstance(s["patternBars"], int) else 1) * steps
        for voice in DRUMS:                                   # "x...o..." -> 1 for x, 0.55 for o, 0 for the rest
            row = patterns.get(voice) or []
            if isinstance(row, str):
                row = [1 if c == "x" else 0.55 if c == "o" else 0 for c in row.replace(" ", "").replace("|", "")]
            if isinstance(row, list):
                patterns[voice] = (list(row) + [0] * loop)[:max(loop, len(row))]
        for voice in NOTES:                                   # [step, pitch, len] -> {step, pitch, len}
            row = patterns.get(voice) or []
            if isinstance(row, list):
                patterns[voice] = [dict(step=n[0], pitch=n[1], len=n[2]) if isinstance(n, (list, tuple)) and len(n) == 3 else n for n in row]
        mask = s.setdefault("mask", {}) if isinstance(s.get("mask", {}), dict) else {}
        for voice in VOICES:
            given = mask.get(voice) or {}
            if isinstance(given, str):
                given = dict(type=given)
            if isinstance(given, dict):
                mask[voice] = {**T["GESTURE_DEFAULTS"], **given}
    return comp


def events(comp):
    """Where each section falls and how many hits it has: the same arithmetic as the page's ``events``."""
    step, bar, at, out = 60 / comp["bpm"] / 4, comp.get("steps") or 16, 0.0, []
    for s in comp["sections"]:
        count, loop = s["bars"] * bar, (s.get("patternBars") or 1) * bar
        hits = {v: sum(1 for k in range(count) if (s["patterns"].get(v) or [0] * loop)[k % loop] > 0) for v in DRUMS}
        for v in NOTES:
            hits[v] = sum(1 for c in range(-(-count // loop)) for n in s["patterns"].get(v) or [] if n["step"] < loop and c * loop + n["step"] < count)
        out.append(dict(name=s["name"], start=at, end=at + count * step, hits=hits))
        at += count * step
    return out, at, at + comp.get("tail", 3)


def prompt(comp, index):
    """The words the model reads for a section, as the page builds them."""
    s = comp["sections"][index]
    world = next((w for w in comp["worlds"] if w["name"] == s.get("world")), comp["worlds"][0])
    return f"{world['text']} {s['moment'].strip() or world['action']}".replace("{colours}", s.get("colours", "")).strip()


def check(comp, name=None):
    """``(errors, notes)`` for a composition in the full form."""
    errors, notes = [], []
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)                  # noqa: E731
    is_colour = lambda v: isinstance(v, list) and len(v) == 3 and all(number(c) and 0 <= c <= 255 for c in v)   # noqa: E731

    if not isinstance(comp, dict):
        return ["the file must hold one object"], []
    for key in sorted(set(comp) - TOP):
        notes.append(f"'{key}' is not a known key and is ignored")
    if not NAME.match(str(comp.get("name", ""))):
        errors.append("name: lower-case letters, digits and _ only, up to 40")
    elif name and comp["name"] != name:
        errors.append(f"name: the file is {name}.json but says '{comp['name']}'")
    if not number(comp.get("bpm")) or not 30 <= comp["bpm"] <= 300:
        errors.append("bpm: a number from 30 to 300")
    elif abs(240 / comp["bpm"] - round(240 / comp["bpm"])) > 1e-6:
        near = sorted((240 / k for k in range(1, 9)), key=lambda b: abs(b - comp["bpm"]))[0]
        notes.append(f"bpm {comp['bpm']}: a beat is not a whole number of quarter-seconds, so hits fall between the model's "
                     f"frames. Tempos that fit: 240, 120, 80, 60, 48, 40 (nearest: {near:g})")
    if not isinstance(comp.get("steps"), int) or not 4 <= comp["steps"] <= 32:
        errors.append("steps: sixteenth notes in a bar, a whole number from 4 to 32 (16 is 4/4)")
    if comp.get("kit") not in T["KITS"]:
        errors.append(f"kit: one of {', '.join(T['KITS'])}")
    if comp.get("theme") and comp["theme"] not in T["THEMES"]:
        errors.append(f"theme: one of {', '.join(T['THEMES'])} (or leave it out and give each section its colours)")
    for voice, choice in (comp.get("arrangement") or {}).items():
        if voice not in T["ARRANGE"]:
            errors.append(f"arrangement.{voice}: the voices are {', '.join(VOICES)}")
        elif choice not in T["ARRANGE"][voice]:
            errors.append(f"arrangement.{voice}: '{choice}' is not one of {', '.join(T['ARRANGE'][voice])}")
    if comp.get("arrangement") and comp.get("kit") != "orchestra":
        notes.append("arrangement is only used by the orchestra kit")
    for key in sorted(set(comp.get("levels") or {}) - set(T["LEVELS"])):
        errors.append(f"levels.{key}: the levels are {', '.join(T['LEVELS'])}")
    for key, low, high in (("soft", 0, 60), ("blend", 0, 10), ("tail", 0, 20), ("lead", 0, 0.5)):
        if not number(comp.get(key)) or not low <= comp[key] <= high:
            errors.append(f"{key}: a number from {low} to {high}")
    if comp.get("bed") and not (paths.TRACKS / str(comp["bed"])).exists():
        errors.append(f"bed: there is no {comp['bed']} in {paths.TRACKS}")
    worlds = [w.get("name") for w in comp.get("worlds") or [] if isinstance(w, dict)]
    sections = comp.get("sections")
    if not isinstance(sections, list) or not sections:
        return errors + ["sections: a list with at least one section"], notes
    if errors:
        return errors, notes

    seen, loop_of = set(), {}
    for i, s in enumerate(sections):
        at = f"sections[{i}]" + (f" ({s['name']})" if isinstance(s, dict) and s.get("name") else "")
        if not isinstance(s, dict):
            errors.append(f"{at}: must be an object")
            continue
        for key in sorted(set(s) - SECTION):
            notes.append(f"{at}: '{key}' is not a known key and is ignored")
        if not isinstance(s.get("name"), str) or not s["name"].strip():
            errors.append(f"{at}: needs a name")
        elif s["name"] in seen:
            errors.append(f"{at}: two sections are called '{s['name']}'; the measurements are kept by name")
        seen.add(s.get("name"))
        for key in ("bars", "patternBars"):
            if not isinstance(s.get(key), int) or s[key] < 1:
                errors.append(f"{at}.{key}: a whole number, 1 or more")
        if not all(isinstance(s.get(k), int) and s[k] >= 1 for k in ("bars", "patternBars")):
            continue
        loop = loop_of[i] = s["patternBars"] * comp["steps"]
        for key in ("ground", "band"):
            if not is_colour(s.get(key)):
                errors.append(f"{at}.{key}: a colour, [r, g, b] with each from 0 to 255 (or name a theme for the piece)")
        if "tones" in s and not (isinstance(s["tones"], list) and len(s["tones"]) <= 2 and all(is_colour(c) for c in s["tones"])):
            errors.append(f"{at}.tones: up to two more colours, each [r, g, b]")
        if is_colour(s.get("ground")) and max(s["ground"]) > 60:
            notes.append(f"{at}.ground: a ground this bright leaves little contrast; the films that worked had a ground near black")
        if s.get("world") not in worlds:
            errors.append(f"{at}.world: '{s.get('world')}' is not one of the worlds ({', '.join(map(str, worlds))})")
        for key in ("moment", "colours"):
            if key in s and not isinstance(s[key], str):
                errors.append(f"{at}.{key}: text")
        patterns = s.get("patterns") if isinstance(s.get("patterns"), dict) else {}
        for voice in DRUMS:
            row = patterns.get(voice)
            if not (isinstance(row, list) and all(number(v) and 0 <= v <= 1 for v in row)):
                errors.append(f"{at}.patterns.{voice}: a list of strengths from 0 to 1, or text such as 'x...o...'")
            elif len(row) != loop:
                errors.append(f"{at}.patterns.{voice}: {len(row)} steps, but {s['patternBars']} bar(s) of {comp['steps']} is {loop}")
        for voice in NOTES:
            row = patterns.get(voice)
            if not (isinstance(row, list) and all(isinstance(n, dict) and all(number(n.get(k)) for k in ("step", "pitch", "len")) for n in row)):
                errors.append(f"{at}.patterns.{voice}: a list of notes, each [step, pitch, len] or {{step, pitch, len}}")
                continue
            for n in row:
                if not 0 <= n["step"] < loop:
                    errors.append(f"{at}.patterns.{voice}: a note starts on step {n['step']}, outside the {loop} steps of the pattern")
                if not 0 <= n["pitch"] <= 12:
                    notes.append(f"{at}.patterns.{voice}: pitch {n['pitch']} is outside 0 to 12 (semitones above the key); it plays, "
                                 "but the page's note grid cannot show it")
        mask = s.get("mask") if isinstance(s.get("mask"), dict) else {}
        bodies = 0
        for voice in VOICES:
            g = mask.get(voice)
            if not isinstance(g, dict):
                errors.append(f"{at}.mask.{voice}: a gesture, such as {{\"type\": \"none\"}}")
                continue
            if g.get("type") not in T["GESTURES"]:
                errors.append(f"{at}.mask.{voice}.type: '{g.get('type')}' is not one of {', '.join(T['GESTURES'])}")
                continue
            if g["type"] == "none":
                continue
            if g.get("shape") not in T["SHAPES"]:
                errors.append(f"{at}.mask.{voice}.shape: one of {', '.join(T['SHAPES'])}")
            if g.get("tone", 0) not in (0, 1, 2):
                errors.append(f"{at}.mask.{voice}.tone: 0, 1 or 2 (which of the section's colours the gesture draws in)")
            elif g.get("tone", 0) > len(s.get("tones") or []):
                errors.append(f"{at}.mask.{voice}.tone: colour {g['tone'] + 1} is asked for, but the section has {1 + len(s.get('tones') or [])}")
            uses = T["GESTURES"][g["type"]]["uses"]
            for key in uses:
                if key in T["RANGES"]:
                    low, high = T["RANGES"][key][:2]
                    if not number(g.get(key)):
                        errors.append(f"{at}.mask.{voice}.{key}: a number from {low} to {high}")
                    elif not low <= g[key] <= high and not (key == "spread" and g[key] == 0):
                        notes.append(f"{at}.mask.{voice}.{key}: {g[key]} is outside the page's range, {low} to {high}")
            hits = patterns.get(voice) or []
            if not any((n if number(n) else 1) for n in hits):
                notes.append(f"{at}.mask.{voice}: the gesture '{g['type']}' follows the {voice}, which plays nothing in this section")
            if g["type"] in ("masses", "chase", "flock", "cells", "spiral") and number(g.get("count")):
                bodies += g["count"] if g["type"] != "chase" else max(1, g.get("start") or 1)
                if number(g.get("size")) and g["size"] < 0.2:
                    notes.append(f"{at}.mask.{voice}: bodies of size {g['size']} are small; the model reads masses of about 0.3 heights and larger")
        if bodies > 8:
            notes.append(f"{at}: about {bodies:g} bodies; the model holds up to about 8 as separate things")
        if "born" in s and not (number(s["born"]) and s["born"] >= 0):
            errors.append(f"{at}.born: seconds of empty frame before the mask appears, 0 or more")
        if "life" in s and not (isinstance(s["life"], list) and len(s["life"]) == 2 and all(number(v) and 0 < v <= 4 for v in s["life"])):
            errors.append(f"{at}.life: [scale at the section's start, scale at its end], such as [0.45, 0.9]")
    if errors:
        return errors, notes

    parts, music, total = events(comp)
    for i, (s, part) in enumerate(zip(sections, parts)):
        at = f"sections[{i}] ({s['name']})"
        if part["end"] - part["start"] < 1:
            errors.append(f"{at}: {part['end'] - part['start']:.2f} s long; a section must be at least a second")
        if s.get("born", 0) >= part["end"] - part["start"]:
            errors.append(f"{at}.born: {s['born']} s is the whole section")
        if not prompt(comp, i):
            errors.append(f"{at}: no words. Give the section a 'moment', or its world a 'text'")
        elif len(prompt(comp, i).split()) < 12:
            notes.append(f"{at}: the words are short ({len(prompt(comp, i).split())}); the model follows a full description best: "
                         "time and place, subject, framing, what happens first and then, the look")
        if not any(g.get("type") != "none" for g in s["mask"].values()) and i:
            notes.append(f"{at}: no gesture, so the mask is an empty ground here")
    first = sections[0]
    if any(g.get("type") != "none" for g in first["mask"].values()) and not first.get("born"):
        notes.append("the first section draws from the first frame; the opening subject is the one the model most often replaces. "
                     "A dark opening section, or 'born' on the first, gives it time")
    if total > 90:
        notes.append(f"{total:.0f} s is long: a render takes several minutes for each 30 s")
    return errors, notes


def describe(comp):
    """The timeline as text: when each section is, what plays, what draws, and the words."""
    parts, music, total = events(comp)
    lines = [f"{comp['title']} ({comp['name']}): {comp['bpm']} bpm, {music:.1f} s of music, {total:.1f} s with the tail, "
             f"{int(total * 4)} latent frames, kit {comp['kit']}"]
    for i, (s, part) in enumerate(zip(comp["sections"], parts)):
        draws = ", ".join(f"{v}:{g['type']}" + (f"/colour {g.get('tone', 0) + 1}" if g.get("tone") else "")
                          for v, g in s["mask"].items() if g.get("type") != "none") or "nothing"
        plays = " ".join(f"{v} {n}" for v, n in part["hits"].items() if n) or "silence"
        lines.append(f"  {part['start']:6.2f} - {part['end']:6.2f} s  {s['name']:<16} plays: {plays:<34} draws: {draws}")
        lines.append(f"      words: {prompt(comp, i)}")
    return "\n".join(lines)


def report(name, write=True):
    """Tidy, check and describe ``compositions/NAME.json``; exit if it cannot be made. Returns the composition."""
    comp = tidy(load(name))
    errors, notes = check(comp, name)
    for line in notes:
        print(f"note   {line}")
    if errors:
        for line in errors:
            print(f"error  {line}")
        raise SystemExit(f"{path(name)}: {len(errors)} problem{'s' if len(errors) != 1 else ''}. Nothing was written.")
    if write and comp != load(name):
        path(name).write_text(json.dumps(comp, indent=1))
        print(f"note   the short form was written out in full to {path(name)}")
    print(describe(comp))
    return comp
