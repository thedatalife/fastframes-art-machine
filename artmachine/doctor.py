"""Check that this Mac has everything a film needs, and say exactly what is missing.

    uv run art-machine doctor            # a list for a person
    uv run art-machine doctor --json     # the same for an agent

Nothing is downloaded or installed here. This project ships only its own code: the model, its weights, the
instrument recordings, ffmpeg and the browser are other people's, under their own licences (see LICENSES.md), so
each one is a step the person at the keyboard agrees to. Every missing item comes with the command that fixes it.
"""
import json
import platform
import shutil
import subprocess
import sys

import psutil

from . import export, paths, samples

GB = 2**30
TESTED_GB = 36
WEIGHTS = [                        # what is needed under the checkpoints folder, and the command that fetches it
    ("Wan2.1-T2V-1.3B/models_t5_umt5-xxl-enc-bf16.pth", "wan"), ("Wan2.1-T2V-1.3B/Wan2.1_VAE.pth", "wan"),
    ("Wan2.1-T2V-1.3B/google/umt5-xxl", "wan"), ("causal-forcing++/framewise-2step.pt", "generator"),
    ("fastframes-s/kv_refiner.safetensors", "fastframes"), ("fastframes-s/pixel_decoder.safetensors", "fastframes"),
]
FETCH = dict(
    wan=("Wan 2.1 text encoder and VAE, about 11 GB, Apache-2.0",
         "uv run hf download Wan-AI/Wan2.1-T2V-1.3B --exclude 'diffusion_pytorch_model*' --local-dir '{ckpt}/Wan2.1-T2V-1.3B'"),
    generator=("Causal Forcing++ generator, about 5 GB, Apache-2.0",
               "uv run hf download zhuhz22/Causal-Forcing causal-forcing++/framewise-2step.pt --local-dir '{ckpt}'"),
    fastframes=("FastFrames-S refiner and decoder, about 1 GB, Apple's terms on the model card",
                "uv run hf download apple/FastFrames-S --include 'fastframes-s/*' --local-dir '{ckpt}'"),
)


def run(*command, cwd=None):
    try:
        done = subprocess.run(command, capture_output=True, text=True, cwd=cwd, timeout=60)
        return done.returncode, done.stdout + done.stderr
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, str(error)


def patched():
    """``True`` if the Mac patch is applied to Apple's code, ``False`` if it can be, ``None`` if neither is clear."""
    if run("git", "apply", "--reverse", "--check", str(paths.PATCH), cwd=paths.MODEL)[0] == 0:
        return True
    return False if run("git", "apply", "--check", str(paths.PATCH), cwd=paths.MODEL)[0] == 0 else None


def checks():
    """Every prerequisite as ``dict(name, state, detail, fix)``; state is ok, missing or optional."""
    out = []

    def add(name, good, detail, fix=None, optional=False):
        out.append(dict(name=name, state="ok" if good else "optional" if optional else "missing", detail=detail, fix=None if good else fix))

    silicon = sys.platform == "darwin" and platform.machine() == "arm64"
    add("Mac with Apple silicon", silicon, f"{platform.system()} {platform.machine()}, macOS {platform.mac_ver()[0] or '?'}",
        "This project runs the model on Apple's Metal backend only. It cannot run on this computer.")
    total = psutil.virtual_memory().total / GB
    free = psutil.virtual_memory().available / GB
    add("memory", total >= 16, f"{total:.0f} GB installed, {free:.1f} GB free now (developed and tested on {TESTED_GB} GB only)",
        f"The text encoder needs about 12.4 GB free and a render about 11 GB. {total:.0f} GB cannot give that. The memory guard "
        "refuses a render that does not fit; it does not let the Mac swap.")
    code, text = run("ffmpeg", "-hide_banner", "-encoders")
    has = code == 0 and all(word in text for word in ("libx264", "libmp3lame", " aac "))
    add("ffmpeg with libx264 and libmp3lame", has, shutil.which("ffmpeg") or "not found", "brew install ffmpeg")
    add("git", bool(shutil.which("git")), shutil.which("git") or "not found", "xcode-select --install")
    program = export.browser()
    add("a Chromium-family browser (for exports from the command line)", bool(program), program or "not found",
        "Install Google Chrome (or Chromium, Edge or Brave), or set ART_MACHINE_BROWSER to the program. Without one, "
        "exports must be made with the Export button in the page (uv run art-machine ui).")
    try:
        import torch
        mps = torch.backends.mps.is_available()
        add("PyTorch with Metal (MPS)", mps, f"torch {torch.__version__}", "uv sync   (inside this repository, on a Mac with Apple silicon)")
    except ImportError:
        add("PyTorch with Metal (MPS)", False, "torch is not installed", "uv sync")

    code_there = (paths.MODEL / "fastframes").is_dir()
    add("Apple's FastFrames code", code_there, str(paths.MODEL),
        "uv run art-machine setup-model     (clones github.com/apple-aiml-research/ml-fastframes under Apple's licence and applies "
        "this project's Mac patch; or set FASTFRAMES_DIR to a clone you already have)")
    if code_there:
        state = patched()
        add("the Mac patch on Apple's code", state is True,
            "applied" if state else "not applied" if state is False else "the code differs from both the original and the patched form",
            "uv run art-machine setup-model" if state is False else
            f"Check out commit {paths.MODEL_COMMIT} of ml-fastframes in {paths.MODEL} with no local changes, then: uv run art-machine setup-model")
    gone = sorted({kind for file, kind in WEIGHTS if not (paths.CHECKPOINTS / file).exists()})
    for kind in ("wan", "generator", "fastframes"):
        what, command = FETCH[kind]
        add(f"weights: {what}", kind not in gone, str(paths.CHECKPOINTS), command.format(ckpt=paths.CHECKPOINTS))
    disk = shutil.disk_usage(paths.REPO).free / GB
    if gone:
        add("disk space for the weights", disk >= 20, f"{disk:.0f} GB free", "The three downloads are about 17 GB together.")

    if samples.ready():
        add("instrument recordings for the orchestra kit", True, str(paths.SAMPLES), optional=True)
    elif not samples.missing():
        add("instrument recordings for the orchestra kit", False, "GarageBand's sound library is installed; the recordings have not been collected",
            "uv run art-machine samples     (reads your own GarageBand library; nothing is downloaded)", optional=True)
    else:
        add("instrument recordings for the orchestra kit", False, f"{len(samples.missing())} of {len(samples.NEEDS)} instruments are not in this Mac's sound library",
            "Install GarageBand from the App Store, open it once and download its sound library (GarageBand > Sound Library > "
            "Download All Available Sounds), then: uv run art-machine samples. Without them the orchestra kit plays synthesized stand-ins.",
            optional=True)
    return out


def main(as_json=False):
    found = checks()
    ready = not any(item["state"] == "missing" for item in found)
    if as_json:
        print(json.dumps(dict(ready=ready, workspace=str(paths.WORK), model=str(paths.MODEL), checks=found), indent=1))
    else:
        for item in found:
            mark = dict(ok="ok      ", missing="MISSING ", optional="optional")[item["state"]]
            print(f"{mark}  {item['name']}: {item['detail']}")
            if item["fix"]:
                print(f"          fix: {item['fix']}")
        print(f"\nworkspace: {paths.WORK}")
        print("Ready to make films." if ready else "Not ready: fix the items marked MISSING. Read LICENSES.md before downloading anything.")
    return 0 if ready else 1


def setup_model():
    """Clone Apple's code at the commit the patch was written for, and apply the patch. No weights are fetched."""
    if not (paths.MODEL / "fastframes").is_dir():
        paths.MODEL.parent.mkdir(parents=True, exist_ok=True)
        print(f"Cloning {paths.MODEL_URL} into {paths.MODEL} (Apple's code, under Apple's licence: see LICENSES.md)")
        subprocess.run(["git", "clone", paths.MODEL_URL, str(paths.MODEL)], check=True)
        subprocess.run(["git", "-c", "advice.detachedHead=false", "checkout", paths.MODEL_COMMIT], cwd=paths.MODEL, check=True)
    state = patched()
    if state is True:
        print("The Mac patch is already applied.")
    elif state is False:
        subprocess.run(["git", "apply", str(paths.PATCH)], cwd=paths.MODEL, check=True)
        print("Applied the Mac patch (patches/ml-fastframes-mps.patch).")
    else:
        raise SystemExit(f"The code in {paths.MODEL} matches neither the original nor the patched form. Check out commit "
                         f"{paths.MODEL_COMMIT} with no local changes and run this again.")
    print("Next: uv run art-machine doctor   (it lists the weights to download)")
