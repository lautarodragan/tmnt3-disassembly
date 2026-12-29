"""Code/Data Logger input for tools/disasm.py.

Formats understood (picked by content):

* FCEUX / Mesen ".cdl" (raw): one flag byte per PRG ROM byte, followed by
  one per CHR ROM byte (the CHR part may be missing).  PRG flags:
  0x01 code, 0x02 data, 0x0C the CPU window it was accessed through
  (FCEUX: 00=$8000 01=$A000 10=$C000 11=$E000), 0x10 indirect code,
  0x20 indirect data, 0x40 PCM (DMC sample) data.  Mesen uses 0x80 for
  "subroutine entry point" (FCEUX leaves it 0).

* The project's own tracer format, once it lands (cdl/README / book: CDL
  format), is added here; the interface the disassembler uses is the one of
  class Cdl below: per PRG offset, "executed opcode", "operand", "read as
  data", "DPCM", and the list of instruction starts.

The disassembler only needs:
    entry_points(bank) -> offsets (inside the 8 KB bank) of executed
                          instruction starts
    is_data_only(bank, off) -> read as data and never executed
    known(bank, off) -> touched at all
"""

import os

BANK = 0x2000

OPCODE = 0x01
OPERAND = 0x02
DATA = 0x04
DPCM = 0x08


class Cdl:
    def __init__(self, flags, nbanks):
        self.flags = flags          # bytearray, one byte per PRG byte (OPCODE/OPERAND/DATA/DPCM)
        self.nbanks = nbanks

    def entry_points(self, bank):
        base = bank * BANK
        f = self.flags
        return [i for i in range(BANK) if f[base + i] & OPCODE]

    def is_data_only(self, bank, off):
        v = self.flags[bank * BANK + off]
        return bool(v & (DATA | DPCM)) and not (v & (OPCODE | OPERAND))

    def is_code(self, bank, off):
        return bool(self.flags[bank * BANK + off] & (OPCODE | OPERAND))

    def known(self, bank, off):
        return bool(self.flags[bank * BANK + off])


def _from_fceux(raw, prg_size):
    """Raw FCEUX/Mesen flags.  'code' bytes are both opcodes and operands
    there; opcode starts are recovered by the disassembler's decode, so every
    code byte that begins a valid decode chain is offered as an entry: we mark
    as OPCODE the code bytes that follow a non-code byte (run starts), which
    is enough to seed the descent."""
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
    if len(raw) in (prg_size, prg_size + chr_size):
        return Cdl(_from_fceux(raw, prg_size), prg_size // BANK)
    raise SystemExit('%s: unknown CDL format (size %d)' % (path, len(raw)))
