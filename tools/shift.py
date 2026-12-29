#!/usr/bin/env python3
"""Shift test: build a ROM whose code and data sit at other addresses.

Milestone 3 ("shiftable source") means every reference between code and data
goes through a label, so that inserting or removing bytes anywhere keeps the
game working.  This tool builds a perturbed copy of the source to check that
(book: Shiftability):

    python3 tools/shift.py build [--out build/shift] [--amounts SPEC]
                                 [--labels P] [--seed S] [--banks LIST]

copies src/ to OUT/src, inserts filler bytes there and assembles
OUT/tmnt3.nes (plus .dbg/.map/.lbl).  The filler is $EA (NOP), harmless if
it ever runs.

Units.  Most even/odd bank pairs are one 16 KB block at $A000-$DFFF: code
runs from the end of the even bank into the odd one, tables continue across
the boundary (MERGED, found from the source: an odd bank whose first byte is
not under a label continues the bank before).  The shifted build links such
a pair as one memory area, so that what crosses $C000 stays contiguous.
Every other bank is a unit of its own.

Insertion points (per bank, SPEC bytes, see DEFAULT_AMOUNTS):

  * a bank that starts with its number byte ($20 + bank at $A000, read
    through BANK_NUMBER_A000 by push_bank_pair; also the $C000 banks 27-29):
    right after it, which stays in place;
  * the odd bank of a merged pair: before its first label (what comes before
    is the end of something that crosses the boundary);
  * bank 15 ($0F): after its DMC sample, which starts the bank and must stay
    64-byte aligned (its .align would eat 64 bytes, more than the bank has);
  * other banks: at the start ($1E at $8000, $1F at $E000: the DMC samples
    there have their .align, the CPU vectors their .assert).

The bytes come out of the unit's free space: what the linker fills at the
end of a bank, then the regions of FREE (bytes nothing reads: $FF runs and
stale copies of other banks' bytes, see FREE), trimmed from their end.  A
unit without free space can be shifted by ROTATE: a routine at its end
(reached only through its label, after an rts/jmp) is moved to the
insertion point, which shifts everything between by its size.

SPEC: "default", "alt" (another assignment), "max" (each unit by as much as
its free space allows, up to 256 bytes), a number for every bank, or
"BB=N,BB=N" (others 0); --banks limits the shift to some banks.

  * --labels P: also one byte before a fraction P of the data labels (a label
    whose next statement is data, after a .byte line), chosen with --seed,
    within each unit's free space.  This moves data blocks relative to each
    other: it catches tables indexed past their label into the next block.
    Labels with a "; LAYOUT:" comment are not moved (the block before is read
    past its end into them on purpose), nor labels after an .align.

Then run the emulator suite on it (`make shift-test`), or compare it with
the normal build (`python3 tools/shift.py diff`): the bytes that differ
(apart from the moved ones) are the relocated references, one line of
source each.  Line numbers in OUT/src are those of src/ (fillers replace
comment lines or are appended to .byte lines).

    python3 tools/shift.py scan [--list]

lists references that are still hardcoded numbers in the source, in the
forms tools/refscan.py describes; exit status 1 if there are any. --list
also prints the candidates to check (lines marked [num] or [unreached],
labels with a LAYOUT: comment are the checked ones).

Both builds get -D VERIFY (see tools/shift_check.py): OUT/base/tmnt3.nes is
the unshifted twin the emulator check compares with.
"""
import argparse
import os
import random
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import srcmap  # noqa: E402

ROOT = srcmap.ROOT
FILLER = 0xEA
NBANKS = 32

# Bytes inserted per bank by default: different values for neighbouring
# banks, so that a label written in the wrong bank (only its low 16 bits
# used) is caught too; within each unit's free space (see FREE).
DEFAULT_AMOUNTS = {
    0x00: 3, 0x01: 7, 0x02: 11, 0x03: 5, 0x04: 0, 0x05: 0, 0x06: 6, 0x07: 10,
    0x08: 13, 0x09: 2, 0x0A: 4, 0x0B: 12, 0x0C: 8, 0x0D: 3, 0x0E: 5, 0x0F: 9,
    0x10: 7, 0x11: 1, 0x12: 10, 0x13: 6, 0x14: 2, 0x15: 11, 0x16: 12, 0x17: 4,
    0x18: 3, 0x19: 1, 0x1A: 6, 0x1B: 9, 0x1C: 13, 0x1D: 5, 0x1E: 14, 0x1F: 8,
}
ALT_AMOUNTS = {
    0x00: 12, 0x01: 2, 0x02: 6, 0x03: 13, 0x04: 0, 0x05: 0, 0x06: 9, 0x07: 3,
    0x08: 5, 0x09: 11, 0x0A: 14, 0x0B: 1, 0x0C: 10, 0x0D: 7, 0x0E: 13, 0x0F: 4,
    0x10: 2, 0x11: 9, 0x12: 13, 0x13: 9, 0x14: 8, 0x15: 3, 0x16: 1, 0x17: 11,
    0x18: 2, 0x19: 2, 0x1A: 12, 0x1B: 7, 0x1C: 3, 0x1D: 10, 0x1E: 6, 0x1F: 1,
}

# Free space: (bank, start, end) in the normal build's layout (end
# exclusive), bytes nothing reads.  Evidence: never read in the CDL traces
# (cdl/tmnt3.cdl), after the bank's last label, and $FF or the same bytes at
# the same addresses as another bank (what was left in the EPROM image from
# an earlier build).
FREE = [
    (0x01, 0xDFA6, 0xE000),   # after tbl_enemy_types_80: bank $09's bytes, then $FF
    (0x03, 0xDFDF, 0xE000),   # $FF
    (0x07, 0xDE71, 0xE000),   # bank $0F's tail ("MSTR", "911008": an older bank 31)
    (0x09, 0xDEED, 0xE000),   # after data_09DED1: bank $11's bytes
    (0x0B, 0xDE66, 0xE000),   # bank $13's bytes, then $FF
    (0x0D, 0xDE6E, 0xE000),   # bank $15's bytes, then $FF
    (0x0E, 0xB67F, 0xC000),   # after vram_screen_25: bank $16's bytes
    (0x0F, 0xDFCF, 0xE000),   # $FF, "MSTR", "911008"
    (0x11, 0xDC00, 0xE000),   # after metasprite_1_EA: bank $19's bytes, then $FF
    (0x13, 0xDFDF, 0xE000),   # $FF
    (0x15, 0xDFC9, 0xE000),   # $FF
    (0x17, 0xDD05, 0xE000),   # bank $1F's bytes ($FF, "MSTR", "911008", vectors)
    (0x19, 0xDFFC, 0xE000),   # $FF
    (0x1A, 0xBFB8, 0xC000),   # $FF
    (0x1B, 0xDFE0, 0xE000),   # $FF
    (0x1C, 0xDFB8, 0xE000),   # $FF
    (0x1D, 0xDFBD, 0xE000),   # $FF
    (0x1E, 0x9FB8, 0xA000),   # $FF
    (0x1F, 0xFE9D, 0xFFEF),   # $FF up to data_1FFFEF (the version byte)
]

# Units without free space: the routine at the end of the unit moved to the
# insertion point of its first bank (it is only called with the pair mapped).
ROTATE = {
    0x04: "sub_05DFF1",       # 15 bytes; jsr'd from banks 4/5 code only
}

# Banks that start with something aligned (.align): the filler before it
# grows to the alignment (bank 31: the DMC samples, 64 bytes).
ALIGNED_START = {0x1F: 64}

# Banks whose first byte is the bank number ($20 + bank).
NUMBER_BYTE = {b for b in range(0x1B) if b % 2 == 0} | {0x1B, 0x1C, 0x1D}


def parse_amounts(spec, banks):
    if spec in ("default", "alt"):
        amounts = dict(DEFAULT_AMOUNTS if spec == "default" else ALT_AMOUNTS)
    elif re.fullmatch(r"\d+", spec):
        amounts = {b: int(spec) for b in range(NBANKS)}
    else:
        amounts = {b: 0 for b in range(NBANKS)}
        for item in spec.split(","):
            b, n = item.split("=")
            amounts[int(b, 16)] = int(n)
    if banks:
        keep = {int(b, 16) for b in banks.split(",")}
        amounts = {b: (n if b in keep else 0) for b, n in amounts.items()}
    return amounts


LABEL_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):")
DATA_RE = re.compile(r"^\s*\.(byte|word|addr|dbyt|res|incbin)\b")
BYTE_RE = re.compile(r"^(\s*\.byte\s+)([^;]*?)(\s*;.*)?$")


def bank_path(srcdir, b):
    return os.path.join(srcdir, "bank_%02X.asm" % b)


def is_stmt(line):
    """A line that emits bytes: data or an instruction (not a label, a
    comment or a directive such as .align, .assert, .if)."""
    s = line.split(";")[0].strip()
    if not s or LABEL_RE.match(s):
        return False
    if s.startswith("."):
        return bool(DATA_RE.match(s))
    return True


def is_insn(line):
    """An instruction (a mnemonic or a hw.inc macro), not data or a directive."""
    s = line.split(";")[0].strip()
    return bool(re.match(r"^[a-z]{3}(\s|$)", s)) or bool(re.match(r"^(ppu|apu|joy|oamdma|mmc3\w*)_[a-z]{3}\s", s))


def first_label_line(lines):
    """Index of the first label line, and whether a statement comes before it."""
    seen_stmt = False
    for i, line in enumerate(lines):
        if LABEL_RE.match(line):
            return i, seen_stmt
        if is_stmt(line) and not line.strip().startswith(".segment"):
            seen_stmt = True
    return None, seen_stmt


def merged_pairs(srcdir):
    """Even banks whose odd partner continues them (see the module doc)."""
    out = set()
    for b in range(1, 0x1A, 2):
        lines = open(bank_path(srcdir, b)).read().split("\n")
        _i, stmt_first = first_label_line(lines)
        if stmt_first and b not in NUMBER_BYTE:
            out.add(b - 1)
    return out


def units(merged):
    """[(banks...)]: the merged pairs and the single banks."""
    out, b = [], 0
    while b < NBANKS:
        if b in merged:
            out.append((b, b + 1))
            b += 2
        else:
            out.append((b,))
            b += 1
    return out


def bank_used_end(m):
    """{bank: end address of the last emitted byte}."""
    end = {}
    for a, size, _p, _l in m.entries():
        b = a >> 16
        end[b] = max(end.get(b, 0), (a & 0xFFFF) + size)
    return end


def linker_free(m):
    end = bank_used_end(m)
    return {b: srcmap.HOME[b] + 0x2000 - end.get(b, srcmap.HOME[b]) for b in range(NBANKS)}


def free_space(m):
    lf = linker_free(m)
    regions = {b: [] for b in range(NBANKS)}
    for b, s, e in FREE:
        regions[b].append((s, e))
    return {b: lf[b] + sum(e - s for s, e in regions[b]) for b in range(NBANKS)}, regions, lf


def make_cfg(src_cfg, dst_cfg, merged):
    text = open(src_cfg).read()
    for b in sorted(merged):
        text, n = re.subn(r"(PRG_%02X:\s*start = \$A000, size = )\$2000" % b, r"\g<1>$4000", text)
        assert n == 1, "cfg: PRG_%02X" % b
        text, n = re.subn(r"\n\s*PRG_%02X:[^\n]*" % (b + 1), "", text)
        assert n == 1, "cfg: PRG_%02X" % (b + 1)
        text, n = re.subn(r"(BANK_%02X:\s*load = )PRG_%02X" % (b + 1, b + 1), r"\g<1>PRG_%02X" % b, text)
        assert n == 1, "cfg: BANK_%02X" % (b + 1)
    open(dst_cfg, "w").write(text)


class Edit:
    """The lines of one bank file in the shifted copy (line count kept)."""

    def __init__(self, path):
        self.path = path
        self.lines = open(path).read().split("\n")

    def save(self):
        open(self.path, "w").write("\n".join(self.lines))

    def insert_before(self, i, n, what="shift test"):
        """n filler bytes just before line i (a label or statement): on a
        comment/blank line between the previous statement and i, or appended
        to the previous line if it is a .byte line."""
        if not self.lines[i].strip() or self.lines[i].strip().startswith(";"):
            self.lines[i] = "\t.res\t%d, $%02X\t; %s" % (n, FILLER, what)
            return
        j = i - 1
        while j >= 0 and not is_stmt(self.lines[j]) and not LABEL_RE.match(self.lines[j]) \
                and not self.lines[j].strip().startswith("."):
            if not self.lines[j].strip() or self.lines[j].strip().startswith(";"):
                self.lines[j] = "\t.res\t%d, $%02X\t; %s" % (n, FILLER, what)
                return
            j -= 1
        if j >= 0 and self.append_bytes(j, n):
            return
        # a comment line between two instructions before line i (NOPs in
        # straight code do nothing)
        for k in range(i - 1, 0, -1):
            if self.lines[k].strip().startswith(";") and k + 1 < len(self.lines):
                p = k - 1
                while p > 0 and not is_stmt(self.lines[p]):
                    p -= 1
                q = k + 1
                while q < len(self.lines) and not is_stmt(self.lines[q]) and not LABEL_RE.match(self.lines[q]):
                    q += 1
                if is_insn(self.lines[p]) and (is_insn(self.lines[q]) or LABEL_RE.match(self.lines[q])):
                    self.lines[k] = "\t.res\t%d, $%02X\t; %s" % (n, FILLER, what)
                    return
        # on the line of a code label (NOPs before its first instruction)
        q = i + 1
        while q < len(self.lines) and not is_stmt(self.lines[q]):
            q += 1
        if LABEL_RE.match(self.lines[i]) and is_insn(self.lines[q]) \
                and self.lines[i].rstrip().endswith(":"):
            self.lines[i] = self.lines[i].rstrip() + "\t.res\t%d, $%02X\t; %s" % (n, FILLER, what)
            return
        raise SystemExit("%s:%d: nowhere to put %d filler bytes" % (self.path, i + 1, n))

    def append_bytes(self, j, n, value=FILLER):
        mm = BYTE_RE.match(self.lines[j])
        if not mm:
            return False
        self.lines[j] = mm.group(1) + mm.group(2) + "".join(", $%02X" % value for _ in range(n)) \
            + (mm.group(3) or "")
        return True

    def drop_bytes(self, j, keep):
        """Keep only the first `keep` items of the .byte line j."""
        mm = BYTE_RE.match(self.lines[j])
        if not mm:
            raise SystemExit("%s:%d: free space not in a .byte line" % (self.path, j + 1))
        items = [x.strip() for x in mm.group(2).split(",")]
        if keep <= 0:
            self.lines[j] = "; (shift test: %d free bytes taken)" % len(items)
        else:
            self.lines[j] = mm.group(1) + ",".join(items[:keep]) + (mm.group(3) or "")


def take_free(edits, m, b, region, n):
    """Remove the last n bytes of region (start, end) of bank b from the
    .byte lines that hold them."""
    _s, e = region
    cut = {}
    for a in range(((b << 16) | e) - n, (b << 16) | e):
        r = m.line_at(a)
        if r is None:
            raise SystemExit("bank $%02X: free byte $%04X has no source line" % (b, a & 0xFFFF))
        path, ln, la, _size = r
        if (path, ln) not in cut:
            cut[(path, ln)] = a - la
    for (path, ln), keep in cut.items():
        edits[os.path.basename(path)].drop_bytes(ln - 1, keep)


def insertion_line(ed, b, merged):
    """Line index before which bank b's filler goes."""
    lines = ed.lines
    seg = next(i for i, l in enumerate(lines) if l.startswith(".segment"))
    if b in NUMBER_BYTE:
        for i in range(seg + 1, len(lines)):
            if is_stmt(lines[i]):
                mm = re.match(r"^\s*\.byte\s+(\$([0-9A-F]{2})|BANK_NUMBER\(\w+\))\s*(;.*)?$", lines[i])
                if not mm or (mm.group(2) and int(mm.group(2), 16) != 0x20 + b):
                    raise SystemExit("bank $%02X: first statement is not its number byte" % b)
                return i + 1, i
        raise SystemExit("bank $%02X: empty" % b)
    if b - 1 in merged or b == 0x0F:
        if b == 0x0F:
            # after the DMC sample: before the first label that is not a sample
            for i in range(seg + 1, len(lines)):
                mm = LABEL_RE.match(lines[i])
                if mm and not mm.group(1).startswith("dpcm_sample"):
                    return i, None
        i, _ = first_label_line(lines)
        return i, None
    return seg + 1, None


def cmd_build(args):
    defines = () if args.no_verify else ("VERIFY",)
    base = srcmap.SrcMap.build("src", os.path.join(args.out, "base"), defines)
    free, regions, lf = free_space(base)
    merged = merged_pairs("src")
    if args.amounts == "max":
        # as much as each unit's free space allows (keeping 2 bytes), up to
        # $100, all at its first bank (bank 31: one 64-byte step)
        amounts = {b: 0 for b in range(NBANKS)}
        for unit in units(merged):
            n = max(0, min(0x100, sum(free[b] for b in unit) - 2))
            amounts[unit[0]] = min(n, 64) if unit[0] == 0x1F else n
        if args.banks:
            keep = {int(b, 16) for b in args.banks.split(",")}
            amounts = {b: (n if b in keep else 0) for b, n in amounts.items()}
    else:
        amounts = parse_amounts(args.amounts, args.banks)
    cost = dict(amounts)
    for b, al in ALIGNED_START.items():
        if cost[b]:
            cost[b] = (cost[b] + al - 1) // al * al
    dst = os.path.join(args.out, "src")
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree("src", dst)
    make_cfg(os.path.join(dst, "tmnt3.cfg"), os.path.join(dst, "tmnt3.cfg"), merged)
    edits = {os.path.basename(bank_path(dst, b)): Edit(bank_path(dst, b)) for b in range(NBANKS)}

    budget = {}
    report = []
    for unit in units(merged):
        want = sum(cost[b] for b in unit)
        have = sum(free[b] for b in unit)
        if want > have:
            sys.exit("banks %s: %d bytes to insert but only %d free" % (
                "/".join("$%02X" % b for b in unit), want, have))
        budget[unit] = have - want

    # fillers at the insertion points; a rotated block goes after the
    # number byte of its unit's first bank, as a macro (defined in the copy of
    # main.asm) that replaces that line, so that line numbers stay
    macros = []
    after_number = {}
    rotated = []
    if not args.no_rotate:
        for b0, label in ROTATE.items():
            if args.banks and amounts.get(b0, 0) == 0 and amounts.get(b0 + 1, 0) == 0:
                continue
            addr = base.labels[label]
            path, ln = base.line_at(addr)[:2]
            ed = edits[os.path.basename(path)]
            start = ln - 1
            while not LABEL_RE.match(ed.lines[start]):
                start -= 1
            block = ed.lines[start:]
            ed.lines[start:] = ["; (shift test: moved after the number byte of bank $%02X)" % b0] * len(block)
            after_number.setdefault(b0, []).extend(block)
            size = srcmap.HOME[addr >> 16] + 0x2000 - (addr & 0xFFFF)
            rotated.append((label, b0, size))
            # the block is now in another bank: its bytes count as inserted
            # there and as freed at the end of the unit
    for b in range(NBANKS):
        n = amounts[b]
        ed = edits[os.path.basename(bank_path(dst, b))]
        if not n and b not in after_number:
            continue
        i, numline = insertion_line(ed, b, merged)
        if numline is not None:
            if b in after_number:
                name = "shift_after_number_%02X" % b
                macros += [".macro %s" % name, ed.lines[numline]]
                if n:
                    macros.append("\t.res\t%d, $%02X" % (n, FILLER))
                macros += after_number[b] + [".endmacro"]
                ed.lines[numline] = "\t" + name
            else:
                ed.append_bytes(numline, n)
        else:
            ed.insert_before(i, n)
    if macros:
        main = os.path.join(dst, "main.asm")
        text = open(main).read().split("\n")
        k = next(i for i, l in enumerate(text) if l.startswith('.include "ram.inc"'))
        text[k] = text[k] + "\n" + "\n".join(macros)
        open(main, "w").write("\n".join(text))

    # data labels
    moved = 0
    if args.labels:
        rng = random.Random(args.seed)
        for unit in units(merged):
            cands = []
            for b in unit:
                ed = edits[os.path.basename(bank_path(dst, b))]
                cands += [(ed, i) for i in data_labels(ed.lines)]
            rng.shuffle(cands)
            for ed, i in cands:
                if budget[unit] <= 0:
                    break
                if rng.random() >= args.labels:
                    continue
                j = i - 1
                while j >= 0 and (not ed.lines[j].strip() or ed.lines[j].strip().startswith(";")):
                    j -= 1
                if j < 0 or "\n" in ed.lines[j] or not ed.append_bytes(j, 1):
                    continue
                budget[unit] -= 1
                moved += 1

    # take the bytes from the free space: the last bank of the unit first
    for unit in units(merged):
        need = sum(free[b] for b in unit) - budget[unit]
        for b in reversed(unit):
            if need <= 0:
                break
            k = min(need, lf[b])
            need -= k
            for reg in reversed(regions[b]):
                if need <= 0:
                    break
                k = min(need, reg[1] - reg[0])
                take_free(edits, base, b, reg, k)
                need -= k
        assert need <= 0

    for ed in edits.values():
        ed.save()
    rom, _dbg = srcmap.assemble(dst, args.out, defines, cfg=os.path.join(dst, "tmnt3.cfg"))
    print("%s: banks shifted by %s; %s; %d data labels moved by one byte" % (
        rom, " ".join("%02X:%d" % (b, n) for b, n in sorted(amounts.items()) if n),
        ", ".join("%s moved to bank $%02X (%d bytes)" % r for r in rotated) or "nothing rotated",
        moved))
    return 0


def data_labels(lines):
    """Line indexes of labels whose next statement is data.  A label followed
    by a comment with "LAYOUT:" is left out: the code reads the data before
    it past its end into this block (a fixed layout, explained there)."""
    found = []
    for i, line in enumerate(lines):
        if not LABEL_RE.match(line) or line.startswith("dpcm_sample"):
            continue
        j = i + 1
        fixed = "LAYOUT:" in line
        while j < len(lines) and (not lines[j].strip() or lines[j].strip().startswith(";")):
            fixed = fixed or "LAYOUT:" in lines[j]
            j += 1
        k = i - 1
        while k >= 0 and (not lines[k].strip() or lines[k].strip().startswith(";")):
            fixed = fixed or "LAYOUT:" in lines[k]
            k -= 1
        if k >= 0 and lines[k].strip().startswith(".align"):
            fixed = True
        if j < len(lines) and DATA_RE.match(lines[j]) and not fixed:
            found.append(i)
    return found


def cmd_diff(args):
    """Bytes that differ between the normal and the shifted build, per line."""
    a = srcmap.SrcMap.load(os.path.join(args.out, "base", "tmnt3.dbg"))
    b = srcmap.SrcMap.load(os.path.join(args.out, "tmnt3.dbg"))
    rom_a = open(os.path.join(args.out, "base", "tmnt3.nes"), "rb").read()[16:]
    rom_b = open(os.path.join(args.out, "tmnt3.nes"), "rb").read()[16:]

    def off(addr, merged_b):
        return srcmap.rom_offset(addr)

    nlines = nbytes = 0
    for path, lines in sorted(a.lines.items()):
        pb = os.path.join(args.out, "src", os.path.basename(path))
        bl = b.lines.get(pb, {})
        for ln, spans in sorted(lines.items()):
            sb = bl.get(ln)
            if not sb:
                continue
            da = b"".join(rom_a[off(x, 0):off(x, 0) + n] for x, n in spans)
            db = b"".join(rom_b[shifted_offset(x):shifted_offset(x) + n] for x, n in sb)
            if len(da) == len(db) and da != db:
                nlines += 1
                nbytes += sum(1 for x, y in zip(da, db) if x != y)
                if args.verbose:
                    print("%s:%d  %s -> %s" % (path, ln, da.hex(), db.hex()))
    print("%d lines with relocated bytes (%d bytes)" % (nlines, nbytes))
    return 0


def shifted_offset(addr):
    """PRG offset of an address of the shifted build (a merged pair's odd
    bank is linked as part of the even one: its addresses are $C000-$DFFF
    of the even bank's memory area, which lands at the same offsets)."""
    b, a = addr >> 16, addr & 0xFFFF
    if a >= 0xC000 and b % 2 == 0 and b < 0x1A and srcmap.HOME[b] == 0xA000:
        return b * 0x2000 + a - 0xA000
    return srcmap.rom_offset(addr)


# -- scan: hardcoded references left in the source ---------------------------
def cmd_scan(args):
    import refscan
    m = srcmap.SrcMap.build("src", os.path.join("build", "dbg"))
    rom = open(os.path.join("build", "dbg", "tmnt3.nes"), "rb").read()[16:]
    src = refscan.Source(m, rom)
    findings = refscan.scan(src)
    errors = [f for f in findings if f[0] in refscan.ERRORS]
    checks = [f for f in findings if f[0] not in refscan.ERRORS]
    for f in errors + (checks if args.list else []):
        print("%s:%d: %s: %s" % (f[1], f[2], f[0], f[3]))
    kinds = {}
    for f in findings:
        kinds[f[0]] = kinds.get(f[0], 0) + 1
    print("%d hardcoded ROM references (%s); %d candidates to check (%s)%s" % (
        len(errors), ", ".join("%s %d" % (k, n) for k, n in sorted(kinds.items()) if k in refscan.ERRORS) or "-",
        len(checks), ", ".join("%s %d" % (k, n) for k, n in sorted(kinds.items()) if k not in refscan.ERRORS) or "-",
        "" if args.list else " (--list shows them)"))
    return 1 if errors else 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build")
    p.add_argument("--out", default="build/shift")
    p.add_argument("--amounts", default="default")
    p.add_argument("--banks", default="")
    p.add_argument("--labels", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--no-verify", action="store_true",
                   help="without -D VERIFY (the random numbers then depend on timing: see tools/shift_check.py)")
    p.add_argument("--no-rotate", action="store_true", help="leave the units of ROTATE unshifted")
    p = sub.add_parser("diff")
    p.add_argument("--out", default="build/shift")
    p.add_argument("-v", "--verbose", action="store_true")
    p = sub.add_parser("scan", help="hardcoded ROM references left in the source")
    p.add_argument("--list", action="store_true", help="list the unchecked candidates")
    args = ap.parse_args(argv[1:])
    os.chdir(ROOT)
    return {"build": cmd_build, "diff": cmd_diff, "scan": cmd_scan}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
