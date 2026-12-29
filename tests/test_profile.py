"""The cycle profiler (cores/patches/mesen-profile.patch, tools/emu/prof.py):
every cycle is attributed once, runs agree with the frame timing, and the
call tree starts at the NMI handler."""
import numpy as np
import pytest

from tools.emu import game, prof, retro


@pytest.fixture
def console(rom, core):
    c = retro.Console(rom, core=core)
    yield c
    c.close()


def test_profile_stage2_2p(console):
    c = console
    try:
        p = prof.Profiler(c)
    except RuntimeError as e:
        pytest.skip(str(e))
    game.start_game(c, stage=2, players=2)
    c.timing(True, idle=[game.IDLE_LOOP])
    c.frames()
    p.enable()
    c.hold("right", "b")
    c.hold("right", "b", port=1)
    c.run(600)
    p.enable(False)
    frames = c.frames()
    d = p.collect()
    # every executed cycle is in exactly one bin, and flat == self in total
    # (a run still open when the profiler was turned off is dropped, so
    # the bins can only miss the cycles of the last frame or two)
    total = sum(f.cycles for f in frames)
    binned = sum(s["cycles"] for s in d.stats)
    assert total - 2 * 29781 <= binned <= total
    for b in range(3):
        assert int(d.flat[b].sum()) == int(d.self_[b].sum()) == d.stats[b]["cycles"]
    # one run per game frame; lagged runs are the frames whose NMI did not
    # find the idle loop
    lo, hi = game.IDLE_LOOP
    lagged_frames = sum(1 for f in frames if not lo <= f.nmi_pc <= hi)
    runs = d.runs
    assert len(runs) + int((runs.nmis - 1).sum()) in range(len(frames) - 2, len(frames) + 1)
    assert abs(int(runs.lagged.sum()) - lagged_frames) <= 2
    # a run lags exactly when its work (minus the nested short-path NMI)
    # passes a frame
    demand = runs.cycles.astype(np.int64) - runs.nested_nmi
    assert demand[runs.lagged == 0].max() <= 29781
    if runs.lagged.any():
        assert demand[runs.lagged == 1].min() > 29781
    # the run log's outermost frames are all the NMI handler
    nmi = 0x1F * 0x2000 + (game.NMI_HANDLER & 0x1FFF)
    assert set(int(x) for x in d.runlog.callee[d.runlog.depth == 0]) == {nmi}
