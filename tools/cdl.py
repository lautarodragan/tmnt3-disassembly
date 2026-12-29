"""Code/Data Logger input for tools/disasm.py.

Formats understood (picked by content):

* **NESCDL v1**, the project's own tracer format (the emulator harness's
  `cdl/tmnt3.cdl` + `cdl/tmnt3.cdl.json`; see the format document next to
  the tracer).  Per PRG byte, plane A: 0x01 OPCODE, 0x02 OPERAND, 0x04 DATA,
  0x08 DMC, 0x10 SUB (JSR target), 0x20 JUMP, 0x40 INDIRECT, 0x80 ENTRY;
  plane B: 0x01-0x08 the CPU window ($8000/$A000/$C000/$E000) the byte was
  seen through, 0x10 PTRTAB, 0x20 RTSDISP, 0x40 INDDATA, 0x80 OAMDMA; then
  the CHR plane, the RAM planes and a u32 "reader" per PRG byte.  The JSON
  sidecar's "flows" give the bank reached by cross-bank JSR/JMP and the
  targets of indirect jumps.

* FCEUX / Mesen raw ".cdl": one flag byte per PRG ROM byte, optionally
  followed by one per CHR ROM byte.  PRG flags: 0x01 code, 0x02 data,
  0x0C the window (FCEUX), 0x10 indirect code, 0x20 indirect data,
  0x40 PCM data (Mesen: 0x80 subroutine entry).  Code bytes don't say which
  is an opcode, so only the starts of code runs are offered as entries.

The disassembler uses class Cdl below.
"""

import json
import os
import struct

BANK = 0x2000

# normalised flags (self.flags)
OPCODE = 0x01
OPERAND = 0x02
DATA = 0x04
DPCM = 0x08

# NESCDL plane B
WINDOWS = (0x8000, 0xA000, 0xC000, 0xE000)


class Cdl:
    def __init__(self, flags, nbanks, planeb=None, readers=None, sidecar=None, path=None):
        self.flags = flags          # bytearray, one byte per PRG byte (OPCODE/OPERAND/DATA/DPCM)
        self.nbanks = nbanks
        self.planeb = planeb        # NESCDL plane B or None
        self.readers = readers      # list of u32 (loc + 1) or None
        self.sidecar = sidecar or {}
        self.path = path
        self.far = self._far_targets()

    # -- per byte ------------------------------------------------------------
    def entry_points(self, bank):
        base = bank * BANK
        f = self.flags
        return [i for i in range(BANK) if f[base + i] & OPCODE]

    def is_data_only(self, bank, off):
        v = self.flags[bank * BANK + off]
        return bool(v & (DATA | DPCM)) and not (v & (OPCODE | OPERAND))

    def is_code(self, bank, off):
        return bool(self.flags[bank * BANK + off] & (OPCODE | OPERAND))

    def executed(self, bank, off):
        return bool(self.flags[bank * BANK + off] & OPCODE)

    def is_read(self, bank, off):
        return bool(self.flags[bank * BANK + off] & DATA)

    def is_dpcm(self, bank, off):
        return bool(self.flags[bank * BANK + off] & DPCM)

    def known(self, bank, off):
        return bool(self.flags[bank * BANK + off])

    def windows(self, bank):
        """CPU windows the bank's bytes were seen through (NESCDL only)."""
        if self.planeb is None:
            return set()
        seen = 0
        base = bank * BANK
        for i in range(BANK):
            seen |= self.planeb[base + i]
        return {w for k, w in enumerate(WINDOWS) if seen & (1 << k)}

    # -- sidecar -------------------------------------------------------------
    @staticmethod
    def parse_loc(s):
        """"prg:03C283@8283" -> (bank, cpu address); "cpu:00E3" -> (None, addr)."""
        kind, rest = s.split(':', 1)
        if kind == 'prg':
            off, addr = rest.split('@')
            return int(off, 16) >> 13, int(addr, 16)
        return None, int(rest, 16)

    def _far_targets(self):
        """(bank, addr) of a JSR/JMP/JMP (ind) -> set of (bank, addr) reached."""
        out = {}
        for fl in self.sidecar.get('flows', []):
            if fl.get('kind') not in ('jsr', 'jmp', 'jmp_ind', 'rts_dispatch'):
                continue
            try:
                src = self.parse_loc(fl['src'])
                dst = self.parse_loc(fl['dst'])
            except (KeyError, ValueError):
                continue
            if fl['kind'] in ('jsr', 'jmp'):
                # src is the instruction itself
                out.setdefault(src, set()).add(dst)
            else:
                out.setdefault(('ind',) + src, set()).add(dst)
        return out

    def far_bank(self, bank, addr):
        """The one bank a cross-bank JSR/JMP at (bank, addr) reached, or None."""
        d = self.far.get((bank, addr))
        if d and len({b for b, a in d}) == 1:
            return next(iter(d))[0]
        return None

    def indirect_targets(self, bank, addr):
        return sorted(t for t in self.far.get(('ind', bank, addr), ()) if t[0] is not None)


def _from_nescdl(raw, prg_size, chr_size, path):
    ver, hsize, p, c = struct.unpack_from('<HHII', raw, 8)
    if ver != 1 or p != prg_size or c != chr_size:
        raise SystemExit('%s: NESCDL version %d, PRG %d, CHR %d: not what this ROM needs'
                         % (path, ver, p, c))
    a = raw[hsize:hsize + p]
    b = raw[hsize + p:hsize + 2 * p]
    roff = hsize + 2 * p + c + 0x800 + 0x2000
    readers = None
    if len(raw) >= roff + 4 * p:
        readers = list(struct.unpack_from('<%dI' % p, raw, roff))
    flags = bytearray(p)
    for i in range(p):
        v = a[i]
        flags[i] = (v & 0x01) | (v & 0x02) | (v & 0x04) | (v & 0x08)
    side = {}
    sp = path + '.json' if not path.endswith('.json') else None
    if sp and os.path.exists(sp):
        with open(sp) as f:
            side = json.load(f)
    return Cdl(flags, p // BANK, planeb=bytes(b), readers=readers, sidecar=side, path=path)


def _from_fceux(raw, prg_size):
    out = bytearray(prg_size)
    prev_code = False
    for i in range(prg_size):
        v = raw[i]
        f = 0
        if v & 0x01:
            f |= OPERAND
            if not prev_code or (v & 0x80):
                f |= OPCODE
            prev_code = True
        else:
            prev_code = False
        if v & 0x02:
            f |= DATA
        if v & 0x40:
            f |= DPCM
        out[i] = f
    return out


def load(path, prg_size, chr_size):
    raw = open(path, 'rb').read()
    if raw[:6] == b'NESCDL':
        return _from_nescdl(raw, prg_size, chr_size, path)
    if len(raw) in (prg_size, prg_size + chr_size):
        return Cdl(_from_fceux(raw, prg_size), prg_size // BANK, path=path)
    raise SystemExit('%s: unknown CDL format (size %d)' % (path, len(raw)))
