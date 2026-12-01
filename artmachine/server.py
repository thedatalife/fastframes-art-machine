"""The mask studio page's server: it serves the page, keeps the compositions and receives an export.

    uv run art-machine ui            # then open http://127.0.0.1:8010

The page (``web/``) plays the music in the browser and draws the mask from the same events, so the two cannot
drift. A composition is ``compositions/NAME.json`` in the workspace. An export renders both in the browser and
sends them here:

* ``tracks/NAME.mp3`` (the mix), ``NAME_stem.wav`` (drums and bass alone) and ``NAME.heard.json`` with every
  hit at its exact time;
* ``masks/NAME/wNNN.png``, one picture per latent frame, exactly as the page drew it;
* ``films/NAME_mask.mp4``, the mask with the mix;
* ``compositions/NAME.export.json``, which says where all of these are.

This server never loads the model, so it can stay up during a render.
"""
import hashlib
import json
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from . import paths

NAME = re.compile(r"^[a-z0-9_]{1,40}$")
KINDS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".json": "application/json", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".mp4": "video/mp4"}
ENDED = {}                      # name -> (threading.Event, result or error), for a command line waiting on an export


def waiting(name):
    """The event that is set when the export of ``name`` ends, and the box its result is put in."""
    ENDED[name] = (threading.Event(), {})
    return ENDED[name]


def ended(name, **result):
    if name in ENDED:
        ENDED[name][1].update(result)
        ENDED[name][0].set()


def finish(name, summary):
    """Turn what the page sent into the track, its hit times and the mask video."""
    wav, stem, track = paths.TRACKS / f"{name}.wav", paths.TRACKS / f"{name}_stem.wav", paths.TRACKS / f"{name}.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "libmp3lame", "-q:a", "2", str(track)], check=True)
    wav.unlink()
    from . import track as listen                        # the listener is slow to import; only needed here
    heard = listen.analyse(track)
    hits = {key: [[round(t, 4), round(v, 3)] for t, v in summary["hits"].get(key, [])] for key in ("kick", "snare", "hat")}
    loud = heard.get("loud") or [0.0]
    sections = []
    for part in summary["sections"]:
        a, b = int(part["start"] * 4), max(int(part["start"] * 4) + 1, int(part["end"] * 4))
        count = sum(1 for key in hits for t, _ in hits[key] if part["start"] <= t < part["end"])
        sections.append(dict(start=round(part["start"], 3), end=round(part["end"], 3), label=part["name"].lower(),
                             energy=round(sum(loud[a:b]) / max(1, len(loud[a:b])), 3), slope=0.0,
                             density=round(count / max(0.01, part["end"] - part["start"]), 2)))
    result = dict(heard, duration=round(summary["duration"], 3), bpm=summary["bpm"], sections=sections, **hits)
    track.with_name(f"{name}.heard.json").write_text(json.dumps(dict(
        track=track.name, track_hash=hashlib.sha1(track.read_bytes()).hexdigest(), listener=listen.LISTENER,
        _about="Loudness and level are as heard; kick, snare, hat and the sections are the composition's own, at their "
               "exact times. 'as_heard' is left empty on purpose so these count as hand edits and are kept.",
        heard=result, as_heard=None), indent=1))
    film, folder = paths.FILMS / f"{name}_mask.mp4", paths.MASKS / name
    paths.FILMS.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", "4", "-start_number", "1", "-i", str(folder / "w%03d.png"),
                    "-i", str(track), "-r", "16", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", str(film)], check=True)
    frames = len(list(folder.glob("w*.png")))
    where = dict(track=paths.relative(track), stem=paths.relative(stem), film=paths.relative(film), masks=paths.relative(folder))
    from .composition import fingerprint                 # the export belongs to exactly this version of the composition
    (paths.COMPS / f"{name}.export.json").write_text(json.dumps(dict(
        summary, frames=frames, composition_hash=fingerprint(name), **where), indent=1))
    return dict(where, frames=frames, seconds=heard["duration"], recorded=bool(summary.get("recorded")))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def send(self, body, kind="application/json", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def file(self, file):
        if file.is_file():
            return self.send(file.read_bytes(), KINDS.get(file.suffix, "application/octet-stream"))
        self.send(dict(error="not found"), status=404)

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length", 0)))

    def name(self, text):
        if not NAME.match(text):
            raise ValueError(f"'{text}' is not a usable name (lower-case letters, digits and _ only)")
        return text

    def do_GET(self):
        try:
            path = unquote(self.path.split("?")[0])
            if path == "/api/comps":                     # not the .export files
                return self.send(sorted(p.stem for p in paths.COMPS.glob("*.json") if NAME.match(p.stem)))
            if path.startswith("/api/comp/"):
                return self.file(paths.COMPS / f"{self.name(path.split('/')[-1])}.json")
            if path == "/api/beds":      # any track except the studio's own exports (a piece's mix under itself doubles the drums)
                own = {f"{p.stem}{end}" for p in paths.COMPS.glob("*.json") if NAME.match(p.stem) for end in (".mp3", ".wav", "_stem.wav")}
                found = paths.TRACKS.iterdir() if paths.TRACKS.is_dir() else []
                return self.send(sorted(p.name for p in found if p.suffix in (".mp3", ".wav") and p.name not in own))
            if path.startswith("/media/"):
                return self.file(paths.TRACKS / Path(path).name)
            if path.startswith("/samples/"):             # the instrument recordings collected from this Mac's sound library
                return self.file(paths.SAMPLES / Path(path).name)
            file = paths.WEB / ("index.html" if path == "/" else Path(path).name)
            if file.suffix in KINDS:
                return self.file(file)
            self.send(dict(error="not found"), status=404)
        except Exception as error:      # a bad request must not take the server down
            self.send(dict(error=str(error)), status=400)

    def do_PUT(self):
        try:
            name = self.name(unquote(self.path).split("/")[-1])
            data = json.loads(self.body())
            paths.COMPS.mkdir(parents=True, exist_ok=True)
            (paths.COMPS / f"{name}.json").write_text(json.dumps(data, indent=1))
            self.send(dict(saved=name))
        except Exception as error:
            self.send(dict(error=str(error)), status=400)

    def do_POST(self):
        name = None
        try:
            parts = unquote(self.path).strip("/").split("/")          # api / export / <name> / <what> [/ <n>]
            if parts[:2] != ["api", "export"]:
                return self.send(dict(error="not found"), status=404)
            name, what, data = self.name(parts[2]), parts[3], self.body()
            folder = paths.MASKS / name
            if what == "begin":
                if folder.exists():
                    shutil.rmtree(folder)
                folder.mkdir(parents=True)
                paths.TRACKS.mkdir(parents=True, exist_ok=True)
                return self.send(dict(ok=True))
            if what == "frame":
                (folder / f"w{int(parts[4]):03d}.png").write_bytes(data)
                return self.send(dict(ok=True))
            if what == "audio":
                (paths.TRACKS / (f"{name}.wav" if parts[4] == "mix" else f"{name}_stem.wav")).write_bytes(data)
                return self.send(dict(ok=True))
            if what == "finish":
                result = finish(name, json.loads(data))
                ended(name, result=result)
                return self.send(result)
            if what == "failed":                         # the page could not finish, and says why
                ended(name, error=data.decode(errors="replace"))
                return self.send(dict(ok=True))
            self.send(dict(error="not found"), status=404)
        except Exception as error:
            if name:
                ended(name, error=str(error))
            self.send(dict(error=str(error)), status=400)


def serve(port=8010):
    """A server on ``port`` (0 picks a free one). Call ``serve_forever`` on it."""
    paths.make()
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
