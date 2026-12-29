#!/usr/bin/env python3
"""Align the routines of one bank with the routines of reference files by
the similarity of their whole code (milestone 2: the sound driver of bank
26 against Tournament Fighters).

    python3 tools/refalign.py src/bank_1A.asm REF.asm [REF.asm ...] [--min 0.8]

A routine here is a normal label that is not loc_ up to the next one (the
loc_ inside are part of it); in the reference files every label that does
not start with '@' starts one. Each routine is reduced to its instructions
as mnemonic + addressing mode + immediate value (addresses and the targets of
jsr/jmp ignored, as in tools/refmatch.py), and compared with every
reference routine with difflib's ratio (1.00: the same instructions).
Prints, per routine here, the best and second-best reference routine; a
ratio of at least --min with a clear margin over the second is a
candidate, to be checked in the code (book: Contributing, the evidence
rule).
"""
import argparse
import difflib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from refmatch import INSTR, LABEL, MNEMONICS, mode_of  # noqa: E402


def routines(path, is_local):
    out, cur, sig = [], None, []
    for line in open(path, errors="replace"):
        m = LABEL.match(line)
        if m and not is_local(m.group(1)):
            if cur:
                out.append((cur, sig))
            cur, sig = m.group(1), []
        if m:
            line = line[m.end():]
        if cur is None:
            continue
        i = INSTR.match(line)
        if i and i.group(1).lower() in MNEMONICS:
            mn = i.group(1).lower()
            mode, val = mode_of(i.group(2))
            if mn in ("jsr", "jmp") or not isinstance(val, int):
                val = None
            sig.append((mn, mode, val))
    if cur:
        out.append((cur, sig))
    return [(n, s) for n, s in out if len(s) >= 3]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("bank")
    ap.add_argument("refs", nargs="+")
    ap.add_argument("--min", type=float, default=0.8)
    a = ap.parse_args()
    ours = routines(a.bank, lambda n: n.startswith("loc_"))
    ref = []
    for f in a.refs:
        ref += [(n, s, os.path.basename(f)) for n, s in routines(f, lambda n: n.startswith("@"))]
    print("| here | instructions | best | ratio | second | ratio |")
    print("|---|---|---|---|---|---|")
    for n, s in ours:
        best = sorted(((difflib.SequenceMatcher(None, s, rs, autojunk=False).ratio(), rn, f)
                       for rn, rs, f in ref), reverse=True)
        (r1, n1, f1), (r2, n2, _) = best[0], best[1]
        mark = " **" if r1 >= a.min and r1 - r2 >= 0.1 else ""
        print("| `%s` | %d | %s (%s)%s | %.2f | %s | %.2f |" % (n, len(s), n1, f1, mark, r1, n2, r2))


if __name__ == "__main__":
    main()
