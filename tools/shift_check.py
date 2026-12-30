#!/usr/bin/env python3
"""Run the normal and a shifted build side by side and compare them.

    python3 tools/shift_check.py [--rom build/shift/tmnt3.nes] [--base build/tmnt3.nes]
                                 [SCENARIO ...] [--frames N] [--every K] [-v]

A shifted build (tools/shift.py) is not cycle-identical to the normal one:
an indexed read that crosses a page takes a cycle more, the filler NOPs at
a bank's start take two cycles each when they run.  Three things in this
game depend on cycles: lag (a frame whose work overruns the next NMI), the
random numbers, which the idle loop of reset_handler stirs until the NMI
comes, and the joypads: read_joypads reads them twice and throws the
frame's new buttons away when the reads differ, which a DMC sample's DMA
causes at cycles that depend on the build.  So both machines run with
Mesen's lag-free overclock (tools/emu/sync.py LAG_FREE: no frame lags),
and both are VERIFY builds (src/bank_1F.asm reset_handler, play_sample):
the random number comes from a mailbox that the harness writes before
every frame, and the DMC samples do not start.  Then the two builds must
show the same picture: compared every K frames, a difference confined to
a few dots at an IRQ split is counted apart (the handler's write lands
after the instruction it interrupted), one of up to SMALL pixels is
tolerated unless it lasts.  The APU writes are compared as one stream.

Scenarios: "attract" (power-on, no input: intro, title, demo), "stageN"
(start stage N, then idle for --frames), "stageN_2p", and the plays of
tools/emu/plays.py by name (stage1 ... stage8, stage2_2p ...), cut to
--frames game frames of play.  Exit status 1 on the first difference,
with the frame and the images in out/shift/.
"""
import argparse
import os
import shutil
import sys
import tempfile

from PIL import ImageChops

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools.emu import game, plays, retro, sync  # noqa: E402

MAILBOX = 0x6000       # VERIFY_RNG_MAILBOX (src/nes.inc): random_hi, random_lo
OUT = os.path.join(ROOT, "out", "shift")
# A picture that differs in at most SMALL pixels is tolerated, unless that
# lasts SMALL_RUN comparisons in a row.
SMALL = 128
SMALL_RUN = 30


class Diverged(Exception):
    pass


def dmc_map(base, shifted):
    """{$4012 value in the shifted build: the normal build's} for the DMC
    samples (dpcm_sample_*), from the debug files next to the ROMs."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import srcmap
    out = {}
    try:
        ma = srcmap.SrcMap.load(os.path.join(os.path.dirname(base), "tmnt3.dbg"))
        mb = srcmap.SrcMap.load(os.path.join(os.path.dirname(shifted), "tmnt3.dbg"))
    except OSError:
        return {v: v for v in range(256)}
    for name, a in ma.labels.items():
        if name.startswith("dpcm_sample_") and name in mb.labels:
            out[((mb.labels[name] & 0xFFFF) - 0xC000) >> 6 & 0xFF] = ((a & 0xFFFF) - 0xC000) >> 6 & 0xFF
    return out


class Pair:
    """Two consoles stepped together; looks like one Console (the first) to
    game.py / plays.py / sync.py.  Inputs and RAM writes go to both."""

    def __init__(self, base, shifted, core=None, every=1, verbose=False):
        core = core or retro.default_core()
        self._tmp = tempfile.mkdtemp(prefix="shiftcore-")
        core2 = os.path.join(self._tmp, "core2.so")
        shutil.copy(core, core2)       # a second copy: libretro cores are singletons
        self.a = retro.Console(base, core=core, options=sync.LAG_FREE)
        self.b = retro.Console(shifted, core=core2, options=sync.LAG_FREE)
        for c in (self.a, self.b):
            c.pad_mailbox = sync.NES_PAD_MAILBOX    # VERIFY builds: the held pads from here
            c.watch(0x4000, 0x14)      # the APU registers (not $4014 OAM DMA, $4016-7 pads)
            c.watch(0x4015)
        self.every = every
        self.verbose = verbose
        self.compared = 0
        self.seed = 0x4A21
        self.tolerated = 0
        self.jitter = 0
        self.small_run = 0
        self.qa, self.qb = [], []
        self.dmc_map = dmc_map(base, shifted)

    # -- the Console interface used by game/plays/sync -------------------------
    @property
    def frame_count(self):
        return self.a.frame_count

    def peek(self, address):
        return self.a.peek(address)

    def peek16(self, address):
        return self.a.peek16(address)

    def ram(self, address=0, length=None):
        return self.a.ram(address, length)

    def write_ram(self, address, data):
        self.a.write_ram(address, data)
        self.b.write_ram(address, data)

    def hold(self, *names, port=0):
        self.a.hold(*names, port=port)
        self.b.hold(*names, port=port)

    def press(self, *names, frames=2, after=0, port=0):
        self.hold(*names, port=port)
        self.run(frames)
        self.hold(port=port)
        self.run(after)

    def run(self, frames=1):
        for _ in range(frames):
            self.seed = (self.seed * 40503 + 12345) & 0xFFFF
            v = bytes([self.seed >> 8 | 1, self.seed & 0xFF])
            self.a.write_ram(MAILBOX, v)
            self.b.write_ram(MAILBOX, v)
            self.a.run(1)
            self.b.run(1)
            self.compare_apu()
            if self.a.frame_count % self.every == 0:
                self.compare()

    def compare_apu(self):
        """The APU writes, in order; the shifted build's $4012 values (the
        DMC sample addresses, which move with the samples) translated to the
        normal build's (dmc_map). Compared as one stream: a frame's
        writes may end a few cycles later in the shifted build and fall into
        the next emulated frame."""
        self.qa += [(r[2], r[3]) for r in self.a.watch_log()]
        self.qb += [(r[2], self.dmc_map.get(r[3], -1) if r[2] == 0x4012 else r[3])
                    for r in self.b.watch_log()]
        n = min(len(self.qa), len(self.qb))
        k = next((i for i in range(n) if self.qa[i] != self.qb[i]), n)
        if k < n or max(len(self.qa), len(self.qb)) - n > 64:
            raise Diverged("frame %d (game frame %d): the APU writes differ: %s / %s" % (
                self.a.frame_count, self.a.peek(game.GAME_FRAME),
                " ".join("%04X=%02X" % w for w in self.qa[k:k + 4]),
                " ".join("%04X=%02X" % w for w in self.qb[k:k + 4])))
        del self.qa[:n]
        del self.qb[:n]

    def compare(self):
        self.compared += 1
        ia, ib = self.a.image(), self.b.image()
        da, db = ia.tobytes(), ib.tobytes()
        if da == db:
            self.small_run = 0
            return
        n = sum(1 for i in range(0, len(da), 3) if da[i:i + 3] != db[i:i + 3])
        box = ImageChops.difference(ia.convert("RGB"), ib.convert("RGB")).getbbox()
        if box and box[2] - box[0] <= 16 and box[3] - box[1] <= 8:
            # an IRQ split a few dots off: the handler's write comes after the
            # instruction it interrupted, whose length differs between builds
            self.jitter += 1
            self.small_run = 0
            return
        if n <= SMALL:
            # an IRQ split that lands a few dots later (the handler's write
            # comes after the instruction it interrupted, whose length differs)
            self.tolerated += 1
            self.small_run += 1
            if self.small_run < SMALL_RUN:
                return
        raise Diverged("frame %d (game frame %d / %d): %d pixels differ" % (
            self.a.frame_count, self.a.peek(game.GAME_FRAME), self.b.peek(game.GAME_FRAME), n))

    def save(self, name):
        os.makedirs(OUT, exist_ok=True)
        self.a.image().save(os.path.join(OUT, name + ".base.png"))
        self.b.image().save(os.path.join(OUT, name + ".shifted.png"))

    def close(self):
        self.a.close()
        self.b.close()
        shutil.rmtree(self._tmp, ignore_errors=True)


def scenario(p, name, frames):
    if name == "attract":
        p.run(frames)
        return
    if name.startswith("stage") and name[5:6].isdigit() and (len(name) == 6 or name.endswith("_idle")):
        game.start_game(p, stage=int(name[5]), players=1)
        p.run(frames)
        return
    play = plays.PLAYS[name]
    play = plays.Play(play.name, play.stage, min(frames, play.frames), play.seed, players=play.players,
                      menu=play.menu, stop_at_stage=play.stop_at_stage, aim=play.aim, scroll=play.scroll)
    for _ in plays.run(p, play, every=1000):
        pass


def check(base, shifted, name, frames, every=4, verbose=False):
    """Runs one scenario on both builds; returns None or the divergence."""
    p = Pair(base, shifted, every=every, verbose=verbose)
    try:
        scenario(p, name, frames)
    except Diverged as e:
        p.save(name)
        return "%s: %s (images in %s; %d small differences tolerated before)" % (name, e, OUT, p.tolerated)
    except sync.Stall as e:
        return "%s: %s" % (name, e)
    finally:
        p.close()
    if verbose:
        print("%s: %d comparisons, %d small differences tolerated, %d IRQ split jitters" % (
            name, p.compared, p.tolerated, p.jitter))
    return None


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scenarios", nargs="*", default=["attract"])
    ap.add_argument("--rom", default=os.path.join(ROOT, "build", "shift", "tmnt3.nes"))
    ap.add_argument("--base", default=None, help="default: base/tmnt3.nes next to --rom")
    ap.add_argument("--frames", type=int, default=3000)
    ap.add_argument("--every", type=int, default=4)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv[1:])
    if args.base is None:
        args.base = os.path.join(os.path.dirname(args.rom), "base", "tmnt3.nes")
    bad = 0
    for name in args.scenarios:
        r = check(args.base, args.rom, name, args.frames, args.every, args.verbose)
        print(r or "%s: same pictures" % name)
        bad += r is not None
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
