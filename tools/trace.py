"""Coverage tracer: plays TMNT III many ways with the CDL on, merges the
logs and writes cdl/tmnt3.cdl (+ .json sidecar). Format: docs/cdl-format.md.

    python3 -m tools.trace                    # all scenarios, merged into cdl/
    python3 -m tools.trace --list
    python3 -m tools.trace attract play_stage2_2p -j 4
    python3 -m tools.trace --fresh            # don't merge with the existing CDL
    python3 -m tools.trace --quick            # plays cut to 3000 game frames

Each scenario runs in its own process (cores are process-wide singletons),
starts from power-on and returns its own CDL; the results are OR-merged into
the committed one, so coverage only ever grows. Everything is deterministic:
random inputs come from seeded generators.

Scenarios: the attract mode, the title menu, the pause, game over (no
cheats), and every scripted play of tools/emu/plays.py as play_<name>.
"""
import argparse
import multiprocessing
import os
import random
import sys
import time

from tools.emu import cdl as C
from tools.emu import game, plays, retro
from tools.emu.rom import rom_path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "cdl", "tmnt3.cdl")


def sc_attract(c):
    """Power-on, no input: logos, title, attract demos."""
    c.run(12000)


def sc_title_menu(c):
    """Title menu: Select through the entries, 2 TURTLES B, turtle select
    with both pads moving around."""
    c.run(game.FRAME_TITLE)
    for _ in range(5):
        c.press("select", frames=3, after=12)
    c.press("start", frames=3, after=200)
    rng = random.Random(3)
    for _ in range(40):
        port = rng.randint(0, 1)
        c.press(rng.choice(["left", "right", "up", "down"]), frames=3, after=10, port=port)
    c.press("start", frames=3, after=30)
    c.press("start", frames=3, after=30, port=1)
    c.run(4000)          # the intro story without skipping it


def sc_pause(c):
    """Pause/unpause in stage 1."""
    game.start_game(c)
    rng = random.Random(4)
    for _ in range(20):
        c.hold(*rng.choice(plays.MOVES))
        c.run(rng.randint(30, 90))
        c.press("start", frames=3, after=60)
        c.press("select", frames=3, after=20)
        c.press("start", frames=3, after=20)


def sc_gameover(c):
    """Stage 1 without cheats: the turtles die, turtle re-select, game over."""
    game.start_game(c)
    rng = random.Random(5)
    for i in range(1500):
        c.hold(*rng.choice([("left",), ("up",), ("down",), ()]))
        c.run(20)
        if i % 10 == 0:
            c.press("start", frames=3, after=5)
            c.press("right", frames=3, after=5)
            c.press("a", frames=3, after=5)


SCENARIOS = {"attract": sc_attract, "title_menu": sc_title_menu, "pause": sc_pause,
             "gameover": sc_gameover}

QUICK_FRAMES = 3000


def _play(play):
    def run(c):
        p = play
        if os.environ.get("TMNT3_TRACE_QUICK"):
            p = plays.Play(play.name, play.stage, min(play.frames, QUICK_FRAMES), play.seed,
                           players=play.players, menu=play.menu, stop_at_stage=play.stop_at_stage,
                           aim=play.aim, scroll=play.scroll)
        for _ in plays.run(c, p, every=1000):
            pass
        return "stage %d at the end" % (c.peek(game.STAGE) + 1)
    run.__name__ = "play_" + play.name
    run.__doc__ = "Scripted play %s (tools/emu/plays.py), up to %d game frames" % (
        play.name, play.frames)
    return run


for _p in plays.PLAYS.values():
    SCENARIOS["play_" + _p.name] = _play(_p)


def run_scenario(name, rom=None, quick=False):
    if quick:
        os.environ["TMNT3_TRACE_QUICK"] = "1"
    t = time.time()
    c = retro.Console(rom or rom_path())
    c.cdl_enable()
    c.cdl_clear()
    info = SCENARIOS[name](c) or ""
    snap = c.cdl_snapshot()
    frames = c.frame_count
    snap.scenarios[name] = frames
    c.close()
    return name, snap, frames, time.time() - t, info


def _worker(args):
    return run_scenario(*args)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios", nargs="*")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--fresh", action="store_true", help="ignore the existing CDL")
    ap.add_argument("--quick", action="store_true", help="plays cut to %d game frames" % QUICK_FRAMES)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--rom", default=None)
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    args = ap.parse_args(argv)
    if args.list:
        for k, f in SCENARIOS.items():
            print("%-22s %s" % (k, (f.__doc__ or "").strip().splitlines()[0]))
        return 0
    names = args.scenarios or list(SCENARIOS)
    for n in names:
        if n not in SCENARIOS:
            raise SystemExit("unknown scenario %s (see --list)" % n)
    rom = rom_path(args.rom)
    merged = None
    if not args.fresh and os.path.exists(args.out):
        merged = C.Cdl.load(args.out)
    with multiprocessing.get_context("spawn").Pool(max(1, args.jobs)) as pool:
        for name, snap, frames, dt, info in pool.imap_unordered(
                _worker, [(n, rom, args.quick) for n in names]):
            before = merged.coverage() if merged else None
            merged = snap if merged is None else merged.merge(snap)
            after = merged.coverage()
            gain = "" if before is None else " (+%d code, +%d data, +%d CHR bytes)" % (
                after["code"] + after["both"] - before["code"] - before["both"],
                after["data"] + after["both"] - before["data"] - before["both"],
                after["chr_used"] - before["chr_used"])
            print("%-22s %7d frames %6.1fs%s %s" % (name, frames, dt, gain, info), flush=True)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    merged.save(args.out)
    print(merged.report())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
