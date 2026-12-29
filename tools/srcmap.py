#!/usr/bin/env python3
"""Map ROM addresses to source lines (and back) through ld65's debug file.

    python3 tools/srcmap.py addr 05:C59A          # which file/line emits $C59A of bank 5
    python3 tools/srcmap.py line src/bank_05.asm 120

Library use (tools/shift.py, tools/shift_diag.py):

    m = SrcMap.build(srcdir="src", outdir="build/dbg")   # assemble with -g
    m = SrcMap.load("build/dbg/tmnt3.dbg")
    m.line_at(0x05C59A)   -> (path, lineno, line_start_address, size)
    m.lines[path][lineno] -> [(address, size), ...]
    m.symbols             -> {name: value}
    m.labels              -> {name: address} (ROM labels: bank << 16 | address)

Addresses are bank << 16 | CPU address: bank BB of the cartridge at its
home window (src/tmnt3.cfg), e.g. $05C59A is $C59A of bank 5. rom_offset()
turns one into an offset in the PRG ROM (without the iNES header).
"""
import bisect
import os
import re
import subprocess
import sys

CA65 = os.environ.get("CA65", "ca65")
LD65 = os.environ.get("LD65", "ld65")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# home window of each PRG bank (src/tmnt3.cfg)
HOME = {b: (0xA000 if b % 2 == 0 else 0xC000) for b in range(0x1C)}
HOME.update({0x1C: 0xC000, 0x1D: 0xC000, 0x1E: 0x8000, 0x1F: 0xE000})


def rom_offset(addr):
    """PRG offset of a bank << 16 | address value."""
    b, a = addr >> 16, addr & 0xFFFF
    return b * 0x2000 + a - HOME[b]


def assemble(srcdir, outdir, defines=(), cfg=None, rom_name="tmnt3.nes", asset_dir=None):
    """Assemble srcdir/main.asm with debug info; returns (rom, dbg) paths."""
    os.makedirs(outdir, exist_ok=True)
    obj = os.path.join(outdir, "main.o")
    rom = os.path.join(outdir, rom_name)
    dbg = os.path.join(outdir, "tmnt3.dbg")
    cmd = [CA65, "-g", "-I", srcdir, "--bin-include-dir", asset_dir or os.path.join(ROOT, "assets"),
           "-o", obj]
    for d in defines:
        cmd += ["-D", d]
    cmd.append(os.path.join(srcdir, "main.asm"))
    subprocess.run(cmd, check=True)
    link = subprocess.run([LD65, "-C", cfg or os.path.join(srcdir, "tmnt3.cfg"),
                           "--dbgfile", dbg, "-m", os.path.join(outdir, "tmnt3.map"),
                           "-Ln", os.path.join(outdir, "tmnt3.lbl"),
                           "-o", rom, obj], stderr=subprocess.PIPE, text=True)
    sys.stderr.write(link.stderr)
    if link.returncode:
        sys.exit("%s failed (%s)" % (LD65, srcdir))
    return rom, dbg


def _kv(rest):
    out = {}
    for item in re.findall(r'(\w+)=("[^"]*"|[^,]*)', rest):
        out[item[0]] = item[1].strip('"')
    return out


class SrcMap:
    def __init__(self):
        self.files = {}      # file id -> path
        self.lines = {}      # path -> {lineno: [(addr, size), ...]}
        self.symbols = {}    # name -> value (labels and constants)
        self.labels = {}     # name -> bank << 16 | address (ROM labels)
        self.label_lines = {}  # name -> (path, lineno) where it is defined
        self.seg_bank = {}   # segment id -> bank
        self._starts = []    # sorted line start addresses
        self._entries = []   # parallel: (addr, size, path, lineno)

    @classmethod
    def build(cls, srcdir="src", outdir="build/dbg", defines=(), cfg=None):
        _, dbg = assemble(srcdir, outdir, defines, cfg=cfg)
        return cls.load(dbg)

    @classmethod
    def load(cls, dbgpath):
        m = cls()
        segs, spans, rawlines, syms = {}, {}, [], []
        with open(dbgpath) as f:
            for raw in f:
                kind, _, rest = raw.rstrip("\n").partition("\t")
                if kind not in ("file", "seg", "span", "line", "sym"):
                    continue
                kv = _kv(rest)
                if kind == "file":
                    m.files[int(kv["id"])] = kv["name"]
                elif kind == "seg":
                    mb = re.match(r"BANK_([0-9A-F]{2})$", kv["name"])
                    bank = int(mb.group(1), 16) if mb else None
                    segs[int(kv["id"])] = (int(kv["start"], 16), bank)
                elif kind == "span":
                    spans[int(kv["id"])] = (int(kv["seg"]), int(kv["start"]), int(kv["size"]))
                elif kind == "line":
                    if "span" in kv and "type" not in kv:
                        rawlines.append((int(kv["file"]), int(kv["line"]), kv["span"]))
                elif kind == "sym":
                    syms.append(kv)
        for kv in syms:
            if "val" not in kv:
                continue
            v = int(kv["val"], 16)
            m.symbols[kv["name"]] = v
            if kv.get("type") == "lab" and "seg" in kv:
                _start, bank = segs.get(int(kv["seg"]), (0, None))
                if bank is not None:
                    m.labels[kv["name"]] = bank << 16 | v
        entries = []
        for fid, lineno, spanlist in rawlines:
            path = m.files[fid]
            for sid in spanlist.split("+"):
                seg, start, size = spans[int(sid)]
                base, bank = segs[seg]
                if bank is None:
                    continue
                addr = bank << 16 | (base + start)
                m.lines.setdefault(path, {}).setdefault(lineno, []).append((addr, size))
                entries.append((addr, size, path, lineno))
        entries.sort()
        m._entries = entries
        m._starts = [e[0] for e in entries]
        return m

    def line_at(self, addr):
        """(path, lineno, line_address, size) of the line emitting addr, or None."""
        i = bisect.bisect_right(self._starts, addr) - 1
        while i >= 0:
            a, size, path, lineno = self._entries[i]
            if a <= addr < a + size:
                return path, lineno, a, size
            if a + size <= addr and (i == 0 or self._entries[i - 1][0] != a):
                return None
            i -= 1
        return None

    def entries(self):
        return iter(self._entries)


def parse_addr(s):
    s = s.replace("$", "")
    if ":" in s:
        b, a = s.split(":")
        return int(b, 16) << 16 | int(a, 16)
    return int(s, 16)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 1
    m = SrcMap.build()
    if argv[1] == "addr":
        for s in argv[2:]:
            r = m.line_at(parse_addr(s))
            print(s, "->", "%s:%d ($%02X:%04X, %d bytes)" % (r[0], r[1], r[2] >> 16, r[2] & 0xFFFF, r[3])
                  if r else "nothing")
    elif argv[1] == "line":
        path, ln = argv[2], int(argv[3])
        for p, lines in m.lines.items():
            if os.path.normpath(p) == os.path.normpath(path):
                for a, n in lines.get(ln, []):
                    print("$%02X:%04X (%d bytes)" % (a >> 16, a & 0xFFFF, n))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
