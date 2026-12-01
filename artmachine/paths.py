"""Where everything is. The code is in the repository; what you make is in the workspace; Apple's model is in neither.

Two environment variables move things:

* ``ART_MACHINE_HOME``  - the workspace (default ``<repository>/workspace``);
* ``FASTFRAMES_DIR``    - a clone of Apple's ml-fastframes with its checkpoints (default ``<repository>/vendor/ml-fastframes``).

Every path written into a file (a score, an export) is relative to the workspace, so a workspace can be moved.
"""
import os
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
REPO = PACKAGE.parent
WEB = PACKAGE / "web"
EXAMPLES = REPO / "examples"
PATCH = REPO / "patches" / "ml-fastframes-mps.patch"

WORK = Path(os.environ.get("ART_MACHINE_HOME") or REPO / "workspace").expanduser().resolve()
COMPS = WORK / "compositions"      # NAME.json (what an agent or the page writes) and NAME.export.json
MASKS = WORK / "masks"             # NAME/wNNN.png, one picture per latent frame
TRACKS = WORK / "tracks"           # NAME.mp3, NAME_stem.wav, NAME.heard.json
SCORES = WORK / "scores"           # NAME.json, what the renderer reads
FILMS = WORK / "films"             # NAME.mp4, NAME_mask.mp4, NAME.plan.json, NAME_sheet.jpg
MEASURES = WORK / "measures"       # NAME.json, how well the film followed its mask
SAMPLES = WORK / "samples"         # instrument recordings collected from this Mac's own sound library
EMBEDS = WORK / ".embeds"          # encoded prompts, reused between renders

MODEL = Path(os.environ.get("FASTFRAMES_DIR") or REPO / "vendor" / "ml-fastframes").expanduser().resolve()
CHECKPOINTS = MODEL / "checkpoints"
MODEL_URL = "https://github.com/apple-aiml-research/ml-fastframes.git"
MODEL_COMMIT = "a655ef0"           # the commit the patch in patches/ was written against


def relative(path):
    """A path as written into files: relative to the workspace."""
    return str(Path(path).resolve().relative_to(WORK))


def make():
    for folder in (COMPS, MASKS, TRACKS, SCORES, FILMS, MEASURES):
        folder.mkdir(parents=True, exist_ok=True)
