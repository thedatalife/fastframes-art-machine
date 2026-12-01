"""The video model on this Mac: memory guards and a frame-by-frame engine.

Apple's FastFrames code is not part of this project. It is read from ``paths.MODEL`` (see ``doctor.py``).
"""
import dataclasses
import gc
import hashlib
import subprocess
import sys
import math
import time
from pathlib import Path

import psutil
import torch

from . import paths

if not (paths.MODEL / "fastframes").is_dir():
    raise SystemExit(f"Apple's FastFrames code was not found at {paths.MODEL}. Run: uv run art-machine doctor")
sys.path.insert(0, str(paths.MODEL))
from fastframes.pipeline import MODELS, FastFrames, configure_backends, default_device, to_uint8  # noqa: E402
from fastframes.wan.causal_model import allocate_kv_cache  # noqa: E402
from fastframes.wan.model import WAN_CONFIGS  # noqa: E402
from fastframes.wan.text_encoder import TextEncoder  # noqa: E402

__all__ = ["MODELS", "Engine", "MemoryGuardError", "RuntimeGuard", "default_device", "memory",
           "preflight", "save_mp4", "sync", "to_uint8"]

GB = 2**30
RESERVE_GB = 2.0          # left free for the OS and other apps
MIN_FREE_GB = 1.0         # abort mid-run when system-wide free memory drops below this
MAX_SWAP_GROWTH_GB = 1.0  # abort mid-run when the machine starts swapping
TEXT_ENCODER_GB = 11.4    # umT5-XXL in BF16
DECODER_CONTEXT = 7       # latent frames the causal pixel decoder can see (3 blocks x 2 back + itself)


class MemoryGuardError(RuntimeError):
    """Raised instead of letting the machine swap or the OS kill the process."""


def sync(device):
    if device == "mps":
        torch.mps.synchronize()
    elif device == "cuda":
        torch.cuda.synchronize()


def release(device):
    gc.collect()
    if device == "mps":
        torch.mps.empty_cache()
    elif device == "cuda":
        torch.cuda.empty_cache()


def memory(device):
    free = psutil.virtual_memory().available / GB
    if device != "mps":
        return f" | {free:.1f} GB free"
    return f" | MPS {torch.mps.driver_allocated_memory() / GB:.1f} GB, {free:.1f} GB free"


def save_mp4(path, frames, fps=16):
    """`[T, H, W, 3]` uint8 RGB -> H.264 MP4 (upstream's OpenH264 writer is Linux-only)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _, height, width, _ = frames.shape
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
         "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)],
        input=frames.numpy().tobytes(), check=True)


class Mp4Writer:
    """Streams frames into ffmpeg as they arrive, so an endless clip never sits in memory."""

    def __init__(self, path, width=832, height=480, fps=16):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.frames = path, 0
        self.process = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
             "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)],
            stdin=subprocess.PIPE)

    def write(self, frames):
        self.process.stdin.write(frames.numpy().tobytes())
        self.frames += len(frames)

    def close(self):
        if self.process.stdin and not self.process.stdin.closed:
            self.process.stdin.close()
        self.process.wait()
        return self.path


DEFAULT_WINDOW = 6  # sharpest and fastest in 40 s tests; windows of 12+ drift, 21 washes out
MAX_ENDLESS_FRAMES = 200_000  # safety stop only (about 14 hours of video); the clock wraps every 1,000 frames


# ----------------------------------------------------------------------------- memory guards
def estimate_memory(config):
    """Rough peak memory in GB of each stage, from the model shape (all tensors BF16)."""
    wan = WAN_CONFIGS[config.wan_model]
    height, width = config.latent_size
    tokens, frames = height * width // 4, config.num_frames
    params = wan.num_layers * (8 * wan.dim**2 + 2 * wan.dim * wan.ffn_dim)
    weights = params * 2 / GB
    kv_cache = wan.num_layers * 2 * frames * tokens * wan.dim * 2 / GB
    # Last frame: BF16 attention scores over the full cache, plus K/V views of one layer. Calibrated on
    # FF-S (measured peak 11.0 GB at 21 frames, 9.0 GB at 12; this estimate gives 12.1 and 9.2).
    attention = wan.num_heads * tokens * frames * tokens * 2 / GB + 2 * kv_cache / wan.num_layers
    extras = 0.1 * weights + 2.0  # KV refiner, pixel decoder, activations, framework overhead
    return {"text encoder (freed before the video model loads)": TEXT_ENCODER_GB + 1.0,
            "DiT weights": weights, "KV cache": kv_cache, "attention working memory": attention,
            "refiner, decoder and overhead": extras}


def video_stage(config):
    return sum(v for k, v in estimate_memory(config).items() if not k.startswith("text encoder"))


def max_frames(config, limit):
    """Largest latent-frame count whose estimate fits in ``limit`` GB (0 if none)."""
    for frames in range(config.num_frames, 0, -1):
        if video_stage(dataclasses.replace(config, num_frames=frames)) <= limit:
            return frames
    return 0


def preflight(config, device, force=False):
    """Refuse to start when the model cannot fit. Returns the memory budget in GB."""
    parts = estimate_memory(config)
    need = max(parts["text encoder (freed before the video model loads)"], video_stage(config))
    vm = psutil.virtual_memory()
    total, free = vm.total / GB, vm.available / GB
    ceiling = total - RESERVE_GB  # the most this machine could ever give us
    if device == "mps":
        ceiling = min(ceiling, torch.mps.recommended_max_memory() / GB)
    budget = min(ceiling, free - RESERVE_GB)
    print(f"memory check: {config.name} with {config.num_frames} latent frames needs ~{need:.1f} GB | "
          f"{free:.1f} GB free of {total:.0f} GB | budget {budget:.1f} GB", flush=True)
    for name, value in parts.items():
        print(f"  {value:6.1f} GB  {name}")
    problem = None
    if need > ceiling:
        fit = max_frames(config, ceiling)
        problem = (f"CANNOT RUN ON THIS HARDWARE: {config.name} needs ~{need:.1f} GB but this machine can give "
                   f"at most {ceiling:.1f} GB ({total:.0f} GB total).\n"
                   + (f"  It would fit with --frames {fit} or fewer ({(4 * fit - 3) / 16:.1f}s of video).\n" if fit
                      else "  Even one latent frame does not fit: the weights alone are too large.\n")
                   + "  Otherwise use a smaller model (--model ff-s) or an NVIDIA GPU with enough VRAM.")
    elif need > budget:
        problem = (f"NOT ENOUGH FREE MEMORY RIGHT NOW: {config.name} needs ~{need:.1f} GB, only {budget:.1f} GB is "
                   f"usable ({free:.1f} GB free minus a {RESERVE_GB:.0f} GB reserve).\n"
                   f"  This hardware can run it ({ceiling:.1f} GB ceiling): close other apps and retry, "
                   f"or lower --frames (fits now with --frames {max_frames(config, budget)}).")
    if problem:
        if not force:
            raise MemoryGuardError(problem)
        print(f"WARNING (--force): {problem}", flush=True)
        budget = max(budget, 4.0)
    if device == "mps":
        # Make MPS raise an out-of-memory error at the budget instead of spilling into swap.
        fraction = min(1.0, max(0.05, budget / (torch.mps.recommended_max_memory() / GB)))
        torch.mps.set_per_process_memory_fraction(fraction)
    return budget


class RuntimeGuard:
    """Per-frame check: abort cleanly when memory use leaves the budget or the machine starts swapping."""

    def __init__(self, device, budget, frames, verbose=False):
        self.device, self.budget, self.frames, self.verbose = device, budget, frames, verbose
        self.swap_start = psutil.swap_memory().used / GB
        self.peak = 0.0
        self.start = time.perf_counter()

    def check(self, where):
        free = psutil.virtual_memory().available / GB
        swap = psutil.swap_memory().used / GB - self.swap_start
        used = torch.mps.driver_allocated_memory() / GB if self.device == "mps" else 0.0
        self.peak = max(self.peak, used)
        reason = None
        if used > self.budget:
            reason = f"MPS memory {used:.1f} GB exceeded the {self.budget:.1f} GB budget"
        elif free < MIN_FREE_GB:
            reason = f"only {free:.1f} GB of system memory left"
        elif swap > MAX_SWAP_GROWTH_GB:
            reason = f"the system swapped {swap:.1f} GB since the run started"
        if reason:
            raise MemoryGuardError(f"MEMORY GUARD stopped the run at {where}: {reason}.\n"
                                   "  Close other apps, lower --frames, or use a smaller model.")
        return used, free

    def on_frame(self, frame):
        sync(self.device)  # flush queued GPU work so memory and timing are real, per frame
        used, free = self.check(f"latent frame {frame + 1}/{self.frames}")
        if self.verbose:
            print(f"  frame {frame + 1:2d}/{self.frames} | {time.perf_counter() - self.start:6.1f}s | "
                  f"MPS {used:.1f} GB | {free:.1f} GB free", flush=True)


# ----------------------------------------------------------------------------- streaming engine
def _unpack(new):
    """``next_embeds`` returns ``None``, embeddings, or ``(embeddings, re-encode history?)``."""
    if new is None:
        return None, False
    return new if isinstance(new, tuple) else (new, True)


def blend(embeds, weights):
    """Weighted mix of prompt embeddings ``[1, L, C]`` (a point between prompts, for morphing)."""
    mixed = sum(float(w) * e.float() for e, w in zip(embeds, weights) if w > 0)
    return mixed.to(embeds[0].dtype)


def warp(latent, zoom=1.0, rotate=0.0, dx=0.0, dy=0.0):
    """Zoom / rotate (degrees) / shift (fraction of the frame) a latent ``[1, 1, C, H, W]``.

    Done on the CPU in FP32: the tensor is tiny, and it avoids MPS gaps in ``grid_sample``.
    """
    import math
    import torch.nn.functional as F
    x = latent[0].float().cpu()
    height, width = x.shape[-2:]
    cos, sin = math.cos(math.radians(rotate)), math.sin(math.radians(rotate))
    theta = torch.tensor([[[cos / zoom, -sin * height / width / zoom, 2 * dx],
                           [sin * width / height / zoom, cos / zoom, 2 * dy]]])
    grid = F.affine_grid(theta, list(x.shape), align_corners=False)
    out = F.grid_sample(x, grid, mode="bilinear", padding_mode="reflection", align_corners=False)
    return out.unsqueeze(0).to(latent.device, latent.dtype)


def reshape(x0, guide):
    """Apply a ``shape`` control to a clean latent ``[1, 1, 16, 60, 104]``.

    * ``bend``: ``[60, 104, 2]`` offsets (x, y; the frame spans -1..1 both ways) - where each
      point of the picture is taken from, so a travelling field refracts the scene as it passes;
    * ``lift``: a latent offset broadcastable to ``x0`` (for example a pattern times the latent
      difference between white and black);
    * ``pull``: ``(latent, weight)`` - move ``weight`` (0..1, scalar or ``[60, 104]``) of the
      way towards ``latent``.
    """
    import torch.nn.functional as F
    out = x0[0].float().cpu()
    if guide.get("bend") is not None:
        height, width = out.shape[-2:]
        ys, xs = torch.meshgrid(torch.linspace(-1, 1, height), torch.linspace(-1, 1, width), indexing="ij")
        grid = torch.stack([xs, ys], dim=-1) + torch.as_tensor(guide["bend"], dtype=torch.float32)
        out = F.grid_sample(out, grid[None], mode="bilinear", padding_mode="reflection", align_corners=True)
    if guide.get("lift") is not None:
        out = out + torch.as_tensor(guide["lift"], dtype=torch.float32).cpu()
    pulls = guide.get("pull")
    for latent, weight in ([pulls] if isinstance(pulls, tuple) else pulls or []):   # one pull or several, in order
        out = out + torch.as_tensor(weight, dtype=torch.float32) * (latent[0].float().cpu() - out)
    return out.unsqueeze(0).to(x0.device, x0.dtype)


def distort(latent, soften=0, wander=0.0, seed=0):
    """Blur a latent ``[1, 1, C, H, W]`` (``soften``: cells averaged) and push it about with a smooth
    random field (``wander``: how far, as a fraction of the frame). Keeps shape and colour, loses line."""
    import torch.nn.functional as F
    out = latent[0].float().cpu()
    if soften and soften > 1:
        k = int(soften)
        size = out.shape[-2:]
        out = F.interpolate(F.avg_pool2d(out, k, stride=k, ceil_mode=True), size=size, mode="bilinear",
                            align_corners=False)
    if wander:
        g = torch.Generator().manual_seed(int(seed))
        field = F.interpolate(torch.randn(1, 2, 4, 6, generator=g), size=out.shape[-2:], mode="bicubic",
                              align_corners=False)[0].permute(1, 2, 0) * float(wander)
        out = reshape(out.unsqueeze(0), dict(bend=field))[0].float().cpu()
    return out.unsqueeze(0).to(latent.device, latent.dtype)


def fold(latent, mirror=None, kaleido=0, rotate=0.0, zoom=1.0, dx=0.0, dy=0.0):
    """Fold a latent ``[1, 1, C, H, W]`` onto itself: ``mirror`` ("x", "y" or "both") reflects one half
    onto the other; ``kaleido`` n repeats one wedge n times around the centre, like a kaleidoscope
    (``rotate``, degrees, picks which wedge). Then zoom/rotate as ``warp``."""
    import math
    import torch.nn.functional as F
    x = latent[0].float().cpu()
    height, width = x.shape[-2:]
    if kaleido:
        ys, xs = torch.meshgrid(torch.linspace(-1, 1, height), torch.linspace(-1, 1, width), indexing="ij")
        u = xs * width / height
        r, a = torch.hypot(u, ys), torch.atan2(ys, u)
        wedge = 2 * math.pi / int(kaleido)
        a = ((a + wedge / 2) % wedge - wedge / 2).abs() + math.radians(rotate)
        grid = torch.stack([r * torch.cos(a) * height / width / zoom, r * torch.sin(a) / zoom], dim=-1)
        x = F.grid_sample(x, grid[None], mode="bilinear", padding_mode="reflection", align_corners=True)
        return x.unsqueeze(0).to(latent.device, latent.dtype)
    if mirror in ("x", "both"):
        x = torch.cat([x[..., :width // 2], x[..., :width - width // 2].flip(-1)], dim=-1)
    if mirror in ("y", "both"):
        x = torch.cat([x[..., :height // 2, :], x[..., :height - height // 2, :].flip(-2)], dim=-2)
    out = x.unsqueeze(0).to(latent.device, latent.dtype)
    return warp(out, zoom, rotate, dx, dy) if (zoom != 1.0 or rotate or dx or dy) else out   # dy < 0 slides the picture down


POSITIONS = 1000  # temporal positions used before the clock wraps (the RoPE table has 1,024)


class Stopped(Exception):
    """Raised inside a rollout when the caller asks it to stop."""


class Engine:
    tap = None      # optional ``tap(frame, stage, latent)``: called with each stage of a step (experiments/step_slice.py)
    """Holds the video model and generates clips frame by frame.

    * Each latent frame is decoded to pixels as soon as it is denoised (streaming preview).
    * The text conditioning can be replaced between latent frames (mid-clip prompt switching).
    * Prompt embeddings are cached in memory and on disk. When memory allows, the text encoder
      stays loaded (``live_text``) so new prompts can be encoded mid-clip; otherwise prompts
      are encoded before a clip starts by briefly swapping the video model out.
    """

    def __init__(self, model="ff-s", checkpoint_dir=None, device=None, frames=None, force=False):
        self.spec = MODELS[model]
        self.ckpt = Path(checkpoint_dir or paths.CHECKPOINTS)
        self.device = device or default_device()
        config = self.spec.config
        if frames:
            config = dataclasses.replace(config, num_frames=frames, num_pixel_frames=4 * frames - 3)
        self.config = config
        missing = [p for p in (self.ckpt / self.spec.wan_dir, self.ckpt / self.spec.dit,
                               self.ckpt / self.spec.refiner, self.ckpt / self.spec.decoder) if not p.exists()]
        self.budget = preflight(config, self.device, force)
        if missing:
            raise FileNotFoundError("missing checkpoints (run: uv run art-machine doctor):\n  " + "\n  ".join(map(str, missing)))
        # Keeping umT5 next to the video model needs both to fit in the budget.
        self.live_text = self.budget >= video_stage(config) + TEXT_ENCODER_GB
        self.embed_dir = paths.EMBEDS
        self.embeds = {}
        self.encoder = None
        self.model = None
        configure_backends(config)

    # ------------------------------------------------------------------ loading
    def load(self):
        if self.live_text and self.encoder is None:
            self._load_encoder()
        if self.model is None:
            spec, ckpt = self.spec, self.ckpt
            self.model = FastFrames.from_pretrained(
                self.config, ckpt / spec.wan_dir, ckpt / spec.dit, ckpt / spec.refiner, ckpt / spec.decoder,
                device=self.device, text_encoder=False)

    def _load_encoder(self):
        self.encoder = TextEncoder(self.ckpt / self.spec.wan_dir).to(self.device, dtype=torch.bfloat16)

    def _embed_path(self, prompt):
        return self.embed_dir / f"{hashlib.sha256(prompt.encode()).hexdigest()[:24]}.pt"

    def cached(self, prompt):
        """The prompt's embedding if it is in the memory or disk cache, else ``None``."""
        if prompt not in self.embeds and self._embed_path(prompt).exists():
            self.embeds[prompt] = torch.load(self._embed_path(prompt), map_location=self.device, weights_only=True)
        return self.embeds.get(prompt)

    @torch.inference_mode()
    def encode(self, prompts):
        """Embeddings for ``prompts``; encodes the ones not cached yet."""
        todo = [p for p in dict.fromkeys(prompts) if self.cached(p) is None]
        if todo:
            swapped = self.encoder is None
            if swapped:  # not enough memory for both: swap the video model out while umT5 runs
                self.model = None
                release(self.device)
                self._load_encoder()
            for prompt in todo:
                embeds = self.encoder([prompt])["prompt_embeds"]
                self.embeds[prompt] = embeds
                self.embed_dir.mkdir(parents=True, exist_ok=True)
                torch.save(embeds.cpu(), self._embed_path(prompt))
            sync(self.device)
            if swapped:
                self.encoder = None
                release(self.device)
                self.load()
        return [self.embeds[p] for p in prompts]

    @torch.inference_mode()
    def encode_pixels(self, images):
        """Pattern images ``[N, 480, 832, 3]`` uint8 -> latents ``[N, 1, 1, 16, 60, 104]`` (each a still frame).

        Uses the Wan VAE encoder, which generation itself does not need; it is loaded, used and freed.
        """
        from fastframes.wan.vae import VideoVAE
        vae = VideoVAE(self.ckpt / self.spec.wan_dir / "Wan2.1_VAE.pth").to(self.device)
        out = []
        for image in images:
            pixel = (image.float() / 127.5 - 1).permute(2, 0, 1)[None, :, None].to(self.device)
            out.append(vae.encode_to_latent(pixel).to(torch.bfloat16))
        del vae
        release(self.device)
        return out

    # ------------------------------------------------------------------ rollout
    @torch.inference_mode()
    def rollout(self, embeds, seed, on_chunk, next_embeds=None, should_stop=None, verbose=False, recache=0):
        """Generate one clip, calling ``on_chunk(frame, pixels, seconds, mps_gb)`` per latent frame.

        ``pixels`` is ``[n, H, W, 3]`` uint8 on the CPU (1 frame for the first latent frame, then 4).
        ``next_embeds(frame)`` may return new prompt embeddings to condition this and later frames on.
        ``recache`` > 0 re-encodes that many of the most recent finished frames under the new prompt
        when it changes (one clean DiT pass each), so the history the next frames attend to already
        reflects it; 0 leaves the history as generated.
        Returns all frames ``[T, H, W, 3]``. Mirrors ``FastFrames.rollout`` (context="refiner").
        """
        self.load()
        model, cfg, device = self.model, self.config, self.device
        guard = RuntimeGuard(device, self.budget, cfg.num_frames, verbose)
        height, width = cfg.latent_size
        video = []
        try:
            with model.autocast():
                noise, transition = model._noise(seed)
                text_cache = model.dit.text_cache(embeds)
                kv_cache = allocate_kv_cache(model.dit, cfg.num_frames, model.frame_tokens, device=device)
                features, modulation, latents = [], [], []
                for frame in range(cfg.num_frames):
                    start = time.perf_counter()
                    if should_stop is not None and should_stop():
                        raise Stopped
                    new, hard = _unpack(next_embeds(frame) if next_embeds is not None else None)
                    if new is not None:
                        text_cache = model.dit.text_cache(new)
                        for past in range(max(0, frame - recache) if hard else frame, frame):
                            model._predict(latents[past], 0.0, past, text_cache, kv_cache)
                    schedule = cfg.first_frame_timesteps if frame == 0 else cfg.timesteps
                    x = noise[:, frame:frame + 1]
                    for step, timestep in enumerate(schedule):
                        x0, feature, mod = model._predict(x, timestep, frame, text_cache, kv_cache)
                        if step + 1 < len(schedule):
                            next_t = torch.full((1,), schedule[step + 1], device=device, dtype=torch.float32)
                            eps = transition(step, frame)
                            x = model.scheduler.add_noise(x0.flatten(0, 1), eps, next_t).unflatten(0, x0.shape[:2])
                    features.append(feature)
                    latents.append(x0)
                    modulation.append(mod)
                    if frame == 0:
                        model._predict(x0, 0.0, frame, text_cache, kv_cache)
                    else:
                        model._refine(x0, frame, kv_cache)
                    # The pixel decoder is causal with a 6-frame look-back, so decoding the last
                    # DECODER_CONTEXT latent frames reproduces the full-clip decode exactly.
                    window = slice(max(0, frame + 1 - DECODER_CONTEXT), frame + 1)
                    feats, mods = torch.cat(features[window], dim=1), torch.cat(modulation[window], dim=1)
                    grid = torch.tensor([[mods.shape[1], height // 2, width // 2]], device=device, dtype=torch.long)
                    with torch.autocast(device.type if hasattr(device, "type") else device, dtype=torch.bfloat16):
                        pixels = model.decoder(feats, mods, grid)
                    pixels = to_uint8(pixels[0, -(1 if frame == 0 else 4):]).cpu()
                    guard.on_frame(frame)
                    video.append(pixels)
                    on_chunk(frame, pixels, time.perf_counter() - start, guard.peak)
        finally:
            del model
            release(device)
        return torch.cat(video)

    @torch.inference_mode()
    def rollout_endless(self, embeds, seed, on_chunk, next_embeds=None, should_stop=None, window=None,
                        anchor=True, recache=0, max_frames=MAX_ENDLESS_FRAMES, verbose=False, exact_context=False,
                        reanchor=None, fx=None, on_latent=None):
        """Generate until ``should_stop()`` (or ``max_frames``) with a sliding-window KV cache.

        The cache holds the last ``window`` latent frames (at most the clip length the memory
        preflight approved), in chronological order; when it is full the oldest frame is evicted,
        so memory and per-frame time stay flat. ``anchor`` keeps the very first frame in the cache
        forever; ``reanchor(frame)`` returning true re-pins the newest frame instead.
        ``exact_context`` writes each finished frame's cache entry with a clean DiT pass
        instead of the KV refinement network (slower, closer to the teacher). Frames keep their true temporal position for RoPE, which only depends on offsets.
        ``on_chunk`` and ``next_embeds`` are as in ``rollout``. Returns the number of latent frames.

        ``fx(frame)`` returns a dict of experimental controls, all optional:

        * ``deep``: ``(embeddings, layer)`` - DiT blocks from ``layer`` on read these embeddings
          instead of the main ones (a different prompt at different depths);
        * ``clock_rate`` / ``clock_jump``: how far the temporal (RoPE) position advances per frame
          (1 normal, 0 frozen, negative backwards) and a one-off jump;
        * ``feedback``: ``{"steps": [t0, ...], "zoom", "rotate", "dx", "dy"}`` - start the frame from
          the previous frame's latent, warped and re-noised to ``t0``, instead of from pure noise;
          with ``source`` (an image latent) and ``mix`` 0..1 it starts from that image instead;
        * ``memory``: an image latent ``[1, 1, 16, 60, 104]`` planted in the pinned cache slot, as if
          it were the frame the run started from; or ``(latent, pressure)`` with pressure 0..1 (a
          number or a ``[60, 104]`` map), which plants the newest frame moved that far towards it;
          or ``{"image", "pressure", "digest": timestep, "fold": {...}}`` - with ``digest`` the model
          redraws the mix before it is remembered (under ``embeds`` if given, else the scene's
          words), and with no image the newest frame, folded (see ``fold``), is its own reference;
          ``region`` (a ``[60, 104]`` map) keeps the redrawing inside one part of the frame;
          ``fresh`` (a seed, or ``{a, b, t}`` for a point between two seeds) makes the reference a new
          first frame drawn from it;
        * ``region``: ``(embeddings, mask)`` - a pattern ``[30, 52]`` in 0..1 (one value per image
          token); where it is 1 the picture reads these embeddings instead of the main ones;
        * ``shape``: reshapes the half-finished frame between the two denoising steps, so a pattern
          shows on exactly this frame (see ``reshape``): ``bend`` displaces it like a ripple in
          water, ``lift`` adds a latent offset (a band of light), ``pull`` drags it towards a
          pattern image's latent. ``ghost`` (same form as ``pull``) leaves the frame as drawn but
          changes how it is remembered, so the image seeps into the frames that follow.
        """
        self.load()
        model, cfg, device = self.model, self.config, self.device
        window = max(2, min(window or DEFAULT_WINDOW, cfg.num_frames))
        guard = RuntimeGuard(device, self.budget, max_frames, verbose)
        height, width = cfg.latent_size
        tokens = model.frame_tokens
        generator = torch.Generator(device=device).manual_seed(int(seed))
        shape = (1, 1, 16, height, width)

        def randn():
            return torch.randn(shape, generator=generator, device=device, dtype=torch.bfloat16)

        frame = 0
        try:
            with model.autocast():
                main_cache = text_cache = model.dit.text_cache(embeds)
                deep_embeds, deep_cache, deep_layer = None, None, 0
                region_embeds, region_cache = None, None
                clock = 0.0                    # temporal position the next frame claims
                word_caches = {}               # text caches for memories redrawn under other words
                kv_cache = allocate_kv_cache(model.dit, window, tokens, device=device)
                cached = []                    # (temporal position, clean latent) per cache slot, oldest first
                features, modulation = [], []  # last DECODER_CONTEXT frames, for the causal pixel decoder
                while frame < max_frames:
                    start = time.perf_counter()
                    if should_stop is not None and should_stop():
                        break
                    if len(cached) == window:  # evict the oldest frame (after the anchor, if pinned)
                        first = 1 if anchor else 0
                        for layer in kv_cache:
                            for name in ("k", "v"):
                                tensor = layer[name]
                                tensor[:, first * tokens:(window - 1) * tokens] = \
                                    tensor[:, (first + 1) * tokens:].clone()
                        cached.pop(first)
                    slot = len(cached)
                    if anchor and cached and reanchor is not None and reanchor(frame):
                        # Pin the newest finished frame instead of the first one: the piece
                        # now holds on to where it has drifted, not where it started.
                        newest = len(cached) - 1
                        if newest > 0:
                            for layer in kv_cache:
                                for name in ("k", "v"):
                                    layer[name][:, :tokens] = layer[name][:, newest * tokens:(newest + 1) * tokens]
                            cached[0] = cached[newest]
                    controls = (fx(frame) if fx is not None else None) or {}
                    new, hard = _unpack(next_embeds(frame) if next_embeds is not None else None)
                    if new is not None:
                        main_cache = model.dit.text_cache(new)
                    memory = controls.get("memory")
                    if memory is not None and anchor and cached:
                        # Plant an image in the pinned slot: the model now remembers it as the frame
                        # everything grew from, and keeps drifting back towards it.
                        past = cached[-1][0]
                        digest, words, only, steady = None, main_cache, None, None
                        if isinstance(memory, dict):   # {"image", "pressure", "digest": timestep}
                            digest = memory.get("digest")
                            steady = memory.get("steady")
                            only = memory.get("region")
                            if memory.get("embeds") is not None:   # redraw it under other words
                                key = id(memory["embeds"])
                                if key not in word_caches:
                                    word_caches[key] = model.dit.text_cache(memory["embeds"])
                                words = word_caches[key]
                            image = memory.get("image")
                            if memory.get("fresh") is not None:
                                # Another draw of the same subject: a whole first frame from its own seed,
                                # under the words in force. Each seed is a different individual.
                                draw = memory["fresh"]
                                if isinstance(draw, dict):
                                    # Somewhere between two seeds: every noise the draw uses is a mix of the
                                    # two seeds' noises (a quarter-turn mix, which keeps noise looking like
                                    # noise), so each step along the way is a whole individual of its own.
                                    one = torch.Generator(device=device).manual_seed(int(draw["a"]))
                                    two = torch.Generator(device=device).manual_seed(int(draw["b"]))
                                    turn = float(draw["t"]) * math.pi / 2

                                    def roll():
                                        a = torch.randn(shape, generator=one, device=device, dtype=torch.float32)
                                        b = torch.randn(shape, generator=two, device=device, dtype=torch.float32)
                                        return (math.cos(turn) * a + math.sin(turn) * b).to(torch.bfloat16)
                                else:
                                    dice = torch.Generator(device=device).manual_seed(int(draw))
                                    roll = lambda: torch.randn(shape, generator=dice, device=device,   # noqa: E731
                                                               dtype=torch.bfloat16)
                                x, steps = roll(), cfg.first_frame_timesteps
                                for step, timestep in enumerate(steps):
                                    image = model._predict(x, timestep, past, words, kv_cache, slot=0)[0]
                                    if step + 1 < len(steps):
                                        level = torch.full((1,), steps[step + 1], device=device, dtype=torch.float32)
                                        x = model.scheduler.add_noise(image.flatten(0, 1), roll().flatten(0, 1), level)
                                        x = x.unflatten(0, image.shape[:2])
                            elif image is None:        # no image: the picture eats a folded copy of itself
                                image = fold(cached[-1][1], **(dict(mirror="x") if memory.get("fold") is None else memory["fold"]))
                            memory = (image, memory.get("pressure", 1.0))
                            if self.tap:
                                self.tap(frame, "newest", cached[-1][1]), self.tap(frame, "mask", image), self.tap(frame, "pressure", memory[1])
                        if isinstance(memory, tuple):  # (image, pressure): mix it into the picture as it is now
                            memory = reshape(cached[-1][1], dict(pull=memory))
                            if self.tap:
                                self.tap(frame, "mix", memory)
                        if digest:
                            # Let the model redraw the mix before it is remembered: bury it in noise and
                            # denoise it under the scene's words, so what is planted is the model's own
                            # reading of the image, not the image.
                            level = torch.full((1,), float(digest), device=device, dtype=torch.float32)
                            grain = randn()
                            if steady is not None:     # the same noise every time, so only the reference changes
                                grain = torch.randn(shape, generator=torch.Generator(device=device).manual_seed(
                                    int(steady)), device=device, dtype=torch.bfloat16)
                            buried = model.scheduler.add_noise(memory.flatten(0, 1), grain.flatten(0, 1), level)
                            if self.tap:
                                self.tap(frame, "buried", buried.unflatten(0, memory.shape[:2]))
                            memory = model._predict(buried.unflatten(0, memory.shape[:2]), float(digest), past,
                                                    words, kv_cache, slot=0)[0]
                            if only is not None:       # keep the redrawing inside one part of the frame
                                memory = reshape(cached[-1][1], dict(pull=(memory, only)))
                        if self.tap:
                            self.tap(frame, "planted", memory)
                        model._predict(memory, 0.0, past, main_cache, kv_cache, slot=0)
                        cached[0] = (past, memory)
                    deep = controls.get("deep")
                    if deep is None:
                        deep_embeds = deep_cache = None
                    else:
                        if deep[0] is not deep_embeds:
                            deep_embeds, deep_cache = deep[0], model.dit.text_cache(deep[0])
                        deep_layer = max(0, min(len(main_cache), int(deep[1])))
                    text_cache = main_cache if deep_cache is None else main_cache[:deep_layer] + deep_cache[deep_layer:]
                    region = controls.get("region")
                    if region is not None:
                        if region[0] is not region_embeds:
                            region_embeds, region_cache = region[0], model.dit.text_cache(region[0])
                        mask = torch.as_tensor(region[1], dtype=torch.float32).clamp(0, 1)
                        mask = mask.to(device).reshape(1, tokens, 1, 1)
                        text_cache = [dict(main, alt_k=alt["k"], alt_v=alt["v"], mask=mask)
                                      for main, alt in zip(text_cache, region_cache)]
                    # The clock wraps, so a run is not limited by the position table; the wrap
                    # (like any jump) shows up as a brief glitch and a fresh composition.
                    clock = (clock + controls.get("clock_jump", 0)) % POSITIONS
                    position = int(round(clock)) % POSITIONS
                    clock += controls.get("clock_rate", 1.0)
                    if new is not None:
                        for index in range(max(0, slot - recache) if hard else slot, slot):
                            past, latent = cached[index]
                            model._predict(latent, 0.0, past, text_cache, kv_cache, slot=index)
                    schedule = cfg.first_frame_timesteps if frame == 0 else cfg.timesteps
                    x = randn()
                    feedback = controls.get("feedback")
                    if feedback and cached:
                        schedule = tuple(feedback.get("steps") or (937.0, 833.0))
                        source = cached[-1][1]
                        if feedback.get("source") is not None:  # paint from an image, mixed with the last frame
                            mix = float(feedback.get("mix", 1.0))
                            source = (source.float() + mix * (feedback["source"].float() - source.float())).to(source.dtype)
                        source = warp(source, feedback.get("zoom", 1.0), feedback.get("rotate", 0.0),
                                      feedback.get("dx", 0.0), feedback.get("dy", 0.0))
                        first_t = torch.full((1,), schedule[0], device=device, dtype=torch.float32)
                        x = model.scheduler.add_noise(source.flatten(0, 1), x.flatten(0, 1), first_t)
                        x = x.unflatten(0, source.shape[:2])
                    guide = controls.get("shape")
                    for step, timestep in enumerate(schedule):
                        if self.tap:
                            self.tap(frame, f"noise{step}", x)
                        x0, feature, mod = model._predict(x, timestep, position, text_cache, kv_cache, slot=slot)
                        if self.tap:
                            self.tap(frame, f"pass{step}", x0)
                        if step + 1 < len(schedule):
                            if guide is not None:
                                x0 = reshape(x0, guide)
                            next_t = torch.full((1,), schedule[step + 1], device=device, dtype=torch.float32)
                            x = model.scheduler.add_noise(x0.flatten(0, 1), randn().flatten(0, 1), next_t)
                            x = x.unflatten(0, x0.shape[:2])
                    if guide is not None and guide.get("ghost") is not None:
                        # The frame is already drawn; this changes only how it is remembered.
                        x0 = reshape(x0, dict(pull=guide["ghost"]))
                    if frame == 0 or exact_context:
                        model._predict(x0, 0.0, position, text_cache, kv_cache, slot=slot)
                    else:
                        model._refine(x0, slot, kv_cache)  # _refine only uses the index as a cache slot
                    cached.append((position, x0))
                    if on_latent is not None:      # the finished frame as the model holds it (for snapshots)
                        on_latent(frame, x0)
                    features, modulation = (features + [feature])[-DECODER_CONTEXT:], \
                        (modulation + [mod])[-DECODER_CONTEXT:]
                    feats, mods = torch.cat(features, dim=1), torch.cat(modulation, dim=1)
                    grid = torch.tensor([[mods.shape[1], height // 2, width // 2]], device=device, dtype=torch.long)
                    with torch.autocast(device.type if hasattr(device, "type") else device, dtype=torch.bfloat16):
                        pixels = model.decoder(feats, mods, grid)
                    pixels = to_uint8(pixels[0, -(1 if frame == 0 else 4):]).cpu()
                    guard.on_frame(frame)
                    on_chunk(frame, pixels, time.perf_counter() - start, guard.peak)
                    frame += 1
        finally:
            del model
            release(device)
        return frame
