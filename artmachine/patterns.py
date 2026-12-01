"""Moving patterns, as arrays of 0..1, used to cut and shape the picture.

Every function takes the output size ``(height, width)`` first, so the same pattern can be made
at image-token size (30 x 52, for ``region``), latent size (60 x 104) or pixel size (480 x 832,
for ``shape``). Coordinates run -1..1 vertically and about -1.73..1.73 horizontally.
"""
import numpy as np

ASPECT = 832 / 480


def coords(size):
    height, width = size
    y, x = np.meshgrid(np.linspace(-1, 1, height), np.linspace(-ASPECT, ASPECT, width), indexing="ij")
    return x, y


def wipe(size, progress, angle=0.0, soft=0.12, wobble=0.0):
    """A front crossing the frame: 0 ahead of it, 1 behind. ``angle`` 0 moves left to right, 90 top to bottom."""
    x, y = coords(size)
    a = np.radians(angle)
    along, across = x * np.cos(a) + y * np.sin(a), -x * np.sin(a) + y * np.cos(a)
    reach = ASPECT * abs(np.cos(a)) + abs(np.sin(a))
    front = (2 * progress - 1) * (reach + 2 * soft + wobble)
    front = front + wobble * np.sin(4 * across + 9 * progress)          # a rippled edge
    return 1 / (1 + np.exp(-(front - along) / (soft / 2)))


def ring(size, progress, centre=(0.0, 0.0), width=0.22):
    """One ring expanding from ``centre`` until it has left the frame."""
    x, y = coords(size)
    radius = np.hypot(x - centre[0], y - centre[1])
    reach = np.hypot(ASPECT + abs(centre[0]), 1 + abs(centre[1])) + width
    return np.exp(-((radius - progress * reach) / width) ** 2)


OUTLINES = dict(circle=(0, 0, 0), triangle=(3, 0, 0), diamond=(4, 0, 0), square=(4, 45, 0), pentagon=(5, 0, 0),
                hexagon=(6, 0, 0), star=(5, 0, 0.9), cross=(4, 0, 1.6), flower=(8, 0, 0.45))   # name -> sides, turn, star


def reach(size, centre=(0.0, 0.0), sides=0, turn=0.0, star=0.0):
    """How far each point is from ``centre``, measured in the outline's own shape: a point is inside an
    outline of radius r when its reach is under r. A circle by default; see ``circle`` for the rest."""
    x, y = coords(size)
    dx, dy = x - centre[0], y - centre[1]
    far = np.hypot(dx, dy)
    if sides:
        angle = np.arctan2(dy, dx) + np.pi / 2 - np.radians(turn)
        if star:
            far = far * (1 + star * (1 - np.cos(sides * angle)) / 2)
        else:
            part = 2 * np.pi / sides
            far = far * np.cos(np.mod(angle, part) - part / 2) / np.cos(part / 2)
    return far


def circle(size, radius, centre=(0.0, 0.0), width=0.22, sides=0, turn=0.0, star=0.0):
    """One outline of a given ``radius`` (in half-heights of the frame) around ``centre``.

    With ``sides`` it is a regular polygon with a corner pointing up, turned by ``turn`` degrees and measured to
    its corners; ``star`` pulls the middle of each side in towards the centre (0.9 gives a pointed star).
    """
    return np.exp(-((reach(size, centre, sides, turn, star) - radius) / width) ** 2)


def ripples(size, phase, centre=(0.0, 0.0), wavelength=0.5):
    """Concentric waves moving outwards as ``phase`` grows (1 = one wavelength)."""
    x, y = coords(size)
    radius = np.hypot(x - centre[0], y - centre[1])
    return 0.5 + 0.5 * np.cos(2 * np.pi * (radius / wavelength - phase))


def stripes(size, phase, angle=0.0, wavelength=0.7):
    """Parallel bands travelling across the frame as ``phase`` grows."""
    x, y = coords(size)
    a = np.radians(angle)
    return 0.5 + 0.5 * np.cos(2 * np.pi * ((x * np.cos(a) + y * np.sin(a)) / wavelength - phase))


def ring_bend(size, progress, centre=(0.0, 0.0), width=0.22, amount=0.08):
    """Displacement field ``[H, W, 2]`` of an expanding ring: the picture bulges where the ring is."""
    x, y = coords(size)
    dx, dy = x - centre[0], y - centre[1]
    radius = np.hypot(dx, dy) + 1e-6
    push = -amount * ring(size, progress, centre, width)
    return np.stack([push * dx / radius / ASPECT, push * dy / radius], axis=-1)


def wave_bend(size, phase, angle=0.0, wavelength=0.7, amount=0.04, envelope=None):
    """Displacement field of parallel waves travelling across the frame (optionally inside ``envelope``)."""
    x, y = coords(size)
    a = np.radians(angle)
    push = amount * np.sin(2 * np.pi * ((x * np.cos(a) + y * np.sin(a)) / wavelength - phase))
    if envelope is not None:
        push = push * envelope
    return np.stack([push * np.cos(a) / ASPECT, push * np.sin(a)], axis=-1)


def band(size, progress, angle=0.0, width=0.25):
    """A single bar crossing the frame (the moving edge of ``wipe``)."""
    x, y = coords(size)
    a = np.radians(angle)
    along = x * np.cos(a) + y * np.sin(a)
    reach = ASPECT * abs(np.cos(a)) + abs(np.sin(a)) + width
    return np.exp(-((along - (2 * progress - 1) * reach) / width) ** 2)
