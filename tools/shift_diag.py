#!/usr/bin/env python3
"""Find where a shifted build first goes wrong: paired CDL traces.

    python3 tools/shift_diag.py [--out build/shift] [SCENARIO] [--frames N] [--chunk K] [-v]

Runs the normal build (OUT/base/tmnt3.nes) and the shifted one
(OUT/tmnt3.nes) side by side as tools/shift_check.py does (lag-free, same
random numbers, same inputs), with the code/data logger of the patched core
on in both.  Every K frames it maps every PRG byte each build executed or
read since power-on back to its source line (through each build's debug
file: the line numbers of OUT/src are those of src/) and stops at the first
chunk where the shifted build executes or reads a line the normal build
never did, or reads a line with an instruction that never read it in the
normal build.  That is usually the bad reference itself, or the data it
pointed the code at; the reading instruction is printed with it.  It also
stops where shift_check would (the picture or the APU writes differ) and
says so.

    python3 tools/shift_diag.py stage3 --frames 3000
    python3 tools/shift_diag.py --out build/shift_0E attract
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import srcmap  # noqa: E402
from tools import shift_check  # noqa: E402
from tools.emu import cdl as emucdl  # noqa: E402

OPCODE, OPERAND, DATA = 0x01, 0x02, 0x04


class Mapper:
    """PRG offset -> (file, line) for one build."""

    def __init__(self, dbg):
        self.m = srcmap.SrcMap.load(dbg)
        self.cache = {}

    def line(self, off):
        if off in self.cache:
            return self.cache[off]
        b = off >> 13
        cands = [b]
        if b % 2 == 1 and b < 0x1A:
            cands.append(b - 1)         # the tail of a merged pair's even bank
        r = None
        for bb in cands:
            home = srcmap.HOME[b] if bb == b else srcmap.HOME[b]
            r = self.m.line_at(bb << 16 | (home + (off & 0x1FFF)))
            if r:
                break
        v = (os.path.basename(r[0]), r[1], srcmap.HOME[b] + (off & 0x1FFF) - (r[2] & 0xFFFF)) if r else None
        self.cache[off] = v
        return v


def lines_of(cdl, mapper):
    """{(file, line): set of reader lines} for data reads, and the set of
    executed lines."""
    ex, rd = set(), {}
    a = cdl.prg_a
    for off in range(len(a)):
        f = a[off]
        if not f:
            continue
        ln = mapper.line(off)
        if ln is None:
            continue
        if f & OPCODE:
            ex.add(ln[:2])
        if f & DATA:
            r = cdl.readers[off] if cdl.readers else 0
            who = None
            if r and r != emucdl.NONE:
                loc = r - 1
                if not loc & emucdl.CPU_LOC:
                    who = mapper.line(loc & 0xFFFFFF)
                    who = who[:2] if who else None
            rd.setdefault(ln, set()).add(who)
    return ex, rd


def src_text(out, f, no):
    for d in (os.path.join(out, "src"), os.path.join(ROOT, "src")):
        p = os.path.join(d, f)
        if os.path.exists(p):
            lines = open(p).read().split("\n")
            if 0 < no <= len(lines):
                return lines[no - 1].strip()
    return ""


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scenario", nargs="?", default="attract")
    ap.add_argument("--out", default=os.path.join(ROOT, "build", "shift"))
    ap.add_argument("--frames", type=int, default=3000)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv[1:])
    base_rom = os.path.join(args.out, "base", "tmnt3.nes")
    rom = os.path.join(args.out, "tmnt3.nes")
    ma = Mapper(os.path.join(args.out, "base", "tmnt3.dbg"))
    mb = Mapper(os.path.join(args.out, "tmnt3.dbg"))
    p = shift_check.Pair(base_rom, rom, every=1)
    p.a.cdl_enable()
    p.b.cdl_enable()
    state = {"n": 0, "ex": set(), "rd": {}}
    orig_run = p.run

    def report(why):
        print(why)
        return True

    def check_chunk():
        ca, cb = p.a.cdl_snapshot(), p.b.cdl_snapshot()
        exa, rda = lines_of(ca, ma)
        exb, rdb = lines_of(cb, mb)
        new_ex = sorted(exb - exa)
        new_rd = []
        for ln, who in rdb.items():
            if ln not in rda:
                new_rd.append((ln, who, "never read by the normal build"))
            else:
                extra = who - rda[ln]
                if extra:
                    new_rd.append((ln, extra, "read by another instruction"))
        if new_ex or new_rd:
            print("frame %d: the shifted build leaves the normal build's paths" % p.a.frame_count)
            for f, no in new_ex[:12]:
                print("  executes %s:%d  %s" % (f, no, src_text(args.out, f, no)))
            for (f, no, k), who, why in sorted(new_rd)[:20]:
                ws = ", ".join("%s:%d" % w if w else "?" for w in sorted(who, key=str))
                print("  reads %s:%d byte %d  %s   (%s; by %s)" % (f, no, k, src_text(args.out, f, no)[:60], why, ws))
                for w in sorted(w for w in who if w):
                    print("      reader %s:%d  %s" % (w[0], w[1], src_text(args.out, w[0], w[1])))
            raise SystemExit(1)

    def run(frames=1):
        for _ in range(frames):
            try:
                orig_run(1)
            except shift_check.Diverged as e:
                check_chunk()
                print("no new line read, but: %s" % e)
                p.save("diag")
                raise SystemExit(1)
            state["n"] += 1
            if state["n"] % args.chunk == 0:
                check_chunk()

    p.run = run
    try:
        shift_check.scenario(p, args.scenario, args.frames)
    finally:
        p.close()
    print("%s: no divergence in %d frames" % (args.scenario, args.frames))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
