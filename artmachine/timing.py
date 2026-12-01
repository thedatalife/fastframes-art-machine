"""The film's clock, and the few things done to finished frames.

The model draws one latent frame for every four video frames: 16 video frames a second, 4 latent frames a second.
Latent frame ``f`` (from 1) is on screen for video frames ``4f - 3 .. 4f``.
"""
import subprocess

import numpy as np

FPS, SR = 16, 44100
LATENT = (60, 104)                        # the model's own picture size, in latent cells
FADE_IN, FADE_OUT = 24, 56                # video frames


def vf(frame):
    """Video frame on which latent frame ``frame`` first shows."""
    return max(0, 4 * int(frame) - 3)


def lf(seconds):
    """The latent frame showing at a time in the track."""
    return int(round((16 * seconds + 3) / 4))


def timeline(scenes):
    """Per latent frame, the weight of each scene; and the frame each scene starts on.

    A scene blends into the next over its last ``morph`` frames. With ``lean`` it only leans that far
    towards the next scene and then cuts to it.
    """
    starts, frame = [], 0
    for scene in scenes:
        starts.append(frame)
        frame += scene["frames"]
    rows = [[0.0] * len(scenes) for _ in range(frame)]
    for i, scene in enumerate(scenes):
        end = starts[i] + scene["frames"]
        morph = scene.get("morph", 16) if i + 1 < len(scenes) else 0
        for f in range(starts[i], end):
            k = f - (end - morph)
            if morph and k >= 0:
                t = (k + 1) / morph
                t = scene["lean"] * k / morph if "lean" in scene else t * t * (3 - 2 * t)
                rows[f][i], rows[f][i + 1] = 1 - t, t
            else:
                rows[f][i] = 1.0
    return rows, starts


def mux(video, audio, output):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-i", str(audio), "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(output)], check=True)


def effects(pixels, start, post):
    """Apply the hits to decoded frames ``[N, H, W, 3]`` (uint8); ``start`` is the first frame's index."""
    import torch
    import torch.nn.functional as F

    out = pixels.float() / 255
    height, width = out.shape[1:3]
    rows = torch.arange(height, dtype=torch.float32).view(1, height, 1)
    for i in range(len(out)):
        p = start + i
        zoom, flash, split, shimmer = (float(post[k][p]) for k in ("zoom", "flash", "split", "shimmer"))
        if max(zoom, flash, split, shimmer) <= 0:
            continue
        image = out[i].permute(2, 0, 1)[None]
        if zoom > 0.001 or shimmer > 0.2:
            scale = 1 / (1 + zoom)
            theta = torch.tensor([[[scale, 0, 0], [0, scale, 0]]], dtype=torch.float32)
            grid = F.affine_grid(theta, image.shape, align_corners=False)
            if shimmer > 0.2:  # alternate bands of rows slide sideways
                grid[..., 0] += shimmer * 2 / width * torch.sin(2 * np.pi * rows / 8 + 1.7 * p)
            image = F.grid_sample(image, grid, mode="bilinear", padding_mode="reflection", align_corners=False)
        if split > 0.5:  # red slides right, blue slides left
            k = int(round(split))
            red = torch.cat([image[:, :1, :, :1].expand(-1, -1, -1, k), image[:, :1, :, :-k]], dim=3)
            blue = torch.cat([image[:, 2:, :, k:], image[:, 2:, :, -1:].expand(-1, -1, -1, k)], dim=3)
            image = torch.cat([red, image[:, 1:2], blue], dim=1)
        if flash > 0.01:
            image = image * (1 + 0.9 * flash) + 0.08 * flash
        out[i] = image[0].permute(1, 2, 0)
    return (out.clamp(0, 1) * 255).round().to(torch.uint8)
