#!/usr/bin/env python3
"""Find TMNT III routines whose code is the same as a routine of another
Konami NES disassembly, to suggest names (milestone 2).

    python3 tools/refmatch.py --ref NAME=PATH [--ref NAME=PATH ...] [--markdown OUT]

PATH is a checkout of a reference disassembly (read only; nothing is copied
from it but its label names, which are listed as candidates). Every routine
(a label followed by instructions) of both sides is reduced to a signature:
its first instructions (up to the first rts/rti/jmp, at most 8) as
mnemonic + addressing mode, with the values of immediates. Addresses are
ignored, so the same code at another address, or using other RAM, matches.
A match is reported only when the signature has at least 6 instructions and
is unique on both sides.

A match says the code is the same, not that the reference's name is right
for this game: check it before renaming (book: Contributing, the evidence
rule).
"""

import argparse
import collections
import glob
import os
import re
import sys

LABEL = re.compile(r'^([A-Za-z_][\w/.?+-]*):')
INSTR = re.compile(r'^\s+([A-Za-z]{3})\b\s*([^;]*)')
MNEMONICS = set('adc and asl bcc bcs beq bit bmi bne bpl brk bvc bvs clc cld cli clv cmp cpx '
                'cpy dec dex dey eor inc inx iny jmp jsr lda ldx ldy lsr nop ora pha php pla plp '
                'rol ror rti rts sbc sec sed sei sta stx sty tax tay tsx txa txs tya'.split())
ENDS = {'rts', 'rti', 'jmp'}
MAXLEN = 8
MINLEN = 6


def mode_of(op):
    o = op.strip().lower().replace(' ', '')
    if not o or o == 'a':
        return 'imp', None
    if o.startswith('#'):
        v = o[1:].lstrip('$')
        try:
            return 'imm', int(v, 16) if re.fullmatch(r'[0-9a-f]+', v) else v
        except ValueError:
            return 'imm', v
    if o.startswith('('):
        if o.endswith(',x)'):
            return 'izx', None
        if o.endswith('),y'):
            return 'izy', None
        return 'ind', None
    if o.endswith(',x'):
        return 'x', None
    if o.endswith(',y'):
        return 'y', None
    return 'mem', None


def routines(files):
    """name -> signature for every label followed by instructions."""
    out = {}
    for path in files:
        cur = None
        sig = []
        done = False
        for line in open(path, errors='replace'):
            m = LABEL.match(line)
            if m:
                if cur and len(sig) >= MINLEN:
                    out[(cur, os.path.basename(path))] = tuple(sig)
                cur, sig, done = m.group(1), [], False
                rest = line[m.end():]
                if not INSTR.match(rest):
                    continue
                line = rest
            if cur is None or done:
                continue
            m = INSTR.match(line)
            if not m or m.group(1).lower() not in MNEMONICS:
                if line.strip() and not line.strip().startswith(';'):
                    done = True   # data or a directive ends the signature
                continue
            mn = m.group(1).lower()
            mode, val = mode_of(m.group(2))
            sig.append((mn, mode, val))
            if mn in ENDS or len(sig) >= MAXLEN:
                done = True
        if cur and len(sig) >= MINLEN:
            out[(cur, os.path.basename(path))] = tuple(sig)
    return out


def unique(sigs):
    c = collections.Counter(sigs.values())
    return {s: k for k, s in sigs.items() if c[s] == 1}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ref', action='append', default=[], help='NAME=PATH of a reference checkout')
    ap.add_argument('--markdown')
    args = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ours = routines(sorted(glob.glob(os.path.join(root, 'src', 'bank_*.asm'))))
    ours = {k: v for k, v in ours.items() if re.match(r'(sub|loc)_[0-9A-F]{6}$', k[0])}
    uo = unique(ours)
    lines = []
    for r in args.ref:
        name, path = r.split('=', 1)
        files = [f for f in glob.glob(os.path.join(path, '**', '*.asm'), recursive=True)]
        theirs = routines(sorted(files))
        ut = unique(theirs)
        common = sorted((uo[s], ut[s]) for s in set(uo) & set(ut))
        print('%s: %d routines with a signature here, %d there, %d unique matches'
              % (name, len(ours), len(theirs), len(common)), file=sys.stderr)
        lines.append('## %s' % name)
        lines.append('')
        lines.append('%d unique matches (of %d routines with a signature here, %d there).'
                     % (len(common), len(ours), len(theirs)))
        lines.append('')
        lines.append('| here | there | file |')
        lines.append('|---|---|---|')
        for (a, _), (b, f) in common:
            lines.append('| `%s` | %s | %s |' % (a, b, f))
        lines.append('')
    text = '\n'.join(lines)
    if args.markdown:
        with open(args.markdown, 'w') as f:
            f.write(text)
    else:
        print(text)


if __name__ == '__main__':
    main()
