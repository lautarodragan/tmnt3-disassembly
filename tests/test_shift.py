"""The shifted build (tools/shift.py) against the normal one, side by side.

`make shift-test` builds build/shift/ (the shifted ROM and its normal
twin, both with -D VERIFY) and runs this file: every scenario runs on both
ROMs at once (tools/shift_check.py: lag-free, the same random numbers, the
same inputs) and the pictures (every 4 frames) and the APU writes (every
frame) must stay the same. A reference written as a number shows as a
wrong tile, sprite, palette or sound, or as a game that goes another way.

    SHIFT_DIR=build/shift_x python3 -m pytest tests/test_shift.py
    SHIFT_TEST=1 SHIFT_PLAY_FRAMES=40000 python3 -m pytest tests/test_shift.py -k play

Skipped unless SHIFT_TEST or SHIFT_DIR is set (it takes about 15 minutes;
`make emu-test` leaves it out), or when there is no shifted build or core.
"""
import os

import pytest

from tools import shift_check
from tools.emu import plays

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# power-on to the second attract demo; each stage from its start
SCENARIOS = [("attract", 4000)] + [("stage%d" % s, 1500) for s in range(1, 9)]
# the plays of tools/emu/plays.py, cut to SHIFT_PLAY_FRAMES game frames
PLAY_FRAMES = int(os.environ.get("SHIFT_PLAY_FRAMES", "6000"))
PLAYS = sorted(plays.PLAYS)


@pytest.fixture(scope="module")
def roms(request, core):
    if not (os.environ.get("SHIFT_TEST") or os.environ.get("SHIFT_DIR")):
        pytest.skip("the shift comparison runs with make shift-test (SHIFT_TEST=1)")
    d = os.environ.get("SHIFT_DIR") or os.path.join(ROOT, "build", "shift")
    rom, base = os.path.join(d, "tmnt3.nes"), os.path.join(d, "base", "tmnt3.nes")
    if not (os.path.exists(rom) and os.path.exists(base)):
        pytest.skip("no shifted build in %s (make shift-build)" % d)
    return base, rom


@pytest.mark.parametrize("name,frames", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_scenario(roms, name, frames):
    r = shift_check.check(roms[0], roms[1], name, frames)
    assert r is None, r


@pytest.mark.parametrize("name", PLAYS)
def test_play(roms, name):
    r = shift_check.check(roms[0], roms[1], name, PLAY_FRAMES)
    assert r is None, r
