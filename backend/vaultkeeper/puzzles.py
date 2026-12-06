"""Frostbyte's puzzles: made fresh on the server every time, the answer never leaves it.

Each puzzle is a picture a grown-up can solve in under a minute. ``make`` returns
``(public, answer)``: ``public`` is what the browser draws, ``answer`` stays in the database.
"""

from __future__ import annotations

import random

rng = random.SystemRandom()

SHAPES = ["circle", "square", "triangle", "star", "diamond"]
COLORS = ["#ff5a6e", "#3ddc97", "#5aa2ff", "#ffcb3d", "#c77dff"]
EMOJI = ["🎁", "⭐", "🔔", "🎄", "⛄", "🍪", "🦌"]
WORDS = {
    "en": [
        "SNOWFLAKE",
        "SLEIGH",
        "REINDEER",
        "CHIMNEY",
        "PRESENT",
        "MITTENS",
        "LANTERN",
        "GINGERBREAD",
        "FIRESIDE",
        "TINSEL",
    ],
    "de": [
        "SCHNEEFLOCKE",
        "SCHLITTEN",
        "RENTIER",
        "KAMIN",
        "GESCHENK",
        "LATERNE",
        "LEBKUCHEN",
        "KERZE",
        "TANNENBAUM",
        "NIKOLAUS",
    ],
}
KINDS = ["sequence", "oddone", "count", "balance", "cipher"]


def _sequence(hard: bool) -> tuple[dict, int]:
    """Shapes repeat every 3 steps and colours every 2 (every 4 when hard). What comes next?"""
    shapes = rng.sample(SHAPES, 3)
    colors = rng.sample(COLORS, 4 if hard else 2)
    shown = 7 if hard else 5
    item = lambda i: {"s": shapes[i % 3], "c": colors[i % len(colors)]}  # noqa: E731
    answer = item(shown)
    options = [answer]
    while len(options) < 4:
        wrong = {"s": rng.choice(shapes + [s for s in SHAPES if s not in shapes][:1]), "c": rng.choice(COLORS)}
        if wrong not in options:
            options.append(wrong)
    rng.shuffle(options)
    return {"kind": "sequence", "items": [item(i) for i in range(shown)], "options": options}, options.index(answer)


def _oddone(hard: bool) -> tuple[dict, int]:
    """A grid of one colour; a single tile is a little lighter. Tap it."""
    hue = rng.randrange(360)
    cols, rows = (6, 5) if hard else (5, 4)
    odd = rng.randrange(cols * rows)
    step = 7 if hard else 11
    cells = [f"hsl({hue} 70% {58 + step if i == odd else 50}%)" for i in range(cols * rows)]
    return {"kind": "oddone", "cols": cols, "cells": cells}, odd


def _count(hard: bool) -> tuple[dict, int]:
    """Count the target in a scatter of look-alike things."""
    target = rng.choice(EMOJI)
    others = [e for e in EMOJI if e != target]
    n = rng.randrange(8, 12) if hard else rng.randrange(3, 8)
    pieces = [target] * n + [rng.choice(others) for _ in range(22 if hard else 16)]
    rng.shuffle(pieces)
    spots = [(c, r) for c in range(8) for r in range(5)]
    rng.shuffle(spots)
    scene = [
        {"e": e, "x": 6 + c * 12 + rng.randrange(-2, 3), "y": 10 + r * 20 + rng.randrange(-4, 5)}
        for e, (c, r) in zip(pieces, spots, strict=False)
    ]
    return {"kind": "count", "target": target, "scene": scene}, n


def _balance(hard: bool) -> tuple[dict, int]:
    """Two sums with pictures; what is the third worth?"""
    a, b = rng.sample(EMOJI, 2)
    va, vb = rng.randrange(2, 7), rng.randrange(1, 6)
    rows = [{"items": [a, a, a], "total": 3 * va}, {"items": [a, b, b], "total": va + 2 * vb}]
    ask = [a, b, b] if hard else [a, b]
    rows.append({"items": ask, "total": None})
    return {"kind": "balance", "rows": rows}, va + 2 * vb if hard else va + vb


def _cipher(hard: bool, lang: str) -> tuple[dict, str]:
    word = rng.choice(WORDS.get(lang, WORDS["en"]))
    shift = rng.randrange(2, 7)
    coded = "".join(chr((ord(ch) - 65 + shift) % 26 + 65) for ch in word)
    return {"kind": "cipher", "coded": coded, "shift": shift}, word


def make(*, lang: str = "en", hard: bool = False, avoid: str | None = None) -> tuple[dict, int | str]:
    """A fresh puzzle. ``avoid`` is the kind just shown, so the next one looks different."""
    kind = rng.choice([k for k in KINDS if k != avoid])
    public, answer = {
        "sequence": lambda: _sequence(hard),
        "oddone": lambda: _oddone(hard),
        "count": lambda: _count(hard),
        "balance": lambda: _balance(hard),
        "cipher": lambda: _cipher(hard, lang),
    }[kind]()
    return public, answer


def check(kind: str, answer, given) -> bool:
    if kind == "cipher":
        return "".join(ch for ch in str(given).upper() if ch.isalpha()) == answer
    try:
        return int(str(given).strip()) == int(answer)
    except (TypeError, ValueError):
        return False
