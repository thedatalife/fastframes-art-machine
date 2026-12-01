"""The shape of a score: which keys exist where, checked before anything is loaded or rendered.

    uv run python -m artmachine.config scores/NAME.json    # check one score

A misspelt key used to be ignored in silence. ``check`` returns every problem it finds, each naming where
it is and what was expected; ``references`` gives the one table of everything a score can paint with.
"""
import difflib
import json
import re
import sys
from pathlib import Path

from . import paths

NUMBER, TEXT, FLAG, ANY = "number", "text", "flag", "any"
TIME = "time"            # seconds, or drop / silence / section 3 / loud 2, with +1.5 or -2
NAME = "reference"       # a name from references (or brushes), or a snapshot kept by a cue
FOLD = "fold"
ACTIONS = "actions"

TOP = dict(track=TEXT, length=NUMBER, tail=NUMBER, seed=NUMBER, ground=TEXT, brushes="brushes", references="references",
           hits="hits", scenes="scenes", cues="cues", define=ANY, vary="vary", title=TEXT, about=TEXT)
SCENE = dict(name=TEXT, at=TIME, text=TEXT, morph=NUMBER, cut=FLAG, paint="strokes", hits="hits", clock="rate",
             push=NUMBER, under=TEXT, depth=NUMBER, hold=FLAG, pulse="timer", beside="beside", walk="walk")
STROKE = dict(brush=NAME, way=("pull", "stain", "memory", "seed", "words"), weight=NUMBER, form=(True, False, "light", "dark"),
              spin=NUMBER, turn=NUMBER, size=NUMBER, grow=NUMBER, drift="pair", to=NUMBER, fade=NUMBER, every=NUMBER,
              follow=("loud",), soften=NUMBER, wander=NUMBER, digest="digest", steps=ANY, text=TEXT)
STROKE["from"] = NUMBER
STROKE["into"] = NAME     # morph: the stroke moves from its brush to this reference over its length
BESIDE = dict(text=TEXT, at=NUMBER, to=NUMBER, angle=NUMBER, angle_to=NUMBER, sway=NUMBER, period=NUMBER, soft=NUMBER,
              wobble=NUMBER)
BESIDE["from"] = NUMBER
FOLDS = dict(mirror=("x", "y", "both"), kaleido=NUMBER, zoom=NUMBER, rotate=NUMBER, dx=NUMBER, dy=NUMBER)
EVERY = dict(do=TEXT, over=NUMBER, gap=NUMBER, amount=NUMBER)      # every action takes these
PULSE = dict(form=(True, False, "light", "dark"), full=("light", "dark"), steady=NUMBER, inside=FLAG, brush=NAME, deck="names", hold=NUMBER, seeds="seeds", seed="seeds", fold=FOLD, step=NUMBER, weight=NUMBER,
             digest="digest", soften=NUMBER, wander=NUMBER, text=TEXT, side=("main", "beside"), turn=NUMBER, size=NUMBER,
             strength=NUMBER)
PAINT = dict(colour="colour", colours="colours", frames=NUMBER, centre="pair", width=NUMBER, weight=NUMBER, stay=NUMBER)
ACTION = dict(
    zoom={}, flash={}, split={}, shimmer={},
    lurch=dict(rate=NUMBER),
    clock={"rate": NUMBER, "for": NUMBER},
    hold={},
    memory=dict(brush=NAME, weight=NUMBER, soften=NUMBER, wander=NUMBER, digest="digest", turn=NUMBER, step=NUMBER,
                size=NUMBER),
    keep=dict(name=TEXT),
    pulse=PULSE,
    material={"text": TEXT, "for": NUMBER, "depth": NUMBER},
    ring=dict(PAINT, **{"from": NUMBER}, speed=NUMBER, fade=NUMBER, outline="outline", outlines="outlines", per=NUMBER,
              turn=NUMBER, spin=NUMBER), band=dict(PAINT, angle=NUMBER),
    ripple=dict(frames=NUMBER, centre="pair", width=NUMBER, amount=NUMBER),
    wave=dict(frames=NUMBER, angle=NUMBER, wavelength=NUMBER, amount=NUMBER),
    stamp=dict(brush=NAME, through=("ring", "band", "form"), frames=NUMBER, centre="pair", width=NUMBER, angle=NUMBER,
               weight=NUMBER, turn=NUMBER, step=NUMBER, size=NUMBER),
)
NEEDS = dict(clock=["rate"], memory=["brush"], keep=["name"], material=["text"], stamp=["brush"])
TIMER = dict(PULSE, every=NUMBER, after=NUMBER, swell=NUMBER, fall=NUMBER, on=("low", "mid", "high"))
WALK = dict(seeds="seeds", drive=("music", "time"), weight="rate", digest="digest", power=NUMBER, hits=NUMBER, rest=NUMBER,
            every=NUMBER, text=TEXT, settle=NUMBER)
KINDS = ("image", "latent", "colour", "seed", "snapshot")
WHEN = re.compile(r"\s*([a-z]+)\s*(\d+)?\s*(?:([+-])\s*([\d.]+))?\s*")


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def rgb(value):
    """``[r, g, b]`` from a list or ``"#rrggbb"``; None if it is neither."""
    if isinstance(value, str) and re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
        return [int(value.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    if isinstance(value, (list, tuple)) and len(value) == 3 and all(is_number(v) and 0 <= v <= 255 for v in value):
        return [int(v) for v in value]
    return None


def locate(file, base=None):
    file = Path(file)
    if file.is_absolute():
        return file
    return base / file if base and (base / file).exists() else paths.WORK / file


def references(score, base=None):
    """Everything the score can paint with, by name: ``{name: {kind, ...}}``.

    ``references`` entries say their kind: ``{image: path}``, ``{latent: path}``, ``{colour: [r, g, b]}``,
    ``{seed: 9}`` (another draw of the scene's subject; ``text`` to name a different one) or
    ``{snapshot: 6.5}`` (a frame of this film, kept at that time). A bare path is an image or a latent.
    The older ``brushes`` block and ``keep`` cues are folded in.
    """
    out, problems = {}, []
    table = dict(score.get("brushes") or {})
    for name, entry in (score.get("references") or {}).items():
        if name in table:
            problems.append(f"references.{name}: also listed under brushes; keep one.")
        table[name] = entry
    for name, entry in table.items():
        where = f"references.{name}"
        if isinstance(entry, str):
            entry = {"latent" if entry.endswith(".pt") else "image": entry}
        if not isinstance(entry, dict):
            problems.append(f"{where}: expected a path or one of {', '.join(KINDS)}.")
            continue
        kinds = [k for k in KINDS if k in entry]
        extra = [k for k in entry if k not in KINDS and not (k == "text" and "seed" in entry)]
        if len(kinds) != 1 or extra:
            problems.append(f"{where}: give exactly one of {', '.join(KINDS)}"
                            + (f" (unknown: {', '.join(extra)})" if extra else "") + ".")
            continue
        kind, value = kinds[0], entry[kinds[0]]
        if kind in ("image", "latent"):
            file = locate(value, base)
            if not file.exists():
                problems.append(f"{where}: the file {value} does not exist.")
            out[name] = dict(kind=kind, file=str(file))
        elif kind == "colour":
            if rgb(value) is None:
                problems.append(f"{where}: a colour is [r, g, b] (0 to 255) or \"#rrggbb\".")
            out[name] = dict(kind=kind, rgb=rgb(value) or [0, 0, 0])
        elif kind == "seed":
            if not is_number(value):
                problems.append(f"{where}: a seed is a whole number.")
            out[name] = dict(kind=kind, seed=int(value) if is_number(value) else 0, text=entry.get("text"))
        else:
            out[name] = dict(kind=kind, at=value)
    for cue in score.get("cues") or []:              # snapshots kept by a cue
        if not isinstance(cue, dict):
            continue
        todo = cue.get("do")
        for action in todo if isinstance(todo, list) else [todo]:
            merged = {**cue, **(action if isinstance(action, dict) else {"do": action})}
            if merged.get("do") == "keep" and isinstance(merged.get("name"), str):
                out.setdefault(merged["name"], dict(kind="snapshot", at=cue.get("at")))
    return out, problems


def change(score, where, value):
    """Set one value inside a score. ``where`` is a dotted path: ``seed``, ``scenes.Return 1.paint.0.weight``,
    ``references.home.snapshot``. A list is entered by position or by the ``name`` of the item wanted."""
    parts, here = where.split("."), score
    for depth, part in enumerate(parts):
        last = depth == len(parts) - 1
        if isinstance(here, list):
            index = int(part) if part.lstrip("-").isdigit() else next(
                (i for i, item in enumerate(here) if isinstance(item, dict) and item.get("name") == part), None)
            if index is None or not -len(here) <= index < len(here):
                names = [item.get("name") for item in here if isinstance(item, dict) and item.get("name")]
                raise ValueError(f"'{where}': nothing called '{part}' at '{'.'.join(parts[:depth]) or 'the top'}'"
                                 + (f" (there: {', '.join(names)})" if names else f" (it has {len(here)} items)") + ".")
            if last:
                here[index] = value
            else:
                here = here[index]
        elif isinstance(here, dict):
            if last:
                here[part] = value
            elif part not in here:
                raise ValueError(f"'{where}': there is no '{part}' at '{'.'.join(parts[:depth]) or 'the top'}'.")
            else:
                here = here[part]
        else:
            raise ValueError(f"'{where}': '{'.'.join(parts[:depth])}' is a single value, not something to look inside.")
    return score


def variations(score):
    """The films a score asks for: ``[(name, score)]``. Without ``vary`` that is the score itself, unnamed.

    ``vary`` is a list of ``{name, set: {path: value}}``. Each is the score with those values changed
    (see ``change``); a variation with an empty ``set`` is the score as written.
    """
    import copy
    base = {k: v for k, v in score.items() if k != "vary"}
    if not score.get("vary"):
        return [(None, base)]
    out = []
    for entry in score["vary"]:
        changed = copy.deepcopy(base)
        for where, value in (entry.get("set") or {}).items():
            change(changed, where, value)
        out.append((str(entry["name"]), changed))
    return out


def check(score, base=None):
    """Every problem in a score, as ``(errors, warnings)``; an empty first list means it can be planned."""
    errors, warnings = [], []
    if not isinstance(score, dict):
        return ["A score is a mapping of keys (track, ground, scenes, ...)."], []
    refs, problems = references(score, base)
    errors += problems

    def near(key, allowed):
        close = difflib.get_close_matches(str(key), [str(a) for a in allowed], n=1)
        return f" Did you mean '{close[0]}'?" if close else f" Known here: {', '.join(sorted(map(str, allowed)))}."

    def value(where, kind, v):
        if kind in (ANY, None):
            return
        if isinstance(kind, tuple):
            if v not in kind:
                errors.append(f"{where}: '{v}' is not one of {', '.join(map(str, kind))}.")
        elif kind == NUMBER:
            if not is_number(v):
                errors.append(f"{where}: expected a number, got '{v}'.")
        elif kind == TEXT:
            if not isinstance(v, str):
                errors.append(f"{where}: expected text, got '{v}'.")
        elif kind == FLAG:
            if not isinstance(v, bool):
                errors.append(f"{where}: expected true or false, got '{v}'.")
        elif kind == TIME:
            if not is_number(v) and not (isinstance(v, str) and WHEN.fullmatch(v.lower())):
                errors.append(f"{where}: '{v}' is not a time (seconds, or drop, silence, section 3, loud 2, with +1.5 or -2).")
        elif kind == NAME:
            if v not in (None, "self") and v not in refs:
                errors.append(f"{where}: '{v}' is not a reference." + near(v, refs or ["(none are declared)"]))
        elif kind == "names":
            for i, item in enumerate(v if isinstance(v, list) else [v]):
                value(f"{where}[{i}]", NAME, item)
        elif kind == "pair":
            if not (isinstance(v, (list, tuple)) and len(v) == 2 and all(is_number(x) for x in v)):
                errors.append(f"{where}: expected two numbers [x, y], got '{v}'.")
        elif kind == "rate":
            if not (is_number(v) or (isinstance(v, list) and len(v) == 2 and all(is_number(x) for x in v))):
                errors.append(f"{where}: expected a number, or [from, to] to ramp.")
        elif kind == "digest":
            if not (v is None or v is False or is_number(v) or v in ("loud", "none")):
                errors.append(f"{where}: expected a noise level (833 to 1000), 'loud' or 'none'.")
        elif kind == "seeds":
            if not (is_number(v) or (isinstance(v, list) and v and all(is_number(x) for x in v))):
                errors.append(f"{where}: expected a seed number (counts up) or a list of seeds.")
        elif kind == "colour":
            if rgb(v) is None and v not in refs:
                errors.append(f"{where}: expected [r, g, b], \"#rrggbb\" or the name of a colour reference.")
        elif kind == "outline":
            import patterns
            if v not in patterns.OUTLINES:
                errors.append(f"{where}: '{v}' is not an outline." + near(v, list(patterns.OUTLINES)))
        elif kind == "outlines":
            for i, item in enumerate(v if isinstance(v, list) else [v]):
                value(f"{where}[{i}]", "outline", item)
        elif kind == "colours":
            for i, item in enumerate(v if isinstance(v, list) else [v]):
                value(f"{where}[{i}]", "colour", item)
        elif kind == FOLD:
            for i, item in enumerate(v if isinstance(v, list) else [v]):
                spot = f"{where}[{i}]" if isinstance(v, list) else where
                if isinstance(item, dict):
                    mapping(spot, item, FOLDS)
                elif item not in ("mirror", "kaleido", "none", None, False):
                    errors.append(f"{spot}: a fold is mirror, kaleido, none, or a mapping such as {{kaleido: 6}}.")
        elif kind == "hits":
            if isinstance(v, dict):
                for band, todo in v.items():
                    if band not in ("low", "mid", "high"):
                        errors.append(f"{where}.{band}: hits are low, mid and high." + near(band, ("low", "mid", "high")))
                    else:
                        acts(f"{where}.{band}", todo)
            else:
                errors.append(f"{where}: expected a mapping with low, mid and high.")
        elif kind == "strokes":
            for i, stroke in enumerate(v if isinstance(v, list) else [v]):
                if mapping(f"{where}[{i}]", stroke, STROKE):
                    if "brush" not in stroke:
                        errors.append(f"{where}[{i}]: a stroke needs a brush.")
                    if stroke.get("way") == "words" and "text" not in stroke:
                        errors.append(f"{where}[{i}]: way 'words' needs a text.")
        elif kind == "timer":
            mapping(where, v, TIMER)
        elif kind == "walk":
            if mapping(where, v, WALK) and not (isinstance(v.get("seeds"), list) and len(v["seeds"]) >= 2):
                errors.append(f"{where}.seeds: a walk needs a list of at least two seeds to move between.")
        elif kind == "beside":
            if mapping(where, v, BESIDE) and "text" not in v:
                errors.append(f"{where}: a second world needs a text.")

    def mapping(where, item, allowed):
        if not isinstance(item, dict):
            errors.append(f"{where}: expected a mapping of keys, got '{item}'.")
            return False
        for key, v in item.items():
            if str(key).startswith("_"):
                continue                             # a note to yourself
            if key not in allowed:
                errors.append(f"{where}.{key}: unknown key." + near(key, allowed))
            else:
                value(f"{where}.{key}", allowed[key], v)
        return True

    def acts(where, todo, shared=None):
        if todo in (None, "none", False):
            return
        for i, action in enumerate(todo if isinstance(todo, list) else [todo]):
            spot = f"{where}[{i}]" if isinstance(todo, list) else where
            action = {**(shared or {}), **({"do": action} if isinstance(action, str) else action)} \
                if isinstance(action, (str, dict)) else action
            if not isinstance(action, dict) or "do" not in action:
                errors.append(f"{spot}: an action is a name or a mapping with 'do'.")
                continue
            if action["do"] not in ACTION:
                errors.append(f"{spot}.do: '{action['do']}' is not an action." + near(action["do"], ACTION))
                continue
            mapping(spot, action, {**EVERY, **ACTION[action["do"]]})
            for key in NEEDS.get(action["do"], []):
                if key not in action:
                    errors.append(f"{spot}: '{action['do']}' needs '{key}'.")

    for key, v in score.items():
        if str(key).startswith("_"):
            continue
        if key not in TOP:
            warnings.append(f"{key}: not a score key, so it is ignored." + near(key, TOP)
                            + " If it holds values shared between scenes, put it under 'define'.")
        elif TOP[key] in (NUMBER, TEXT):
            value(key, TOP[key], v)
    value("hits", "hits", score.get("hits") or {})
    scenes = score.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        errors.append("scenes: a score needs a list of at least one scene.")
    for i, scene in enumerate(scenes if isinstance(scenes, list) else []):
        where = f"scenes[{i}]" + (f" ({scene['name']})" if isinstance(scene, dict) and scene.get("name") else "")
        if mapping(where, scene, SCENE) and "text" not in scene:
            errors.append(f"{where}: a scene needs a text.")
    for i, cue in enumerate(score.get("cues") or []):
        where = f"cues[{i}]"
        if not isinstance(cue, dict) or "at" not in cue or "do" not in cue:
            errors.append(f"{where}: a cue needs 'at' and 'do'.")
            continue
        value(f"{where}.at", TIME, cue["at"])
        acts(where, cue["do"], {k: v for k, v in cue.items() if k not in ("at", "do")})
    if not score.get("track") and not score.get("length"):
        errors.append("A score needs a track or a length (seconds).")
    seen = set()
    for i, entry in enumerate(score.get("vary") or []):   # each variation must itself be a sound score
        where = f"vary[{i}]"
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), (str, int)) or \
                not isinstance(entry.get("set", {}), dict) or set(entry) - {"name", "set", "note"}:
            extra = sorted(str(k) for k in set(entry) - {"name", "set", "note"}) if isinstance(entry, dict) else []
            errors.append(f"{where}: a variation is {{name, set: {{path: value}}}}, with an optional note."
                          + (f" Unknown here: {', '.join(repr(k) for k in extra)}"
                             " (a note with a comma in it needs quotes)." if extra else ""))
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]+", str(entry["name"])) or entry["name"] in seen:
            errors.append(f"{where}.name: '{entry['name']}' must be unique and made of letters, digits, - or _ "
                          "(it becomes part of the film's file name).")
        seen.add(entry["name"])
        import copy
        changed = copy.deepcopy({k: v for k, v in score.items() if k != "vary"})
        try:
            for path, v in (entry.get("set") or {}).items():
                change(changed, path, v)
        except ValueError as problem:
            errors.append(f"{where}.set: {problem}")
            continue
        errors += [f"{where} ({entry['name']}): {line}" for line in check(changed, base)[0] if line not in errors]
    if score.get("track") and not locate(score["track"], base).exists():
        errors.append(f"track: the file {score['track']} does not exist.")
    return errors, warnings


def schema():
    """The same tables as a JSON Schema (draft 2020-12), for editors that check as you type."""
    def of(kind):
        if isinstance(kind, tuple):
            return {"enum": list(kind)}
        return {NUMBER: {"type": "number"}, TEXT: {"type": "string"}, FLAG: {"type": "boolean"},
                TIME: {"type": ["number", "string"]}, NAME: {"type": ["string", "null"]},
                "names": {"type": "array", "items": {"type": "string"}},
                "pair": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                "rate": {"type": ["number", "array"]}, "digest": {"type": ["number", "string", "null", "boolean"]},
                "seeds": {"type": ["number", "array"]}, "colour": {"type": ["array", "string"]},
                "colours": {"type": "array"}, "outline": {"type": "string"}, "outlines": {"type": "array"}, FOLD: {"$ref": "#/$defs/fold"}, "hits": {"$ref": "#/$defs/hits"},
                "strokes": {"type": "array", "items": {"$ref": "#/$defs/stroke"}}, "timer": {"$ref": "#/$defs/timer"}, "walk": {"$ref": "#/$defs/walk"},
                "beside": {"$ref": "#/$defs/beside"}}.get(kind, {})

    def obj(table, required=()):
        return {"type": "object", "properties": {k: of(v) for k, v in table.items()}, "required": list(required),
                "additionalProperties": False, "patternProperties": {"^_": {}}}

    action = {"oneOf": [{"type": "string", "enum": sorted(ACTION)}] + [
        dict(obj({**EVERY, **keys}, ["do"] + NEEDS.get(name, [])), title=name,
             properties={**{k: of(v) for k, v in {**EVERY, **keys}.items()}, "do": {"const": name}})
        for name, keys in ACTION.items()]}
    actions = {"oneOf": [{"type": "array", "items": {"$ref": "#/$defs/action"}}, {"$ref": "#/$defs/action"},
                         {"enum": ["none", None, False]}]}
    fold_one = {"oneOf": [{"enum": ["mirror", "kaleido", "none", None, False]}, obj(FOLDS)]}
    reference = {"oneOf": [{"type": "string"}] + [
        {"type": "object", "required": [k], "properties": {k: {}, **({"text": {"type": "string"}} if k == "seed" else {})},
         "additionalProperties": False} for k in KINDS]}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema", "title": "FastFrames score", "type": "object",
        "required": ["scenes"],
        "properties": {
            "track": {"type": "string"}, "length": {"type": "number"}, "tail": {"type": "number"},
            "seed": {"type": "integer"}, "ground": {"type": "string"},
            "references": {"type": "object", "additionalProperties": {"$ref": "#/$defs/reference"}},
            "brushes": {"type": "object", "additionalProperties": {"type": "string"}},
            "hits": {"$ref": "#/$defs/hits"},
            "scenes": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/scene"}},
            "cues": {"type": "array", "items": {"type": "object", "required": ["at", "do"]}},
            "define": {}, "title": {"type": "string"}, "about": {"type": "string"},
            "vary": {"type": "array", "items": {"type": "object", "required": ["name"], "additionalProperties": False,
                                               "properties": {"name": {"type": ["string", "integer"]},
                                                              "set": {"type": "object"}, "note": {"type": "string"}}}},
        },
        "$defs": {
            "scene": obj(SCENE, ["text"]), "stroke": obj(STROKE, ["brush"]), "beside": obj(BESIDE, ["text"]),
            "timer": obj(TIMER), "walk": obj(WALK, ["seeds"]), "hits": {"type": "object", "additionalProperties": False,
                                          "properties": {b: {"$ref": "#/$defs/actions"} for b in ("low", "mid", "high")}},
            "action": action, "actions": actions, "reference": reference,
            "fold": {"oneOf": [fold_one, {"type": "array", "items": fold_one}]},
        },
    }


def report(path, score):
    """Print what ``check`` finds; exit if the score cannot be planned."""
    errors, warnings = check(score, Path(path).parent)
    for line in warnings:
        print(f"note   {line}")
    if errors:
        for line in errors:
            print(f"error  {line}")
        raise SystemExit(f"{path}: {len(errors)} problem{'s' if len(errors) != 1 else ''}. Nothing was rendered.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--schema"]:
        print(json.dumps(schema(), indent=1))
    else:
        import yaml
        for name in sys.argv[1:]:
            text = Path(name).read_text()
            data = json.loads(text) if name.endswith(".json") else yaml.safe_load(text)
            errors, warnings = check(data, Path(name).parent)
            print(f"{name}: {len(errors)} errors, {len(warnings)} notes")
            for line in errors:
                print(f"  error  {line}")
            for line in warnings:
                print(f"  note   {line}")
