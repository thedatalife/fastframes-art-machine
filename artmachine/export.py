"""Export a composition without opening the page: the same browser code, run in a headless browser.

    uv run art-machine export NAME

The sound is made with the browser's audio engine and the mask with its canvas, by the page's own ``engine.js``.
There is no second implementation, so an export from the command line and one from the page's button agree. This
needs a Chromium-family browser on the Mac (Chrome, Chromium, Edge or Brave); ``ART_MACHINE_BROWSER`` names another.
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from . import paths, server
from .composition import fingerprint

BROWSERS = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]


def browser():
    """The browser to run the export in, or ``None``."""
    named = os.environ.get("ART_MACHINE_BROWSER")
    for path in ([named] if named else []) + BROWSERS + [str(Path.home() / p.lstrip("/")) for p in BROWSERS]:
        if path and Path(path).is_file():
            return path
    return None


def fresh(name):
    """Whether the export on disk was made from the composition as it is now."""
    source, export = paths.COMPS / f"{name}.json", paths.COMPS / f"{name}.export.json"
    if not (source.exists() and export.exists()):
        return False
    data = json.loads(export.read_text())
    if data.get("composition_hash") != fingerprint(name):
        return False
    return (paths.WORK / data["track"]).exists() and len(list((paths.WORK / data["masks"]).glob("w*.png"))) == data["frames"]


def export(name, timeout=900, quiet=False):
    """Make the track, the mask pictures and the mask video for ``compositions/NAME.json``. Returns what was written."""
    if not (paths.COMPS / f"{name}.json").exists():
        raise SystemExit(f"There is no composition called {name} in {paths.COMPS}.")
    program = browser()
    if not program:
        raise SystemExit("No Chromium-family browser was found (Chrome, Chromium, Edge or Brave). Install one, or set "
                         "ART_MACHINE_BROWSER to its program. The page's own Export button also works: uv run art-machine ui")
    site = server.serve(0)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    done, box = server.waiting(name)
    profile = tempfile.mkdtemp(prefix="art-machine-")
    url = f"http://127.0.0.1:{site.server_address[1]}/export.html?name={name}"
    process = subprocess.Popen([program, "--headless=new", f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                                "--mute-audio", "--window-size=900,600", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not done.wait(timeout):
            raise SystemExit(f"The export of {name} did not finish in {timeout} s.")
    finally:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
        site.shutdown()
        shutil.rmtree(profile, ignore_errors=True)
    if box.get("error"):
        raise SystemExit(f"The export of {name} failed: {box['error']}")
    result = box["result"]
    if not quiet:
        kit = json.loads((paths.COMPS / f"{name}.json").read_text()).get("kit")
        print(f"{name}: {result['seconds']:.1f} s, {result['frames']} mask pictures")
        print(f"  track  {result['track']}\n  masks  {result['masks']}/\n  mask video  {result['film']}")
        if kit == "orchestra" and not result["recorded"]:
            print("  note   the orchestra kit was played by its synthesized stand-ins: no instrument recordings were found "
                  "(uv run art-machine samples)")
    return result
