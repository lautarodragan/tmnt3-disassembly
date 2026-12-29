#!/usr/bin/env python3
"""Recursive-descent 6502 disassembler for TMNT III (NES, MMC3) emitting ca65 source.

Usage:
    python3 tools/disasm.py ROM.nes [--hints tools/disasm_hints.json]
                            [--cdl cdl/tmnt3.cdl] [--out build/disasm]
                            [--report build/disasm/disasm_report.md]

It writes <out>/src/bank_XX.asm (one per 8 KB PRG bank), <out>/src/ram.inc,
<out>/src/header.asm, and <out>/assets/chr/chr_XX.bin (the CHR ROM, one file
per 8 KB bank).  src/nes.inc (register names), src/main.asm and
src/tmnt3.cfg are hand-written and not generated.

Status: generator.  It produced the committed src/; whether src/ stays
generated or becomes the hand-edited source of truth (as in the Contra III
project) is decided at milestone 2.  All knowledge that was not derived
automatically lives in the hints file, so a rerun on the original ROM (with
the same CDL) reproduces the output exactly.

Cartridge model (see the book's "Cartridge" page)
-------------------------------------------------
MMC3, PRG mode 1 (every bank-select write has bit 6 set):
    $8000-$9FFF  bank 30, fixed (second-last bank)
    $A000-$BFFF  R7, switchable
    $C000-$DFFF  R6, switchable
    $E000-$FFFF  bank 31, fixed
Each switchable bank has one home window (hints "home"); every label of a
bank is at its home address, so a reference to a label always assembles to
the right number whatever the mapping is.

How it works
------------
1. Seeds: RESET and NMI vectors (the IRQ vector points to RAM, $00E3, a JMP
   that the game writes; its targets come from a hinted table), plus the
   hints' entry points.  With a CDL, executed code not reached statically is
   seeded too.
2. Recursive descent with a worklist.  Each path carries an abstract state:
   the MMC3 bank-select register, R6 and R7 (the banks at $C000 and $A000),
   a model of the game's bank stack (push/pop helpers, hints), and the
   constants known to be in A, X and Y.  Contexts are keyed by
   (bank, pc, R6, R7, stack): the same fixed-bank routine is analysed once
   per distinct mapping it is called with (widened to "unknown" past a limit).
   * Writes to $8000/$8001 update the state (R6/R7 only, PRG mode 1).
   * Code running in a switchable bank fixes its own window to itself, and
     (for the 16 KB pairs: even bank at $A000, odd bank at $C000) assumes its
     partner in the other window when the state doesn't know it.
   * JSR: the callee is queued with the caller's state.  After the call:
     - short straight-line bank-switch helpers are simulated with the
       caller's registers (lda #bank / jsr helper), using the hints for the
       bank stack's push and pop;
     - a callee that (transitively) never writes $8001 keeps the mapping;
     - otherwise the mapping becomes unknown.  The set of such callees comes
       from the previous pass's call graph (passes repeat until stable).
   * Jump tables: the Konami "jsr jump_engine / .addr ..." inline tables
     (engines recognised by their prologue: asl a / tay / iny / pla / sta /
     pla / sta), and indexed "lda tbl,x / sta zp / lda tbl+1,x / sta zp+1 /
     jmp (zp)" or split lo/hi tables, and "lda hi,x / pha / lda lo,x / pha /
     rts" tables.  Lengths are guessed (stop at the first entry that isn't a
     plausible code pointer, at known code or labels, at the lowest target)
     unless a hint gives them.
   * Undocumented opcodes and BRK are "not code": the path stops before them.
3. Emission: every byte not decoded as an instruction is data.  Operands that
   point into ROM become labels when the bank is certain; everything else
   stays a number (with a comment when it is ROM of an unknown bank).  RAM
   operands use the placeholders of ram.inc (zp_XX, ram_XXXX, wram_XXXX),
   hardware registers the names of nes.inc.
"""

import argparse
import collections
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from opcodes6502 import OPCODES, MODE_LEN, BRANCHES  # noqa: E402
import cdl as cdlmod  # noqa: E402

BANK_SIZE = 0x2000
NUM_BANKS = 32
PRG_SIZE = BANK_SIZE * NUM_BANKS
CHR_SIZE = 0x40000
FIXED = {30: 0x8000, 31: 0xE000}
CONTEXT_LIMIT = 12
STACK_DEPTH = 6

# hardware registers (names of src/nes.inc)
REGS = {
    0x2000: 'PPUCTRL', 0x2001: 'PPUMASK', 0x2002: 'PPUSTATUS',
    0x2003: 'OAMADDR', 0x2004: 'OAMDATA', 0x2005: 'PPUSCROLL',
    0x2006: 'PPUADDR', 0x2007: 'PPUDATA',
    0x4000: 'SQ1_VOL', 0x4001: 'SQ1_SWEEP', 0x4002: 'SQ1_LO', 0x4003: 'SQ1_HI',
    0x4004: 'SQ2_VOL', 0x4005: 'SQ2_SWEEP', 0x4006: 'SQ2_LO', 0x4007: 'SQ2_HI',
    0x4008: 'TRI_LINEAR', 0x4009: 'APU_UNUSED_4009', 0x400A: 'TRI_LO',
    0x400B: 'TRI_HI', 0x400C: 'NOISE_VOL', 0x400D: 'APU_UNUSED_400D',
    0x400E: 'NOISE_LO', 0x400F: 'NOISE_HI', 0x4010: 'DMC_FREQ',
    0x4011: 'DMC_RAW', 0x4012: 'DMC_START', 0x4013: 'DMC_LEN',
    0x4014: 'OAMDMA', 0x4015: 'SND_CHN', 0x4016: 'JOY1', 0x4017: 'JOY2',
}
# MMC3 registers (writes to ROM space)
MMC3 = {
    0x8000: 'MMC3_BANK_SELECT', 0x8001: 'MMC3_BANK_DATA',
    0xA000: 'MMC3_MIRRORING', 0xA001: 'MMC3_PRG_RAM_PROTECT',
    0xC000: 'MMC3_IRQ_LATCH', 0xC001: 'MMC3_IRQ_RELOAD',
    0xE000: 'MMC3_IRQ_DISABLE', 0xE001: 'MMC3_IRQ_ENABLE',
}
READS = {'lda', 'ldx', 'ldy', 'cmp', 'cpx', 'cpy', 'adc', 'sbc', 'and',
         'ora', 'eor', 'bit'}
WRITES = {'sta', 'stx', 'sty'}
RMWS = {'asl', 'lsr', 'rol', 'ror', 'inc', 'dec'}


def fmt(bank, addr):
    return '%02X:%04X' % (bank, addr)


def parse_ba(s):
    b, a = s.split(':')
    return int(b, 16), int(a, 16)


# ---------------------------------------------------------------------------
# abstract state
# ---------------------------------------------------------------------------

class State:
    __slots__ = ('r6', 'r7', 'sel', 'stack', 'a', 'x', 'y', 'carry', 'z',
                 'zpsrc', 'pushes', 'ok', 'routine')

    def __init__(self):
        self.r6 = self.r7 = self.sel = None
        self.stack = ()
        self.a = self.x = self.y = None
        self.carry = None   # known carry flag (0/1) or None
        self.z = None       # known "result was zero" (True/False) or None
        self.zpsrc = {}     # zp -> ('tbl', bank, addr, index reg) where it was loaded from
        self.pushes = ()    # values pushed with pha since the last JSR (for the RTS trick)
        self.ok = True      # False once the mapping is a guess
        self.routine = None  # (bank, addr, context key) of the routine this path is in

    def copy(self):
        s = State()
        s.r6, s.r7, s.sel, s.stack = self.r6, self.r7, self.sel, self.stack
        s.a, s.x, s.y, s.carry, s.z = self.a, self.x, self.y, self.carry, self.z
        s.zpsrc = dict(self.zpsrc)
        s.pushes = self.pushes
        s.ok = self.ok
        s.routine = self.routine
        return s

    def regs_unknown(self):
        self.a = self.x = self.y = None
        self.carry = self.z = None
        self.zpsrc = {}
        self.pushes = ()

    def key(self):
        return (self.r6, self.r7, self.stack)


class Instr:
    __slots__ = ('bank', 'addr', 'op', 'mn', 'mode', 'length', 'value',
                 'target', 'comment', 'imm_label', 'straddle')

    def __init__(self, bank, addr, op, mn, mode, value):
        self.bank, self.addr, self.op = bank, addr, op
        self.mn, self.mode = mn, mode
        self.length = 1 + MODE_LEN[mode]
        self.value = value
        self.target = None      # (bank, addr) of a ROM operand, when certain
        self.comment = None
        self.imm_label = None   # ('<' or '>', bank, addr) for pointer immediates


# ---------------------------------------------------------------------------
# disassembler
# ---------------------------------------------------------------------------

class Disassembler:
    def __init__(self, prg, hints, cdl=None):
        self.prg = prg
        self.hints = hints
        self.cdl = cdl
        self.home = {}
        for b in range(NUM_BANKS):
            self.home[b] = FIXED.get(b, 0xA000 if b % 2 == 0 else 0xC000)
        for k, v in hints.get('home', {}).items():
            self.home[int(k)] = int(v, 16)
        self.pairs = {int(k): int(v) for k, v in hints.get('pairs', {}).items()}
        self.push_hints = {parse_ba(k): v for k, v in hints.get('bank_push', {}).items()}
        self.pop_hints = {parse_ba(k): v for k, v in hints.get('bank_pop', {}).items()}
        self.no_return = {parse_ba(k) for k in hints.get('no_return', [])}

    # -- memory --------------------------------------------------------------
    def byte(self, bank, addr):
        return self.prg[bank * BANK_SIZE + (addr - self.home[bank])]

    def in_bank(self, bank, addr):
        h = self.home[bank]
        return h <= addr < h + BANK_SIZE

    def window_bank(self, addr, st):
        """Bank mapped at CPU address addr under state st (None if unknown)."""
        if addr < 0x8000:
            return None
        if addr < 0xA000:
            return 30
        if addr >= 0xE000:
            return 31
        b = st.r7 if addr < 0xC000 else st.r6
        if b is None or not self.in_bank(b, addr):
            return None
        return b

    def fix_own_window(self, bank, st):
        h = self.home[bank]
        # strict_pairs: the banks of a pair are only ever mapped together, so
        # code in one of them always sees the other (a stale state from the
        # caller would send its far calls into the wrong bank)
        strict = self.hints.get('strict_pairs', False)
        if h == 0xA000:
            if st.r7 != bank:
                st.r7 = bank
            if bank in self.pairs and (st.r6 is None or (strict and st.r6 != self.pairs[bank])):
                st.r6 = self.pairs[bank]
                st.ok = False
        elif h == 0xC000:
            if st.r6 != bank:
                st.r6 = bank
            if bank in self.pairs and (st.r7 is None or (strict and st.r7 != self.pairs[bank])):
                st.r7 = self.pairs[bank]
                st.ok = False

    def decode(self, bank, addr):
        if not self.in_bank(bank, addr):
            return None
        op = self.byte(bank, addr)
        if op not in OPCODES or op == 0x00:
            return None
        mn, mode = OPCODES[op]
        n = MODE_LEN[mode]
        straddle = None
        if not self.in_bank(bank, addr + n):
            # an instruction across the boundary of a 16 KB pair
            p = self.pairs.get(bank)
            if p is None or self.home[p] != self.home[bank] + BANK_SIZE:
                return None
            straddle = p

        def rd(a):
            return self.byte(bank, a) if self.in_bank(bank, a) else self.byte(straddle, a)
        if n == 0:
            v = None
        elif n == 1:
            v = rd(addr + 1)
        else:
            v = rd(addr + 1) | rd(addr + 2) << 8
        ins = Instr(bank, addr, op, mn, mode, v)
        ins.straddle = straddle
        if mode == 'rel':
            off = v - 256 if v >= 128 else v
            ins.value = (addr + 2 + off) & 0xFFFF
        return ins

    # -- analysis ------------------------------------------------------------
    def run(self):
        self.dirty = set()
        self.prev_exits = {}
        prev = None
        for npass in range(6):
            self.analyse()
            self.compute_dirty()
            self.prev_exits = self.exits
            sig = (frozenset(self.dirty), len(self.instrs))
            if sig == prev:
                break
            prev = sig
        self.passes = npass + 1
        self.unreferenced_scan()
        self.finish()

    def seeds(self):
        out = []
        vec = 0xFFFA
        nmi = self.byte(31, vec) | self.byte(31, vec + 1) << 8
        rst = self.byte(31, vec + 2) | self.byte(31, vec + 3) << 8
        out.append(((31, rst), 'reset'))
        out.append(((31, nmi), 'nmi'))
        for e in self.hints.get('entries', []):
            out.append((parse_ba(e['at']), e.get('name', 'entry')))
        return out

    def analyse(self):
        self.instrs = {}            # (bank, addr) -> Instr
        self.ctxs = collections.defaultdict(set)   # (bank, addr) -> set of keys
        self.ctxcount = collections.Counter()
        self.maps = collections.defaultdict(set)   # (bank, addr) -> {(r6, r7)}
        self.guessed = set()        # instructions analysed with a guessed partner
        self.succ = collections.defaultdict(set)   # intra-routine edges
        self.calls = collections.defaultdict(set)  # (bank, addr) -> callees
        self.callees = set()        # routine entries
        self.jumps = set()          # jmp/branch targets
        self.datarefs = collections.defaultdict(set)  # (bank, addr) -> referrers
        self.unknown_refs = []      # (bank, addr, value) ROM refs of unknown bank
        self.tables = {}            # (bank, addr) -> dict(kind, count, entries...)
        self.exits = collections.defaultdict(set)
        self.writes8001 = set()
        self.engines = set()
        self.cdl_seeded = set()
        self.cdl_seeds = set()
        self.cdl_resolved = set()
        self.entry_names = {}
        self.indirect_unresolved = []
        self.work = collections.deque()
        for (b, a), name in self.seeds():
            st = State()
            self.entry_names[(b, a)] = name
            self.callees.add((b, a))
            self.push(b, a, st, call=True)
        for t in self.hints.get('code_tables', []):
            self.hint_table(t)
        self.drain()
        if self.cdl is not None:
            # executed code the descent didn't reach, after it (so the
            # static mappings come first)
            while self.seed_cdl():
                self.drain()

    def drain(self):
        while self.work:
            b, a, st = self.work.popleft()
            self.walk(b, a, st)

    def push(self, bank, addr, st, call=False):
        st = st.copy()
        self.fix_own_window(bank, st)
        k = st.key()
        loc = (bank, addr)
        if k in self.ctxs[loc]:
            return
        if self.ctxcount[loc] >= CONTEXT_LIMIT:
            # widen: one generic context
            st.r6 = st.r7 = None
            st.stack = ()
            self.fix_own_window(bank, st)
            k = st.key()
            if k in self.ctxs[loc]:
                return
        self.ctxs[loc].add(k)
        self.ctxcount[loc] += 1
        if call:
            st.routine = (bank, addr, k)
        self.work.append((bank, addr, st))

    def hint_table(self, t):
        """A hinted table: 'words' (code pointers), 'rts' (code pointers - 1)
        or 'ptrs' (pointers to tables of code pointers, e.g. per object type
        a table of per-state handlers).  'map': [R6, R7] the targets are
        mapped with (default: the table's own bank and its partner)."""
        b, a = parse_ba(t['at'])
        kind = t.get('kind', 'words')
        n = t['count']
        st = State()
        if 'map' in t:
            st.r6, st.r7 = t['map']
        self.fix_own_window(b, st) if 'map' not in t else None
        entries = []
        for i in range(n):
            w = self.byte(b, a + 2 * i) | self.byte(b, a + 2 * i + 1) << 8
            if kind == 'rts':
                w = (w + 1) & 0xFFFF
            tbank = self.window_bank(w, st)
            entries.append((w, tbank))
        self.tables[(b, a)] = {'kind': 'words' if kind == 'ptrs' else kind,
                               'entries': entries, 'hinted': True, 'name': t.get('name'),
                               'data': kind == 'ptrs'}
        if kind != 'ptrs':
            for (w, tbank) in entries:
                if tbank is not None and self.in_bank(tbank, w):
                    self.callees.add((tbank, w))
                    self.push(tbank, w, st, call=True)
            return
        counts = {parse_ba(k): v for k, v in t.get('inner_counts', {}).items()}
        self.inner_tables(b, a, entries, st, t.get('last_inner', 16), strict=False,
                          counts=counts)

    def inner_tables(self, b, a, entries, st, last_inner=16, strict=True, counts=None):
        """The tables of code pointers that a table of pointers points to:
        each runs up to the next one (and, if strict, while plausible), or
        has the length a hint gives ('inner_counts': {"BB:AAAA": n})."""
        starts = sorted(set((tb, w) for (w, tb) in entries if tb is not None))
        for k, (tb, w) in enumerate(starts):
            self.datarefs[(tb, w)].add((b, a))
            nxt = starts[k + 1][1] if k + 1 < len(starts) and starts[k + 1][0] == tb else None
            limit = (nxt - w) // 2 if nxt else last_inner
            if counts and (tb, w) in counts:
                limit = counts[(tb, w)]
            if (tb, w) in self.tables:
                self.queue_table(self.tables[(tb, w)], st)
                continue
            inner = []
            for i in range(limit):
                p = w + 2 * i
                if not self.in_bank(tb, p + 1):
                    break
                if strict and i > 0 and ((tb, p) in self.instrs or (tb, p) in self.tables):
                    break
                v = self.byte(tb, p) | self.byte(tb, p + 1) << 8
                cb = self.lenient_bank(v, tb, st)
                if cb is None or not self.plausible_code(cb, v) or \
                        (strict and not self.same_pair(cb, tb) and (cb, v) not in self.callees):
                    if nxt is None or strict:
                        break
                inner.append((v, cb))
            if not inner:
                continue
            tab = {'kind': 'words', 'entries': inner, 'hinted': not strict,
                   'by': (b, a), 'banks': [set() for _ in inner]}
            self.tables[(tb, w)] = tab
            self.queue_table(tab, st)

    def ptr_table(self, ins, b, a, st):
        """lda tbl,y / sta p / lda tbl+1,y / sta p+1 / lda (p),y / sta q /
        iny / lda (p),y / sta q+1 / jmp (q): a table of pointers to tables of
        code pointers (the outer length is guessed)."""
        if (b, a) in self.tables and self.tables[(b, a)].get('data'):
            t = self.tables[(b, a)]
            self.inner_tables(b, a, t['entries'], st)
            return
        entries = []
        lowest = None
        for i in range(128):
            p = a + 2 * i
            if not self.in_bank(b, p + 1):
                break
            if lowest is not None and p >= lowest:
                break   # the first inner table follows the outer one
            if i > 0 and ((b, p) in self.instrs or (b, p) in self.tables or (b, p) in self.callees):
                break
            w = self.byte(b, p) | self.byte(b, p + 1) << 8
            if w < 0x8000:
                if i == 0:
                    entries.append((w, None))
                    continue
                break
            tb = self.lenient_bank(w, b, st)
            if tb is None or (b not in FIXED and not self.same_pair(tb, b)):
                break
            entries.append((w, tb))
            if tb == b and w > a and (lowest is None or w < lowest):
                lowest = w
        self.tables[(b, a)] = {'kind': 'words', 'entries': entries, 'hinted': False,
                               'data': True, 'by': (ins.bank, ins.addr)}
        self.inner_tables(b, a, entries, st)

    def seed_cdl(self):
        """Executed instruction starts that the descent hasn't found.
        Returns how many were queued."""
        n = 0
        covered = set()
        for (b, a), ins in self.instrs.items():
            for k in range(ins.length):
                covered.add((b, a + k))
        for b in range(NUM_BANKS):
            h = self.home[b]
            for off in self.cdl.entry_points(b):
                loc = (b, h + off)
                if loc in covered or loc in self.cdl_seeded:
                    continue
                self.cdl_seeded.add(loc)
                self.cdl_seeds.add(loc)
                self.push(b, h + off, State(), call=True)
                n += 1
        return n

    def record_ref(self, ins, val, st, kind):
        """A ROM operand: label if the bank is certain."""
        b = self.window_bank(val, st)
        if b is None and self.cdl is not None and ins.mn in ('jsr', 'jmp'):
            b = self.cdl.far_bank(ins.bank, ins.addr)
            if b is not None and not self.in_bank(b, val):
                b = None
        if b is None:
            self.unknown_refs.append((ins.bank, ins.addr, val))
            return None
        if self.home[b] in (0xA000, 0xC000) and not st.ok and b != ins.bank:
            # partner bank was assumed, still a good guess: keep it
            pass
        tgt = (b, val)
        if ins.target is None:
            ins.target = tgt
        elif ins.target != tgt:
            ins.target = 'conflict'
        if kind == 'data':
            self.datarefs[tgt].add((ins.bank, ins.addr))
        return tgt

    def walk(self, bank, addr, st):
        loc = (bank, addr)
        while True:
            self.fix_own_window(bank, st)
            if not self.in_bank(bank, addr):
                # fell through the end of the bank into the next window
                nb = self.window_bank(addr, st)
                if nb is None:
                    return
                self.push(nb, addr, st)
                return
            ins = self.instrs.get((bank, addr))
            if ins is None:
                ins = self.decode(bank, addr)
                if ins is None:
                    self.indirect_unresolved.append(('bad-opcode', bank, addr))
                    return
                if self.cdl_data(bank, addr, ins.length):
                    # executed paths never ran this; data reads say it's data
                    self.indirect_unresolved.append(('cdl-data', bank, addr))
                    return
                self.instrs[(bank, addr)] = ins
            self.maps[(bank, addr)].add((st.r6, st.r7))
            if not st.ok:
                self.guessed.add((bank, addr))
            nxt = addr + ins.length
            mn, mode, v = ins.mn, ins.mode, ins.value
            # control flow
            if mn in BRANCHES:
                taken = self.branch_known(mn, st)
                tb = bank if self.in_bank(bank, v) else self.window_bank(v, st)
                if tb is None:
                    self.indirect_unresolved.append(('branch-out', bank, addr))
                    return
                if ins.target not in (None, (tb, v)):
                    ins.target = 'conflict'
                elif ins.target is None:
                    ins.target = (tb, v)
                self.jumps.add((tb, v))
                self.succ[(bank, addr)].add((tb, v))
                if taken is not False:
                    self.push(tb, v, st)
                if taken is True:
                    return
                self.succ[(bank, addr)].add((bank, nxt))
                addr = nxt
                st.z = None
                continue
            if mn == 'jmp' and mode == 'abs':
                t = self.record_ref(ins, v, st, 'code')
                if t is None:
                    return
                self.jumps.add(t)
                self.succ[(bank, addr)].add(t)
                self.push(t[0], t[1], st)
                return
            if mn == 'jmp' and mode == 'ind':
                self.indirect_jump(ins, st)
                return
            if mn == 'jsr':
                t = self.record_ref(ins, v, st, 'code')
                if t is None:
                    st.regs_unknown()
                    st.r6 = st.r7 = None
                    self.succ[(bank, addr)].add((bank, nxt))
                    addr = nxt
                    continue
                self.callees.add(t)
                self.calls[(bank, addr)].add(t)
                cst = st.copy()
                cst.pushes = ()
                self.push(t[0], t[1], cst, call=True)
                eng = self.jump_engine(t)
                if eng:
                    self.inline_table(ins, st, eng)
                    return
                if t in self.no_return:
                    return
                st = self.after_call(t, st)
                self.succ[(bank, addr)].add((bank, nxt))
                addr = nxt
                continue
            if mn in ('rts', 'rti'):
                if mn == 'rts' and len(st.pushes) >= 2:
                    self.rts_trick(ins, st)
                    return
                if st.routine is not None:
                    self.exits[st.routine].add(st.key())
                return
            # data flow
            self.step(ins, st)
            self.succ[(bank, addr)].add((bank, nxt))
            addr = nxt

    def branch_known(self, mn, st):
        if mn == 'bne' and st.z is not None:
            return not st.z
        if mn == 'beq' and st.z is not None:
            return st.z
        if mn == 'bcc' and st.carry is not None:
            return st.carry == 0
        if mn == 'bcs' and st.carry is not None:
            return st.carry == 1
        return None

    def step(self, ins, st):
        """Abstract execution of a non-control-flow instruction."""
        mn, mode, v = ins.mn, ins.mode, ins.value
        if mode in ('abs', 'absx', 'absy') and v >= 0x8000:
            if mn in WRITES or mn in RMWS:
                # MMC3 register
                val = {'sta': st.a, 'stx': st.x, 'sty': st.y}.get(mn)
                if not isinstance(val, int) or mode != 'abs':
                    val = None
                if v == 0x8000:
                    st.sel = val
                elif v == 0x8001:
                    self.writes8001.add((ins.bank, ins.addr))
                    reg = None if st.sel is None else st.sel & 7
                    if reg is None:
                        st.r6 = st.r7 = None
                    elif reg == 6:
                        st.r6 = None if val is None else val & 0x1F
                        st.ok = True
                    elif reg == 7:
                        st.r7 = None if val is None else val & 0x1F
                        st.ok = True
            elif mn in READS:
                if mode == 'abs' and v == 0xA000:
                    # the bank number byte of whatever bank is at $A000
                    ins.comment = 'the number of the bank mapped at $A000'
                    ins.target = 'bankid'
                else:
                    self.record_ref(ins, v, st, 'data')
        # registers
        def setz(val):
            # Branch conditions are only trusted right after an immediate
            # load (the "lda #n / bne" always-branch idiom): values computed
            # in a loop (dex / bne) must not decide a branch.
            if mode == 'imm' and mn in ('lda', 'ldx', 'ldy') and isinstance(val, int):
                st.z = (val == 0)
            else:
                st.z = None
        if mn == 'lda':
            if mode == 'imm':
                st.a = v
            elif mode in ('abs', 'absx', 'absy') and v >= 0x8000 and mode == 'abs':
                b = self.window_bank(v, st)
                st.a = self.byte(b, v) if b is not None else None
            else:
                st.a = None
            setz(st.a)
            if mode in ('absx', 'absy') and v >= 0x8000:
                st.a = ('tbl', v, mode)
                st.z = None
        if mn == 'lda' and mode == 'izy':
            lo, hi = st.zpsrc.get(v), st.zpsrc.get(v + 1)
            if isinstance(lo, tuple) and isinstance(hi, tuple) and lo[0] == hi[0] == 'tbl' \
                    and hi[1] == lo[1] + 1:
                st.a = ('ind', lo[1], 'izy')
        elif mn == 'ldx':
            st.x = v if mode == 'imm' else None
            setz(st.x)
        elif mn == 'ldy':
            st.y = v if mode == 'imm' else None
            setz(st.y)
        elif mn == 'tax':
            st.x = st.a if isinstance(st.a, int) else None
            setz(st.x)
        elif mn == 'tay':
            st.y = st.a if isinstance(st.a, int) else None
            setz(st.y)
        elif mn == 'txa':
            st.a = st.x
            setz(st.a)
        elif mn == 'tya':
            st.a = st.y
            setz(st.a)
        elif mn in ('inx', 'dex'):
            st.x = None if st.x is None else (st.x + (1 if mn == 'inx' else -1)) & 0xFF
            setz(st.x)
        elif mn in ('iny', 'dey'):
            st.y = None if st.y is None else (st.y + (1 if mn == 'iny' else -1)) & 0xFF
            setz(st.y)
        elif mn == 'clc':
            st.carry = 0
        elif mn == 'sec':
            st.carry = 1
        elif mn == 'adc' and mode == 'imm' and isinstance(st.a, int) and st.carry is not None:
            r = st.a + v + st.carry
            st.a, st.carry = r & 0xFF, None
            setz(st.a)
        elif mn == 'pha':
            st.pushes = (st.pushes + (st.a,))[-4:]
        elif mn == 'pla':
            st.a = None
            st.z = None
            st.pushes = st.pushes[:-1]
        elif mn in ('sta', 'stx', 'sty'):
            if mode == 'zp':
                src = st.a if mn == 'sta' else None
                if isinstance(src, tuple):
                    st.zpsrc[v] = src
                else:
                    st.zpsrc.pop(v, None)
        elif mn in ('and', 'ora', 'eor', 'adc', 'sbc', 'asl', 'lsr', 'rol', 'ror') \
                and mode in ('imm', 'acc', 'zp', 'zpx', 'abs', 'absx', 'absy', 'izx', 'izy'):
            if mode == 'acc' or mn in ('and', 'ora', 'eor', 'adc', 'sbc'):
                if mn == 'and' and mode == 'imm' and isinstance(st.a, int):
                    st.a &= v
                elif mn == 'ora' and mode == 'imm' and isinstance(st.a, int):
                    st.a |= v
                elif mn == 'eor' and mode == 'imm' and isinstance(st.a, int):
                    st.a ^= v
                else:
                    st.a = None
                setz(st.a if isinstance(st.a, int) else None)
            if mn in ('adc', 'sbc', 'asl', 'lsr', 'rol', 'ror'):
                st.carry = None
            if mode != 'acc' and mn in ('asl', 'lsr', 'rol', 'ror'):
                st.z = None
        elif mn in ('cmp', 'cpx', 'cpy', 'bit'):
            st.z = None
            if mn != 'bit':
                st.carry = None
        elif mn in ('inc', 'dec'):
            st.z = None
        elif mn == 'plp':
            st.carry = st.z = None
        elif mn == 'tsx':
            st.x = None
            st.z = None

    # -- calls ---------------------------------------------------------------
    def after_call(self, t, st):
        res = self.simulate(t, st)
        if res is not None:
            return res
        st = st.copy()
        dirty = t in self.dirty
        st.regs_unknown()
        if dirty:
            # the callee's exits seen in the previous pass, for this context
            s2 = st.copy()
            self.fix_own_window(t[0], s2)
            ex = self.prev_exits.get((t[0], t[1], s2.key()))
            st.sel = None
            if ex and len(ex) == 1:
                st.r6, st.r7, st.stack = next(iter(ex))
            else:
                st.r6 = st.r7 = None
        return st

    def simulate(self, t, st0, limit=40):
        """Straight-line abstract execution of a small bank-switch helper.
        Returns the state after its RTS, or None if it isn't one."""
        b, a = t
        st = st0.copy()
        st.pushes = ()
        touched = False
        for _ in range(limit):
            if (b, a) in self.push_hints:
                h = self.push_hints[(b, a)]
                st.stack = (st.stack + (st.r7,))[-STACK_DEPTH:]
                a = int(h['resume'], 16)
                continue
            if (b, a) in self.pop_hints:
                h = self.pop_hints[(b, a)]
                if not st.stack:
                    return None
                top = st.stack[-1]
                st.stack = st.stack[:-1]
                st.a = None if top is None else self.byte(top, self.home[top])
                a = int(h['resume'], 16)
                touched = True
                continue
            ins = self.decode(b, a)
            if ins is None:
                return None
            mn = ins.mn
            if mn == 'rts':
                if not touched:
                    return None
                st.regs_unknown()
                return st
            if mn in ('jsr', 'rti', 'brk') or ins.mode == 'ind':
                return None
            if mn in BRANCHES:
                tk = self.branch_known(mn, st)
                if tk is None:
                    return None
                a = ins.value if tk else a + 2
                continue
            if mn == 'jmp':
                bb = self.window_bank(ins.value, st)
                if bb is None:
                    return None
                b, a = bb, ins.value
                continue
            if ins.mode in ('abs',) and ins.value == 0x8001 and mn in WRITES:
                touched = True
            if mn == 'lda' and ins.mode == 'abs' and ins.value == 0xA000:
                # reads the bank number byte at the start of the $A000 bank
                bb = self.window_bank(0xA000, st)
                st.a = None if bb is None else self.byte(bb, 0xA000)
                a += 3
                continue
            if mn in ('lda', 'ldx', 'ldy', 'sta', 'stx', 'sty', 'inc', 'dec') \
                    and ins.mode in ('zp', 'zpx', 'abs', 'absx', 'absy') and ins.value < 0x8000:
                # RAM access (bank stack bookkeeping): only loads lose values
                if mn in ('lda', 'ldx', 'ldy'):
                    setattr(st, mn[2], None)
                a += ins.length
                continue
            self.step(ins, st)
            a += ins.length
        return None

    def compute_dirty(self):
        """Routines that can change R6/R7 (write $8001 or call such a routine)."""
        # reachability inside each routine through intra edges
        writes = set(self.writes8001)
        calls = self.calls
        routines = set(self.callees)
        body = {}
        for r in routines:
            seen = {r}
            todo = [r]
            while todo:
                n = todo.pop()
                for s in self.succ.get(n, ()):
                    if s not in seen and s not in routines:
                        seen.add(s)
                        todo.append(s)
                    elif s in routines and s != r:
                        # tail jump into another routine
                        seen.add(s)
            body[r] = seen
        dirty = set()
        changed = True
        while changed:
            changed = False
            for r in routines:
                if r in dirty:
                    continue
                for n in body[r]:
                    if n in writes or (n in routines and n != r and n in dirty) or \
                            any(c in dirty for c in calls.get(n, ())):
                        dirty.add(r)
                        changed = True
                        break
        self.dirty = dirty
        self.bodies = body

    # -- jump tables ---------------------------------------------------------
    def jump_engine(self, t):
        """Konami inline-table engine: asl a / tay / iny / pla / sta zp / pla / sta zp+1."""
        b, a = t
        seq = []
        for _ in range(7):
            ins = self.decode(b, a)
            if ins is None:
                return None
            seq.append(ins)
            a += ins.length
        m = [i.mn for i in seq]
        if m == ['asl', 'tay', 'iny', 'pla', 'sta', 'pla', 'sta'] and seq[0].mode == 'acc':
            self.engines.add(t)
            return 'inline'
        for h in self.hints.get('jump_engines', []):
            if parse_ba(h) == t:
                self.engines.add(t)
                return 'inline'
        return None

    def cdl_data(self, b, a, n):
        """Some byte of b:a..a+n-1 was only ever read as data in the CDL."""
        if self.cdl is None:
            return False
        h = self.home[b]
        return any(self.in_bank(b, a + k) and self.cdl.is_data_only(b, a + k - h)
                   for k in range(n))

    def plausible_code(self, b, a, n=4):
        """The first n instructions at (b, a) decode (or end the routine
        earlier) and aren't data in the CDL."""
        for _ in range(n):
            ins = self.decode(b, a)
            if ins is None or self.cdl_data(b, a, ins.length):
                return False
            if ins.mn in ('rts', 'rti', 'jmp', 'jsr'):
                return True
            a += ins.length
        return True

    def table_count_hint(self, b, a):
        for t in self.hints.get('table_lengths', []):
            if parse_ba(t['at']) == (b, a):
                return t['count']
        return None

    def inline_table(self, ins, st, kind):
        b = ins.bank
        start = ins.addr + 3
        self.read_word_table(b, start, st, 'words', ins)

    def read_word_table(self, b, start, st, kind, ins, split_hi=None, stride=2):
        """Read a table of code pointers at (b, start) and queue its targets."""
        old = self.tables.get((b, start))
        if old is not None and old.get('hinted'):
            self.queue_table(old, st)
            return
        n = self.table_count_hint(b, start)
        entries = []
        lowest = None
        i = 0
        while True:
            if n is not None and i >= n:
                break
            if split_hi is None:
                p = start + stride * i
                if not self.in_bank(b, p + 1):
                    break
                if n is None and i > 0 and ((b, p) in self.instrs or (b, p) in self.jumps
                                             or (b, p) in self.callees or (b, p) in self.tables):
                    break
                if n is None and lowest is not None and p >= lowest[1] and lowest[0] == b:
                    break
                w = self.byte(b, p) | self.byte(b, p + 1) << 8
            else:
                p = start + i
                ph = split_hi + i
                if not self.in_bank(b, p) or not self.in_bank(b, ph):
                    break
                if n is None and i > 0 and (split_hi > start and p >= split_hi):
                    break
                if n is None and i > 0 and ((b, p) in self.instrs or (b, ph) in self.instrs or
                                             (b, p) in self.datarefs or (b, ph) in self.datarefs):
                    break
                w = self.byte(b, p) | self.byte(b, ph) << 8
            if kind == 'rts':
                w = (w + 1) & 0xFFFF
            tb = self.lenient_bank(w, b, st)
            if tb is None or not self.plausible_code(tb, w):
                if n is None:
                    break
            entries.append((w, tb))
            if tb == b and (lowest is None or w < lowest[1]) and w > start:
                lowest = (tb, w)
            i += 1
        if old is not None:
            # the same table seen under another mapping: keep the longest guess
            if len(entries) > len(old['entries']):
                old['banks'] += [set() for _ in range(len(entries) - len(old['entries']))]
                old['entries'] = entries
            self.queue_table(old, st)
            return
        tab = {'kind': kind, 'entries': entries, 'hinted': n is not None,
               'by': (ins.bank, ins.addr), 'hi': split_hi,
               'banks': [set() for _ in entries]}
        self.tables[(b, start)] = tab
        self.queue_table(tab, st)

    def same_pair(self, x, y):
        return x == y or self.pairs.get(x) == y

    @staticmethod
    def resolved(tab):
        """Entries (pointer, bank) with the bank every context agreed on
        (None when the contexts disagree or none resolved it)."""
        if 'banks' not in tab:
            return tab['entries']
        out = []
        for (w, _), bs in zip(tab['entries'], tab['banks']):
            out.append((w, next(iter(bs)) if len(bs) == 1 else None))
        return out

    def lenient_bank(self, w, b, st):
        """Bank of a table entry for the length guess: the state's mapping,
        else the table's own bank or its pair partner."""
        tb = self.window_bank(w, st)
        if tb is None and 0xA000 <= w < 0xE000:
            for c in (b, self.pairs.get(b)):
                if c is not None and self.in_bank(c, w):
                    return c
        return tb

    def queue_table(self, tab, st):
        """Queue the entries of a code-pointer table under this context."""
        for i, (w, _) in enumerate(tab['entries']):
            tb = self.window_bank(w, st)
            if tb is None or not self.in_bank(tb, w) or not self.plausible_code(tb, w):
                continue
            if 'banks' in tab:
                tab['banks'][i].add(tb)
            self.callees.add((tb, w))
            self.push(tb, w, st, call=True)

    def indirect_jump(self, ins, st):
        v = ins.value
        lo = st.zpsrc.get(v)
        hi = st.zpsrc.get(v + 1)
        if v < 0x100 and isinstance(lo, tuple) and isinstance(hi, tuple) and \
                lo[0] == hi[0] == 'ind' and lo[1] == hi[1]:
            b = self.window_bank(lo[1], st)
            if b is not None:
                self.ptr_table(ins, b, lo[1], st)
                return
        if v < 0x100 and isinstance(lo, tuple) and isinstance(hi, tuple) and \
                lo[0] == hi[0] == 'tbl' and lo[2] == hi[2]:
            tlo, thi = lo[1], hi[1]
            b = self.window_bank(tlo, st)
            if b is not None and self.window_bank(thi, st) == b:
                if thi == tlo + 1:
                    self.read_word_table(b, tlo, st, 'words', ins)
                else:
                    self.read_word_table(b, tlo, st, 'split', ins, split_hi=thi)
                return
        if self.cdl_indirect(ins, st):
            return
        self.indirect_unresolved.append(('jmp-ind', ins.bank, ins.addr))

    def cdl_indirect(self, ins, st):
        """Targets of an indirect jump seen in the CDL traces."""
        if self.cdl is None:
            return False
        ts = self.cdl.indirect_targets(ins.bank, ins.addr)
        for (tb, ta) in ts:
            if self.in_bank(tb, ta):
                self.callees.add((tb, ta))
                self.push(tb, ta, st, call=True)
        if ts:
            self.cdl_resolved.add((ins.bank, ins.addr))
        return bool(ts)

    def rts_trick(self, ins, st):
        hi, lo = st.pushes[-2], st.pushes[-1]
        if isinstance(lo, tuple) and isinstance(hi, tuple) and lo[2] == hi[2]:
            b = self.window_bank(lo[1], st)
            if b is not None and self.window_bank(hi[1], st) == b:
                if hi[1] == lo[1] + 1:
                    self.read_word_table(b, lo[1], st, 'rts', ins)
                else:
                    self.read_word_table(b, lo[1], st, 'rts_split', ins, split_hi=hi[1])
                return
        if self.cdl_indirect(ins, st):
            return
        self.indirect_unresolved.append(('rts-push', ins.bank, ins.addr))

    # -- unreferenced code ---------------------------------------------------
    def unreferenced_scan(self):
        """Code right after the end of a routine that decodes as a plausible
        routine of its own (ends in rts/rti/jmp, no bad opcodes, branches stay
        inside, at least 4 instructions) is decoded too and marked."""
        self.unref = set()
        if not self.hints.get('scan_unreferenced', True):
            return
        changed = True
        while changed:
            changed = False
            ends = sorted(k for k, i in self.instrs.items() if i.mn in ('rts', 'rti', 'jmp'))
            occupied = self.occupied()
            for (b, a) in ends:
                i = self.instrs[(b, a)]
                s = a + i.length
                if (b, s) in self.instrs or (b, s) in occupied or not self.in_bank(b, s):
                    continue
                if (b, s) in self.datarefs or self.in_table(b, s):
                    continue
                if self.cdl is not None and self.cdl.known(b, s - self.home[b]):
                    continue
                if self.try_routine(b, s, occupied):
                    self.unref.add((b, s))
                    self.callees.add((b, s))
                    st = State()
                    self.fix_own_window(b, st)
                    self.push(b, s, st, call=True)
                    while self.work:
                        bb, aa, ss = self.work.popleft()
                        self.walk(bb, aa, ss)
                    changed = True
                    occupied = self.occupied()

    def in_table(self, b, a):
        for (tb, ta), t in self.tables.items():
            if tb != b:
                continue
            n = len(t['entries'])
            if t.get('hi') is None:
                if ta <= a < ta + 2 * n:
                    return True
            else:
                if ta <= a < ta + n or t['hi'] <= a < t['hi'] + n:
                    return True
        return False

    def occupied(self):
        occ = set()
        for (b, a), i in self.instrs.items():
            for k in range(i.length):
                occ.add((b, a + k))
        return occ

    def try_routine(self, b, a, occupied):
        start = a
        count = 0
        seen = set()
        while count < 200:
            if (b, a) in occupied or (b, a) in self.datarefs:
                return False
            ins = self.decode(b, a)
            if ins is None:
                return False
            for k in range(ins.length):
                if (b, a + k) in occupied:
                    return False
            seen.add(a)
            count += 1
            if ins.mn in BRANCHES:
                if not (start - 0x80 <= ins.value <= a + 0x80) or not self.in_bank(b, ins.value):
                    return False
            if ins.mn in ('rts', 'rti') or (ins.mn == 'jmp' and ins.mode == 'abs'):
                if ins.mn == 'jmp' and ins.value < 0x8000:
                    return False
                return count >= 4
            if ins.mn == 'jmp':
                return count >= 4
            if ins.mn == 'jsr' and ins.value < 0x8000:
                return False
            if ins.mode in ('abs', 'absx', 'absy') and ins.value < 0x0100 and ins.mn != 'jmp':
                return False   # absolute addressing of zero page: unlikely code
            if ins.mode in ('abs', 'absx', 'absy') and 0x0800 <= ins.value < 0x2000:
                return False   # RAM mirrors: unused by the game
            if ins.mode in ('abs', 'absx', 'absy') and 0x4020 <= ins.value < 0x6000:
                return False
            a += ins.length
        return False

    # -- final pass ----------------------------------------------------------
    def finish(self):
        """Resolve operand labels from the union of mappings each
        instruction was analysed with (conflicts -> number)."""
        for loc, ins in self.instrs.items():
            if ins.target == 'conflict':
                ins.target = None
                ins.comment = 'bank depends on the caller'
        # pointer immediates: lda #<x / sta zp / lda #>x / sta zp+1
        self.pointer_immediates()
        self.dpcm_tables()

    def dpcm_tables(self):
        """Hinted tables of DMC sample parameters (4 bytes per sample:
        $4010 rate, $4011 initial level, $4012 address, $4013 length).  The
        samples get labels; address = $C000 + 64 * byte, length = 16 * byte + 1."""
        self.dpcm = {}       # (bank, addr) of a table -> count
        self.samples = {}    # (bank, addr) -> length in bytes
        for t in self.hints.get('dpcm_tables', []):
            b, a = parse_ba(t['at'])
            self.dpcm[(b, a)] = t['count']
            for i in range(t['count']):
                start = 0xC000 + 64 * self.byte(b, a + 4 * i + 2)
                length = 16 * self.byte(b, a + 4 * i + 3) + 1
                sb = self.window_bank(start, State())
                if sb is None:
                    sb = t.get('sample_bank')
                if sb is None:
                    continue
                self.samples[(sb, start)] = max(length, self.samples.get((sb, start), 0))
                self.datarefs[(sb, start)].add((b, a))

    def pointer_immediates(self):
        by_bank = collections.defaultdict(list)
        for (b, a) in self.instrs:
            by_bank[b].append(a)
        for b, addrs in by_bank.items():
            addrs.sort()
            seq = [self.instrs[(b, a)] for a in addrs]
            for i in range(len(seq) - 3):
                w = seq[i:i + 4]
                if any(w[k + 1].addr != w[k].addr + w[k].length for k in range(3)):
                    continue
                if not (w[0].mode == 'imm' and w[2].mode == 'imm' and w[0].mn == w[2].mn == 'lda'):
                    continue
                if not (w[1].mn == w[3].mn == 'sta' and w[1].mode == w[3].mode == 'zp'
                        and w[3].value == w[1].value + 1):
                    continue
                val = w[0].value | w[2].value << 8
                if val < 0x8000:
                    continue
                maps = self.maps[(b, w[0].addr)]
                banks = set()
                for (r6, r7) in maps:
                    s = State()
                    s.r6, s.r7 = r6, r7
                    banks.add(self.window_bank(val, s))
                if len(banks) != 1 or None in banks:
                    continue
                tb = banks.pop()
                w[0].imm_label = ('<', tb, val)
                w[2].imm_label = ('>', tb, val)
                self.datarefs[(tb, val)].add((b, w[0].addr))


# ---------------------------------------------------------------------------
# emitter
# ---------------------------------------------------------------------------

class Emitter:
    def __init__(self, d):
        self.d = d
        self.labels = {}       # (bank, addr) -> name
        self.label_expr = {}   # (bank, addr) -> expression (label inside something)
        self.ram = set()
        self.make_labels()

    def kind_prefix(self, loc):
        d = self.d
        if loc in d.samples:
            return 'dpcm_'
        if loc in d.tables:
            return 'tbl_'
        if loc in d.callees:
            return 'sub_'
        if loc in d.instrs:
            return 'loc_'
        return 'data_'

    def make_labels(self):
        d = self.d
        refs = set()
        for loc, ins in d.instrs.items():
            if isinstance(ins.target, tuple):
                refs.add(ins.target)
            if ins.imm_label:
                refs.add(ins.imm_label[1:])
        refs |= set(d.callees) | set(d.jumps)
        for loc, t in d.tables.items():
            refs.add(loc)
            if t.get('hi') is not None:
                refs.add((loc[0], t['hi']))
            for (w, tb) in d.resolved(t):
                if tb is not None and d.in_bank(tb, w):
                    refs.add((tb, w))
        refs |= set(d.datarefs)
        refs = {r for r in refs if d.in_bank(*r)}
        # instruction coverage: label inside an instruction -> expression
        starts = {}
        for (b, a), ins in d.instrs.items():
            for k in range(1, ins.length):
                starts[(b, a + k)] = (b, a)
        self.inside = starts
        for (tb, ta), n in d.dpcm.items():
            refs.add((tb, ta))
            for k in range(1, 4 * n):
                if (tb, ta + k) in refs:
                    self.label_expr[(tb, ta + k)] = ((tb, ta), k)
        for r in sorted(refs):
            if r in starts and r not in d.instrs:
                base = starts[r]
                self.label_expr[r] = (base, r[1] - base[1])
                refs.add(base)
        for r in sorted(refs):
            if r in self.label_expr:
                continue
            b, a = r
            # "tbl+1": a data reference right after another data label
            prev = (b, a - 1)
            if r not in d.instrs and r not in d.callees and r not in d.jumps and \
                    prev in refs and prev not in d.instrs and prev not in self.label_expr \
                    and r not in d.tables and not self.is_table_hi(r):
                self.label_expr[r] = (prev, 1)
                continue
            self.labels[r] = '%s%02X%04X' % (self.kind_prefix(r), b, a)
        for r, (base, off) in list(self.label_expr.items()):
            if base not in self.labels:
                # chain (data+1 of data+1): resolve to the root
                while base in self.label_expr:
                    b2, o2 = self.label_expr[base]
                    base, off = b2, off + o2
                self.label_expr[r] = (base, off)

    def is_table_hi(self, r):
        for t in self.d.tables.values():
            if t.get('hi') is not None and (r[0], t['hi']) == r:
                return True
        return False

    def ref(self, loc):
        if loc in self.labels:
            return self.labels[loc]
        if loc in self.label_expr:
            base, off = self.label_expr[loc]
            return '%s+%d' % (self.labels[base], off)
        return None

    def ramname(self, v):
        if v < 0x100:
            n = 'zp_%02X' % v
        elif v < 0x800:
            n = 'ram_%04X' % v
        elif 0x6000 <= v < 0x8000:
            n = 'wram_%04X' % v
        else:
            return None
        self.ram.add((v, n))
        return n

    def operand(self, ins):
        d = self.d
        mn, mode, v = ins.mn, ins.mode, ins.value
        comment = ins.comment
        if mode in ('imp',):
            return '', comment
        if mode == 'acc':
            return 'a', comment
        if mode == 'imm':
            if ins.imm_label:
                op, tb, val = ins.imm_label
                return '#%s%s' % (op, self.ref((tb, val))), comment
            return '#$%02X' % v, comment
        if mode == 'rel':
            r = self.ref(ins.target) if isinstance(ins.target, tuple) else None
            return r or '$%04X' % v, comment
        if mode in ('zp', 'zpx', 'zpy', 'izx', 'izy'):
            n = self.ramname(v)
            body = {'zp': '%s', 'zpx': '%s,x', 'zpy': '%s,y', 'izx': '(%s,x)', 'izy': '(%s),y'}[mode]
            return body % n, comment
        # absolute modes
        name = None
        if v >= 0x8000:
            if mn in WRITES or mn in RMWS:
                name = MMC3.get(v & 0xE001)
                if name is None or (v & 0x1FFE) != 0:
                    name = '$%04X' % v
                    comment = comment or 'MMC3 register mirror'
            elif isinstance(ins.target, tuple):
                name = self.ref(ins.target)
            elif ins.target == 'bankid':
                name = 'BANK_NUMBER_A000'
            if name is None:
                name = '$%04X' % v
                if comment is None:
                    comment = 'ROM, bank unknown'
        elif v in REGS:
            name = REGS[v]
        elif 0x2008 <= v < 0x4000:
            name = '$%04X' % v
        else:
            name = self.ramname(v)
            if name is None:
                name = '$%04X' % v
            if v < 0x100 and mode != 'ind':
                name = 'a:' + name
        body = {'abs': '%s', 'absx': '%s,x', 'absy': '%s,y', 'ind': '(%s)'}[mode]
        return body % name, comment

    def routine_of(self, bank, addr):
        """The nearest routine label at or before (bank, addr)."""
        best = None
        for (bb, a), n in self.labels.items():
            if bb == bank and a <= addr and n.startswith('sub_') and (best is None or a > best[0]):
                best = (a, n)
        return best[1] if best else fmt(bank, addr)

    def cdl_data_comment(self, b, addr, d_labels):
        """'; CDL: read by ...' for the data block starting at a label."""
        d = self.d
        c = d.cdl
        h = d.home[b]
        end = addr + 1
        while end < h + BANK_SIZE and end not in d_labels and (b, end) not in d.instrs:
            end += 1
        offs = range(addr - h, end - h)
        if any(c.is_dpcm(b, o) for o in offs):
            return '; CDL: DMC sample data'
        if not any(c.is_read(b, o) for o in offs):
            return '; CDL: not read in the traces' if not any(c.is_code(b, o) for o in offs) else None
        if c.readers is None:
            return '; CDL: read'
        for o in offs:
            r = c.readers[b * BANK_SIZE + o]
            if r:
                loc = r - 1
                if loc & (1 << 24):
                    return '; CDL: read by code in RAM at $%04X' % (loc & 0xFFFF)
                off = loc & 0xFFFFFF
                rb = off >> 13
                if rb >= NUM_BANKS:
                    return '; CDL: read'
                ra = d.home[rb] + (off & 0x1FFF)
                return '; CDL: read by %s' % self.routine_of(rb, ra)
        return '; CDL: read'

    def operand_parts(self, i):
        """The operand bytes of an instruction as .byte expressions."""
        r = self.ref(i.target) if isinstance(i.target, tuple) else None
        if r and MODE_LEN[i.mode] == 2:
            return ['<' + r, '>' + r]
        n = MODE_LEN[i.mode]
        raw = [self.d.byte(i.bank, i.addr + 1 + j) if self.d.in_bank(i.bank, i.addr + 1 + j)
               else self.d.byte(i.straddle, i.addr + 1 + j) for j in range(n)]
        return ['$%02X' % x for x in raw]

    def emit_bank(self, b):
        d = self.d
        h = d.home[b]
        out = []
        out.append('; PRG bank %d ($%02X): 8 KB at $%04X-$%04X%s' % (
            b, b, h, h + BANK_SIZE - 1,
            ' (fixed)' if b in FIXED else ' (switchable)'))
        out.append('; Generated by tools/disasm.py.')
        out.append('')
        out.append('.segment "BANK_%02X"' % b)
        out.append('')
        a = h
        end = h + BANK_SIZE
        tables_here = {}
        for (tb, ta), t in d.tables.items():
            if tb == b:
                tables_here[ta] = t
        hi_tables = {}
        for ta, t in tables_here.items():
            if t.get('hi') is not None:
                hi_tables[t['hi']] = (ta, t)
        data_buf = []
        data_start = [None]
        last_exec = [True]

        def flush():
            last_exec[0] = True
            if data_buf:
                for i in range(0, len(data_buf), 16):
                    out.append('    .byte ' + ','.join('$%02X' % x for x in data_buf[i:i + 16]))
                data_buf.clear()

        def label(addr):
            n = d_labels.get(addr)
            if n:
                flush()
                if (b, addr) in d.unref:
                    out.append('; (unreferenced: found by the scan after a routine end)')
                elif (b, addr) in d.entry_names and d.entry_names[(b, addr)] in ('reset', 'nmi'):
                    out.append('; %s vector' % d.entry_names[(b, addr)].upper())
                if d.cdl is not None and (b, addr) not in d.instrs:
                    c = self.cdl_data_comment(b, addr, d_labels)
                    if c:
                        out.append(c)
                out.append('%s:' % n)
        d_labels = {a2: n for (bb, a2), n in self.labels.items() if bb == b}
        while a < end:
            label(a)
            ins = d.instrs.get((b, a))
            if ins is not None and ins.straddle is not None:
                flush()
                opnd, _ = self.operand(ins)
                first = ['$%02X' % ins.op] + self.operand_parts(ins)[:end - a - 1]
                out.append('    .byte %s ; %s %s (continues at the start of bank %d)'
                           % (', '.join(first), ins.mn, opnd, ins.straddle))
                a = end
                continue
            if a == h and (b, h) not in d.instrs:
                prev = [i for (bb, aa), i in d.instrs.items()
                        if i.straddle == b and aa + i.length > h]
                if prev:
                    i = prev[0]
                    k = h - i.addr          # bytes emitted in the other bank (incl. opcode)
                    rest = self.operand_parts(i)[k - 1:]
                    out.append('    .byte %s ; operand of the %s at %s (bank %d)'
                               % (', '.join(rest), i.mn, fmt(i.bank, i.addr), i.bank))
                    a += len(rest)
                    continue
            if ins is not None:
                # does another instruction start inside this one?
                clash = any((b, a + k) in d.instrs for k in range(1, ins.length)) or \
                    any((a + k) in d_labels for k in range(1, ins.length)
                        if (b, a + k) not in self.label_expr)
                if not clash and ins.mode == 'rel' and isinstance(ins.target, tuple) \
                        and ins.target[0] != b and self.ref(ins.target):
                    # a branch into the other bank of a 16 KB pair: ca65 can't
                    # range-check a branch across segments, ld65 can
                    flush()
                    r = self.ref(ins.target)
                    out.append('    .byte $%02X, <(%s - * - 1) ; %s %s (into bank %d)' % (
                        ins.op, r, ins.mn, r, ins.target[0]))
                    a += 2
                    continue
                if not clash:
                    flush()
                    if d.cdl is not None:
                        ex = d.cdl.executed(b, a - h)
                        if not ex and last_exec[0]:
                            out.append('; (not executed in the CDL traces)')
                        last_exec[0] = ex
                    opnd, comment = self.operand(ins)
                    line = '    %s %s' % (ins.mn, opnd) if opnd else '    %s' % ins.mn
                    if comment:
                        line = '%-40s ; %s' % (line, comment)
                    out.append(line.rstrip())
                    a += ins.length
                    continue
                # overlapping code (e.g. a BIT opcode skipping the next
                # instruction): emit the first byte as data
                flush()
                out.append('    .byte $%02X ; %s (overlapping code)' % (d.byte(b, a), ins.mn))
                a += 1
                continue
            t = tables_here.get(a)
            if t is not None and t.get('hi') is None and t['kind'] in ('words', 'rts'):
                flush()
                ok = True
                lines = []
                for i, (w, tb) in enumerate(d.resolved(t)):
                    p = a + 2 * i
                    if i > 0 and (p in d_labels or p + 1 in d_labels):
                        ok = False
                        break
                    r = self.ref((tb, w)) if tb is not None else None
                    if r is None:
                        r = '$%04X' % w
                    if t['kind'] == 'rts':
                        lines.append('    .addr %s-1' % r)
                    else:
                        lines.append('    .addr %s' % r)
                if ok and lines:
                    out.extend(lines)
                    a += 2 * len(lines)
                    continue
            for spl, key in ((t, 'lo'),) if (t is not None and t.get('hi') is not None) else ():
                pass
            if t is not None and t.get('hi') is not None and not any(
                    (a + i) in d_labels for i in range(1, len(t['entries']))):
                flush()
                names = []
                for (w, tb) in d.resolved(t):
                    r = self.ref((tb, w)) if tb is not None else None
                    names.append((r or '$%04X' % w) + ('-1' if t['kind'] == 'rts_split' else ''))
                out.append('    .lobytes ' + ', '.join(names))
                a += len(names)
                continue
            if a in hi_tables:
                ta, t2 = hi_tables[a]
                n = len(t2['entries'])
                if not any((a + i) in d_labels for i in range(1, n)):
                    flush()
                    names = []
                    for (w, tb) in d.resolved(t2):
                        r = self.ref((tb, w)) if tb is not None else None
                        names.append((r or '$%04X' % w) + ('-1' if t2['kind'] == 'rts_split' else ''))
                    out.append('    .hibytes ' + ', '.join(names))
                    a += n
                    continue
            if (b, a) in d.dpcm:
                flush()
                n = d.dpcm[(b, a)]
                out.append('; DMC samples: rate ($4010), level ($4011), address ($4012: (sample - $C000) / 64),')
                out.append('; length ($4013: (bytes - 1) / 16)')
                for i in range(n):
                    p = a + 4 * i
                    start = 0xC000 + 64 * d.byte(b, p + 2)
                    sbs = [k for k in d.samples if k[1] == start]
                    lab = self.ref(sbs[0]) if len(sbs) == 1 else None
                    third = '<((%s - $C000) >> 6)' % lab if lab else '$%02X' % d.byte(b, p + 2)
                    out.append('    .byte $%02X, $%02X, %s, $%02X' % (
                        d.byte(b, p), d.byte(b, p + 1), third, d.byte(b, p + 3)))
                a += 4 * n
                continue
            # vectors
            if b == 31 and a == 0xFFFA:
                flush()
                out.append('; CPU vectors')
                for k in range(3):
                    w = d.byte(31, a) | d.byte(31, a + 1) << 8
                    loc = d.window_bank(w, State())
                    r = self.ref((31, w)) if loc == 31 else None
                    out.append('    .addr %s' % (r or ('$%04X' % w)) +
                               ('' if r else '    ; %s' % ('IRQ: JMP in RAM, written by the game' if k == 2 else '')))
                    a += 2
                continue
            data_buf.append(d.byte(b, a))
            a += 1
        flush()
        out.append('')
        return '\n'.join(out)

    def emit_ram(self):
        out = ['; RAM placeholders: every RAM address the code uses as an operand.',
               '; zp_XX = zero page, ram_XXXX = $0100-$07FF, wram_XXXX = $6000-$7FFF.',
               '; Placeholders mean "not named yet" (book: Contributing).',
               '; Generated by tools/disasm.py.', '']
        for v, n in sorted(self.ram):
            out.append('%-12s = $%02X' % (n, v) if v < 0x100 else '%-12s = $%04X' % (n, v))
        out.append('')
        return '\n'.join(out)


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------

def coverage(d):
    """Per bank: bytes that are code / data (referenced or table) / unknown."""
    res = []
    for b in range(NUM_BANKS):
        h = d.home[b]
        code = set()
        for (bb, a), ins in d.instrs.items():
            if bb == b:
                for k in range(ins.length):
                    if a + k < h + BANK_SIZE:
                        code.add(a + k)
            elif ins.straddle == b:
                code.update(x for x in range(a, a + ins.length) if x >= h)
        data = set()
        for (tb, ta), t in d.tables.items():
            if tb == b:
                n = len(t['entries'])
                if t.get('hi') is None:
                    data |= set(range(ta, ta + 2 * n))
                else:
                    data |= set(range(ta, ta + n)) | set(range(t['hi'], t['hi'] + n))
        # data runs: from each data label to the next label/code (only the
        # labelled byte is certain; count the run up to the next label)
        refs = sorted(a for (bb, a) in d.datarefs if bb == b and a not in code)
        marks = sorted(set(a for (bb, a) in d.instrs if bb == b) |
                       set(a for (bb, a) in d.datarefs if bb == b) |
                       set(a for (bb, a) in d.tables if bb == b))
        import bisect
        for r in refs:
            i = bisect.bisect_right(marks, r)
            nxt = marks[i] if i < len(marks) else h + BANK_SIZE
            for a in range(r, min(nxt, h + BANK_SIZE)):
                if a in code:
                    break
                data.add(a)
        if b == 31:
            data |= set(range(0xFFFA, 0x10000))
        for (sb, sa), n in d.samples.items():
            if sb == b:
                data |= set(range(sa, sa + n))
        for (tb, ta), n in d.dpcm.items():
            if tb == b:
                data |= set(range(ta, ta + 4 * n))
        data -= code
        # trailing $FF fill
        fill = 0
        a = h + BANK_SIZE - 1
        while a >= h and d.byte(b, a) == 0xFF and a not in code and a not in data:
            fill += 1
            a -= 1
        unknown = BANK_SIZE - len(code) - len(data)
        res.append((b, h, len(code), len(data), unknown, fill))
    return res


def cdl_report(d):
    """How the static result compares with the CDL traces."""
    c = d.cdl
    lines = ['', '## Comparison with the CDL', '',
             '| bank | executed (opcode+operand) | of it decoded as code | decoded code never executed '
             '| read as data | read as data but decoded as code | DMC | windows seen |',
             '|---|---:|---:|---:|---:|---:|---:|---|']
    tot = [0] * 6
    for b in range(NUM_BANKS):
        h = d.home[b]
        code = set()
        for (bb, a), ins in d.instrs.items():
            if bb == b:
                code.update(x for x in range(a - h, a - h + ins.length) if x < BANK_SIZE)
            elif ins.straddle == b:
                code.update(x - h for x in range(a, a + ins.length) if x >= h)
        ex = sum(1 for i in range(BANK_SIZE) if c.is_code(b, i))
        exc = sum(1 for i in range(BANK_SIZE) if c.is_code(b, i) and i in code)
        nex = sum(1 for i in code if not c.is_code(b, i))
        rd = sum(1 for i in range(BANK_SIZE) if c.is_read(b, i))
        rdc = sum(1 for i in code if c.is_data_only(b, i))
        dm = sum(1 for i in range(BANK_SIZE) if c.is_dpcm(b, i))
        w = ' '.join('$%04X' % x for x in sorted(c.windows(b)))
        if c.planeb is not None and c.windows(b) - {h}:
            w += ' (home $%04X)' % h
        for k, v in enumerate((ex, exc, nex, rd, rdc, dm)):
            tot[k] += v
        lines.append('| %d ($%02X) | %d | %d | %d | %d | %d | %d | %s |' % (b, b, ex, exc, nex, rd, rdc, dm, w))
    lines.append('| **all** | **%d** | **%d** | **%d** | **%d** | **%d** | **%d** | |' % tuple(tot))
    lines += ['',
              '- executed instruction starts seeded from the CDL (not reached by the descent): %d'
              % len(d.cdl_seeds),
              '- indirect jumps resolved by the CDL\'s flows: %d' % len(d.cdl_resolved), '']
    return lines


def make_report(d, em, path, rom_sha1, cdl_path):
    cov = coverage(d)
    lines = ['# Disassembly report', '',
             'Generated by `tools/disasm.py` (do not edit by hand).', '',
             'ROM: TMNT III: The Manhattan Project (U), headerless PRG+CHR SHA-1 `%s`.' % rom_sha1,
             'CDL: %s.' % ('`%s`' % cdl_path if cdl_path else 'none (static analysis only)'),
             'Analysis passes: %d.' % d.passes, '',
             '## Coverage per PRG bank', '',
             '"data" is bytes from a data label (or a table) up to the next label; '
             '"unknown" is everything else (never referenced statically), of which '
             '"fill" is the trailing run of `$FF`.', '',
             '| bank | window | code | data | unknown | fill |',
             '|---|---|---:|---:|---:|---:|']
    tc = td = tu = 0
    for b, h, c, dd, u, f in cov:
        lines.append('| %d ($%02X) | $%04X | %d | %d | %d | %d |' % (b, b, h, c, dd, u, f))
        tc += c
        td += dd
        tu += u
    lines.append('| **all** | | **%d** (%.1f%%) | **%d** (%.1f%%) | **%d** (%.1f%%) | |' % (
        tc, 100.0 * tc / PRG_SIZE, td, 100.0 * td / PRG_SIZE, tu, 100.0 * tu / PRG_SIZE))
    lines += ['', '## Routines and labels', '',
              '- instructions decoded: %d' % len(d.instrs),
              '- routines (JSR targets, table entries, entry points): %d' % len(
                  [c for c in d.callees if c in d.instrs]),
              '- routines found by the unreferenced-code scan: %d' % len(d.unref),
              '- ROM operands whose bank is unknown (left as numbers): %d' % len(
                  set((b, a) for b, a, v in d.unknown_refs)),
              '- routines that can change the $A000/$C000 mapping: %d' % len(d.dirty),
              '']
    lines += ['## Jump tables', '',
              '| table | kind | entries | used by | length |', '|---|---|---:|---|---|']
    for (b, a), t in sorted(d.tables.items()):
        by = t.get('by')
        lines.append('| `%s` | %s | %d | %s | %s |' % (
            em.labels.get((b, a), fmt(b, a)), t['kind'], len(t['entries']),
            ('`%s`' % fmt(*by)) if by else 'hint',
            'hint' if t.get('hinted') else 'guessed'))
    if d.cdl is not None:
        lines += cdl_report(d)
    lines += ['', '## Unresolved indirect control flow', '',
              'Indirect jumps whose targets the static analysis could not find '
              '(to be resolved with the CDL or hints).', '']
    ind = sorted(set((k, b, a) for k, b, a in d.indirect_unresolved if k in ('jmp-ind', 'rts-push')))
    for k, b, a in ind:
        note = ''
        if any(eb == b and 0 <= a - ea < 40 for (eb, ea) in d.engines):
            note = ' (the dispatch of an inline-table engine: its tables are found at the callers)'
        if fmt(b, a) in d.hints.get('indirect_resolved', {}):
            note = ' (%s)' % d.hints['indirect_resolved'][fmt(b, a)]
        lines.append('- `%s` %s%s' % (fmt(b, a), k, note))
    if not ind:
        lines.append('- none')
    lines.append('')
    with open(path, 'w') as f:
        f.write('\n'.join(lines))


def make_cfg(d):
    c = ['# ld65 layout of the cartridge (iNES file): header, 32 PRG banks of 8 KB,',
         '# 32 CHR banks of 8 KB.  Generated by tools/disasm.py (from the hints\' "home").',
         '#',
         '# MMC3 in PRG mode 1: $8000 = bank 30 (fixed), $A000 = R7, $C000 = R6,',
         '# $E000 = bank 31 (fixed).  Each switchable bank is assembled at its home',
         '# window (book: Cartridge).',
         '',
         'MEMORY {',
         '    HEADER: start = $0000, size = $0010, file = %O, fill = yes;']
    for b in range(NUM_BANKS):
        c.append('    PRG_%02X: start = $%04X, size = $2000, file = %%O, fill = yes, fillval = $FF;'
                 % (b, d.home[b]))
    c.append('    CHR:    start = $0000, size = $40000, file = %O, fill = yes;')
    c += ['}', '', 'SEGMENTS {', '    HEADER:  load = HEADER, type = ro;']
    for b in range(NUM_BANKS):
        c.append('    BANK_%02X: load = PRG_%02X, type = ro;' % (b, b))
    c += ['    CHR:     load = CHR, type = ro;', '}', '']
    return '\n'.join(c)


# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('rom')
    here = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument('--hints', default=os.path.join(here, 'disasm_hints.json'))
    ap.add_argument('--cdl')
    ap.add_argument('--out', default='build/disasm')
    ap.add_argument('--report')
    args = ap.parse_args()
    data = open(args.rom, 'rb').read()
    if data[:4] == b'NES\x1a':
        data = data[16:]
    if len(data) != PRG_SIZE + CHR_SIZE:
        sys.exit('unexpected ROM size %d' % len(data))
    sha = hashlib.sha1(data).hexdigest()
    prg, chr_ = data[:PRG_SIZE], data[PRG_SIZE:]
    hints = json.load(open(args.hints)) if os.path.exists(args.hints) else {}
    cdl = cdlmod.load(args.cdl, PRG_SIZE, CHR_SIZE) if args.cdl else None
    d = Disassembler(prg, hints, cdl)
    d.run()
    em = Emitter(d)
    src = os.path.join(args.out, 'src')
    os.makedirs(src, exist_ok=True)
    for b in range(NUM_BANKS):
        with open(os.path.join(src, 'bank_%02X.asm' % b), 'w') as f:
            f.write(em.emit_bank(b))
    with open(os.path.join(src, 'ram.inc'), 'w') as f:
        f.write(em.emit_ram())
    with open(os.path.join(src, 'tmnt3.cfg'), 'w') as f:
        f.write(make_cfg(d))
    chrdir = os.path.join(args.out, 'assets', 'chr')
    os.makedirs(chrdir, exist_ok=True)
    for i in range(CHR_SIZE // 0x2000):
        with open(os.path.join(chrdir, 'chr_%02X.bin' % i), 'wb') as f:
            f.write(chr_[i * 0x2000:(i + 1) * 0x2000])
    rep = args.report or os.path.join(args.out, 'disasm_report.md')
    make_report(d, em, rep, sha, args.cdl)
    print('%d instructions, %d labels, %d tables' % (len(d.instrs), len(em.labels), len(d.tables)))


if __name__ == '__main__':
    main()
