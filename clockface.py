"""Measure two contrasting clock hands on an upright, circular analog dial."""
from __future__ import annotations

import re

import numpy as np
from PIL import Image


def _components(mask):
    """Eight-connected components of an already thresholded diagram."""
    work = np.pad(mask, 1)
    for row, col in zip(*np.nonzero(work)):
        if not work[row, col]:
            continue
        work[row, col] = False
        pixels = [(int(row), int(col))]
        for y, x in pixels:
            for j in (y-1, y, y+1):
                for i in (x-1, x, x+1):
                    if work[j, i]:
                        work[j, i] = False
                        pixels.append((j, i))
        if len(pixels) >= 25:
            yield np.asarray(pixels, dtype=float).T - 1


def _dial(mask):
    found = []
    for y, x in _components(mask):
        w, h = np.ptp(x), np.ptp(y)
        if min(w, h) < 80 or abs(w-h) > .04 * max(w, h):
            continue
        cx, cy = x.min()+w/2, y.min()+h/2
        radii = np.hypot(x-cx, y-cy)
        radius = np.median(radii)
        if np.mean(abs(radii-radius) < .06*radius) < .90:
            continue
        # Require a closed rim rather than an arc or a circular arrangement of text.
        angles = np.arctan2(y-cy, x-cx)
        if np.histogram(angles, 90, (-np.pi, np.pi))[0].min() > 0:
            found.append((cx, cy, radius))
    return found[0] if len(found) == 1 else None


def _hands(mask, cx, cy, radius):
    y, x = np.nonzero(mask)
    x, y = (x-cx)/radius, (cy-y)/radius
    distance = np.hypot(x, y)
    if distance.min() > .04:
        return None
    # Ignore the pivot, rim, hour marks and numerals.
    band = (distance >= .20) & (distance <= .695)
    x, y, distance = x[band], y[band], distance[band]
    if not distance.size:
        return None
    angles = np.degrees(np.arctan2(x, y)) % 360
    order = np.argsort(angles)
    gaps = np.diff(np.r_[angles[order], angles[order[0]]+360])
    cuts = np.flatnonzero(gaps > 10)
    if cuts.size != 2:
        return None
    i, j = cuts + 1
    hands = []
    for group in (order[i:j], np.r_[order[j:], order[:i]]):
        if len(group) < 8:
            return None
        dx, dy, r = x[group], y[group], distance[group]
        theta = np.arctan2(dx.sum(), dy.sum())
        cross = dx*np.cos(theta)-dy*np.sin(theta)
        length = r.max()
        if (length < .33 or r.min() > .25 or np.max(np.diff(np.sort(r))) > .065
                or np.max(abs(cross)) > .105):
            return None
        hands.append((length, np.degrees(theta) % 360))
    (short, hour), (long, minute) = sorted(hands)
    if long < .49 or long < 1.18*short:
        return None
    return hour, minute


def read_clock(image: Image.Image, choices: list[str]) -> tuple[list[str], str] | None:
    """Return a unique 12-hour choice only if both measured angles support it."""
    if not 2 <= len(choices) <= 26:
        return None
    times = []
    for option in choices:
        match = re.fullmatch(r"(0?[1-9]|1[0-2])\s*:\s*([0-5]\d)", option.strip())
        if not match:
            return None
        times.append(tuple(map(int, match.groups())))
    gray = image.convert("L")
    gray.thumbnail((1100, 1100))
    mask = np.asarray(gray) < 160
    if mask.sum() > 65000:
        return None
    dial = _dial(mask)
    if dial is None:
        return None
    angles = _hands(mask, *dial)
    if angles is None:
        return None
    hour, minute = angles

    def error(actual, expected):
        return abs((actual-expected+180) % 360-180)

    # The hour hand advances half a degree per minute.
    matches = [i for i, (h, m) in enumerate(times)
               if error(hour, 30*h+.5*m) <= 3 and error(minute, 6*m) <= 2.5]
    if len(matches) != 1:
        return None
    note = f"Hand angles clockwise from 12, hour {hour:.1f} deg, minute {minute:.1f} deg"
    return [chr(65 + matches[0])], note
