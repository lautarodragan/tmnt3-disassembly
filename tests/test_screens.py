"""Screenshots at fixed points compared against goldens, pixel for pixel.

The goldens were taken with the patched Mesen core from the original ROM.
A ROM rebuilt from the disassembly must match them exactly: the point of a
byte-identical disassembly is that nothing on screen changes.

On a mismatch the actual frame and a diff mask go to out/screens/.
"""
import os

import pytest
from PIL import Image, ImageChops

from tools.emu import game, retro

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDENS = os.path.join(HERE, "goldens")
OUT = os.path.join(os.path.dirname(HERE), "out", "screens")

# Power-on with no input: (name, frame).
ATTRACT = [
    ("title", game.FRAME_TITLE + 100),
    ("demo", game.FRAME_DEMO + 400),
]

# start_game(stage, players), then N frames: (name, stage, players, frames).
STAGES = [("stage%d_start" % s, s, 1, 120) for s in range(1, 9)] + [
    ("stage2_2p_start", 2, 2, 120),
]


def check(name, image, update):
    path = os.path.join(GOLDENS, name + ".png")
    if update:
        os.makedirs(GOLDENS, exist_ok=True)
        image.save(path)
        return
    if not os.path.exists(path):
        pytest.fail("no golden %s; run with --update-goldens" % path)
    golden = Image.open(path).convert("RGB")
    if golden.size != image.size:
        pytest.fail("%s: size %s, golden %s" % (name, image.size, golden.size))
    a, b = image.convert("RGB").tobytes(), golden.tobytes()
    if a != b:
        os.makedirs(OUT, exist_ok=True)
        image.save(os.path.join(OUT, name + ".actual.png"))
        diff = ImageChops.difference(image.convert("RGB"), golden).point(lambda v: 255 if v else 0)
        diff.save(os.path.join(OUT, name + ".diff.png"))
        bad = sum(1 for i in range(0, len(a), 3) if a[i:i + 3] != b[i:i + 3])
        pytest.fail("%s: %d pixels differ (see %s)" % (name, bad, OUT))


@pytest.fixture(scope="module")
def attract(rom, core):
    """One run from power-on, frames captured at every ATTRACT checkpoint."""
    c = retro.Console(rom, core=core)
    shots = {}
    for name, frame in sorted(ATTRACT, key=lambda x: x[1]):
        c.run(frame - c.frame_count)
        shots[name] = c.image()
    c.close()
    return shots


@pytest.mark.parametrize("name", [n for n, _ in ATTRACT])
def test_attract(attract, name, update_goldens):
    check(name, attract[name], update_goldens)


@pytest.mark.parametrize("name,stage,players,frames", STAGES, ids=[s[0] for s in STAGES])
def test_stage_start(rom, core, name, stage, players, frames, update_goldens):
    c = retro.Console(rom, core=core)
    game.start_game(c, stage=stage, players=players)
    c.run(frames)
    assert c.peek(game.STAGE) == stage - 1
    assert c.peek(game.PLAY_STATE) == game.PLAY_STATE_PLAYING
    check(name, c.image(), update_goldens)
    c.close()


def test_deterministic(rom, core):
    """Two power-ons give the same frame: the goldens depend on it."""
    frames = []
    for _ in range(2):
        c = retro.Console(rom, core=core)
        c.run(game.FRAME_DEMO + 400)
        frames.append(c.image().tobytes())
        c.close()
    assert frames[0] == frames[1]
