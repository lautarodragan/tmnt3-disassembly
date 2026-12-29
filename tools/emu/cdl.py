"""The NES CDL (code/data log) of TMNT3: reader, writer, merge, report.

Format: docs/cdl-format.md (NESCDL v1). This module is the reference reader.

    from tools.emu.cdl import Cdl
    cdl = Cdl.load("cdl/tmnt3.cdl")
    cdl.prg_a[0x3F7A8] & Cdl.A_OPCODE        # the reset handler's first byte
    cdl.cpu_address(0x3C283)                  # 0x8283 ($8000 window)
    python3 -m tools.emu.cdl cdl/tmnt3.cdl    # coverage report
"""
import hashlib
import json
import os
import struct
import sys

MAGIC = b"NESCDL\0\0"
VERSION = 1
HEADER = 64
RAM_SIZE = 0x800
WRAM_SIZE = 0x2000
CPU_LOC = 0x01000000
NONE = 0xFFFFFFFF

FLOW_KINDS = {1: "jmp_ind", 2: "rts_dispatch", 3: "nmi", 4: "irq", 5: "brk",
              6: "jsr", 7: "jmp"}
FLOW_IDS = {v: k for k, v in FLOW_KINDS.items()}


def loc_str(loc):
    """'prg:03C283@8283' (PRG offset @ CPU address) or 'cpu:00E3'."""
    if loc is None or loc == NONE:
        return None
    if loc & CPU_LOC:
        return "cpu:%04X" % (loc & 0xFFFF)
    off = loc & 0xFFFFFF
    window = (loc >> 25) & 3
    return "prg:%06X@%04X" % (off, 0x8000 + window * 0x2000 + (off & 0x1FFF))


def parse_loc(text):
    if text is None:
        return NONE
    kind, rest = text.split(":")
    if kind == "cpu":
        return CPU_LOC | int(rest, 16)
    off, cpu = rest.split("@")
    off, cpu = int(off, 16), int(cpu, 16)
    return off | ((cpu - 0x8000) >> 13 & 3) << 25


class Cdl:
    # plane A (PRG)
    A_OPCODE, A_OPERAND, A_DATA, A_DMC = 0x01, 0x02, 0x04, 0x08
    A_SUB, A_JUMP, A_INDIRECT, A_ENTRY = 0x10, 0x20, 0x40, 0x80
    # plane B (PRG)
    B_W8000, B_WA000, B_WC000, B_WE000 = 0x01, 0x02, 0x04, 0x08
    B_PTRTAB, B_RTSDISP, B_INDDATA, B_OAMDMA = 0x10, 0x20, 0x40, 0x80
    # CHR plane
    C_BG, C_SPRITE, C_CPU = 0x01, 0x02, 0x04
    # context window use: one nibble per kind, bit w of a nibble = window
    # $8000 + w * $2000 (docs/cdl-format.md, "contexts")
    USE_KINDS = ("code", "data", "dmc", "oamdma")

    def __init__(self, prg_size, chr_size, rom=None, sha1=None, sha1_noheader=None):
        self.prg_size = prg_size
        self.chr_size = chr_size
        if rom is not None:
            sha1 = hashlib.sha1(rom).hexdigest()
            sha1_noheader = hashlib.sha1(rom[16:]).hexdigest()
        self.sha1 = sha1 or "0" * 40
        self.sha1_noheader = sha1_noheader or "0" * 40
        self.prg_a = bytearray(prg_size)
        self.prg_b = bytearray(prg_size)
        self.chr = bytearray(chr_size)
        self.ram = bytearray(RAM_SIZE)
        self.wram = bytearray(WRAM_SIZE)
        self.readers = [0] * prg_size
        self.flows = {}       # (kind, src, dst, ptr) -> count
        self.xdata = {}       # (reader_loc, bank) -> count
        self.contexts = {}    # (b8000, bA000, bC000, bE000) -> instructions
        self.context_use = {} # same key -> USE_* window mask (contexts traced with it)
        self.stats = {}
        self.scenarios = {}   # name -> frames, merged from the tracer

    # -- recording ------------------------------------------------------------

    def add_flow(self, kind, src, dst, ptr, count):
        key = (kind, src, dst, NONE if ptr is None else ptr)
        self.flows[key] = self.flows.get(key, 0) + count

    def add_xdata(self, loc, bank, count):
        self.xdata[(loc, bank)] = self.xdata.get((loc, bank), 0) + count

    @staticmethod
    def context_key(banks):
        return tuple((banks >> (8 * w)) & 0xFF for w in range(4)) if isinstance(banks, int) else tuple(banks)

    def add_context(self, banks, count):
        key = self.context_key(banks)
        self.contexts[key] = self.contexts.get(key, 0) + count

    def add_context_use(self, banks, use):
        key = self.context_key(banks)
        self.context_use[key] = self.context_use.get(key, 0) | use

    @classmethod
    def use_windows(cls, use, kind):
        """CPU windows (0x8000 ... 0xE000) of one kind ('code', 'data',
        'dmc', 'oamdma') in a context use mask."""
        nib = use >> (4 * cls.USE_KINDS.index(kind)) & 0xF
        return [0x8000 + 0x2000 * w for w in range(4) if nib >> w & 1]

    @classmethod
    def use_mask(cls, kind, windows):
        k = cls.USE_KINDS.index(kind)
        return sum(1 << (4 * k + ((w - 0x8000) >> 13 & 3)) for w in windows)

    # -- helpers ----------------------------------------------------------------

    def windows(self, off):
        """CPU windows (0x8000, 0xA000, 0xC000, 0xE000) the byte was seen in."""
        b = self.prg_b[off]
        return [0x8000 + 0x2000 * w for w in range(4) if b >> w & 1]

    def cpu_address(self, off):
        """The CPU address of PRG byte `off`, from the window it was seen in
        (the first, if several; None if never seen)."""
        w = self.windows(off)
        return w[0] + (off & 0x1FFF) if w else None

    def bank_windows(self):
        """{8 KB bank: set of windows its bytes were seen in}."""
        out = {}
        for off in range(self.prg_size):
            b = self.prg_b[off] & 0x0F
            if b:
                s = out.setdefault(off >> 13, set())
                for w in range(4):
                    if b >> w & 1:
                        s.add(0x8000 + 0x2000 * w)
        return out

    def coverage(self):
        code = sum(1 for v in self.prg_a if v & 3)
        data = sum(1 for v in self.prg_a if v & (self.A_DATA | self.A_DMC) and not v & 3)
        both = sum(1 for v in self.prg_a if v & 3 and v & (self.A_DATA | self.A_DMC))
        unknown = sum(1 for v in self.prg_a if not v & (3 | self.A_DATA | self.A_DMC))
        chr_used = sum(1 for v in self.chr if v)
        return {"prg": self.prg_size, "code": code, "data": data, "both": both,
                "unknown": unknown, "chr": self.chr_size, "chr_used": chr_used,
                "chr_bg": sum(1 for v in self.chr if v & self.C_BG),
                "chr_sprite": sum(1 for v in self.chr if v & self.C_SPRITE)}

    def report(self):
        c = self.coverage()
        lines = ["PRG %d bytes: code %d (%.1f%%), data %d (%.1f%%), code+data %d, unknown %d (%.1f%%)" % (
            c["prg"], c["code"], 100.0 * c["code"] / c["prg"], c["data"], 100.0 * c["data"] / c["prg"],
            c["both"], c["unknown"], 100.0 * c["unknown"] / c["prg"])]
        if c["chr"]:
            lines.append("CHR %d bytes: fetched %d (%.1f%%): background %d, sprites %d" % (
                c["chr"], c["chr_used"], 100.0 * c["chr_used"] / c["chr"], c["chr_bg"], c["chr_sprite"]))
        lines.append("per 8 KB bank (code/data/unknown bytes, windows):")
        bw = self.bank_windows()
        for bank in range(self.prg_size // 0x2000):
            seg = self.prg_a[bank * 0x2000:(bank + 1) * 0x2000]
            code = sum(1 for v in seg if v & 3)
            data = sum(1 for v in seg if v & 0x0C and not v & 3)
            unk = sum(1 for v in seg if not v & 0x0F)
            lines.append("  bank %02d %05X: %5d %5d %5d  %s" % (
                bank, bank * 0x2000, code, data, unk,
                " ".join("$%04X" % w for w in sorted(bw.get(bank, ())))))
        kinds = {}
        for (k, _, _, _), n in self.flows.items():
            kinds[k] = kinds.get(k, 0) + 1
        lines.append("flows: " + ", ".join("%s %d" % (FLOW_KINDS.get(k, k), n) for k, n in sorted(kinds.items())))
        lines.append("cross-bank data readers: %d, mapping contexts: %d" % (len(self.xdata), len(self.contexts)))
        return "\n".join(lines)

    # -- merge ------------------------------------------------------------------

    def merge(self, other):
        if (self.prg_size, self.chr_size) != (other.prg_size, other.chr_size):
            raise ValueError("CDL sizes differ")
        if self.sha1 != other.sha1 and "0" * 40 not in (self.sha1, other.sha1):
            raise ValueError("CDLs of different ROMs (%s, %s)" % (self.sha1, other.sha1))
        out = Cdl(self.prg_size, self.chr_size, sha1=self.sha1, sha1_noheader=self.sha1_noheader)
        out.prg_a = bytearray(a | b for a, b in zip(self.prg_a, other.prg_a))
        out.prg_b = bytearray(a | b for a, b in zip(self.prg_b, other.prg_b))
        out.chr = bytearray(a | b for a, b in zip(self.chr, other.chr))
        out.ram = bytearray(a | b for a, b in zip(self.ram, other.ram))
        out.wram = bytearray(a | b for a, b in zip(self.wram, other.wram))
        out.readers = [a or b for a, b in zip(self.readers, other.readers)]
        for src in (self, other):
            for k, n in src.flows.items():
                out.flows[k] = out.flows.get(k, 0) + n
            for k, n in src.xdata.items():
                out.xdata[k] = out.xdata.get(k, 0) + n
            for k, n in src.contexts.items():
                out.contexts[k] = out.contexts.get(k, 0) + n
            for k, u in src.context_use.items():
                out.context_use[k] = out.context_use.get(k, 0) | u
            for k, v in src.stats.items():
                out.stats[k] = out.stats.get(k, 0) + v
            for k, v in src.scenarios.items():
                out.scenarios[k] = out.scenarios.get(k, 0) + v
        return out

    # -- files ------------------------------------------------------------------

    def save(self, path):
        hdr = bytearray(HEADER)
        hdr[0:8] = MAGIC
        struct.pack_into("<HHII", hdr, 8, VERSION, HEADER, self.prg_size, self.chr_size)
        hdr[0x14:0x28] = bytes.fromhex(self.sha1)
        hdr[0x28:0x3C] = bytes.fromhex(self.sha1_noheader)
        with open(path, "wb") as f:
            f.write(hdr)
            f.write(self.prg_a)
            f.write(self.prg_b)
            f.write(self.chr)
            f.write(self.ram)
            f.write(self.wram)
            f.write(struct.pack("<%dI" % self.prg_size, *self.readers))
        side = {
            "format": "NESCDL", "version": VERSION,
            "rom_sha1": self.sha1, "rom_sha1_noheader": self.sha1_noheader,
            "prg_size": self.prg_size, "chr_size": self.chr_size,
            "flows": [{"kind": FLOW_KINDS.get(k, str(k)), "src": loc_str(s), "dst": loc_str(d),
                       "ptr": None if p == NONE else "%04X" % p, "count": n}
                      for (k, s, d, p), n in sorted(self.flows.items())],
            "xdata": [{"reader": loc_str(l), "bank": b, "count": n}
                      for (l, b), n in sorted(self.xdata.items())],
            "contexts": [self._context_json(k, self.contexts.get(k, 0))
                         for k in sorted(set(self.contexts) | set(self.context_use),
                                         key=lambda k: (-self.contexts.get(k, 0), k))],
            "stats": self.stats,
            "scenarios": dict(sorted(self.scenarios.items())),
        }
        with open(path + ".json", "w") as f:
            json.dump(side, f, indent=0, sort_keys=False)
            f.write("\n")

    def _context_json(self, key, count):
        out = {"banks": list(key), "count": count}
        if key in self.context_use:
            use = self.context_use[key]
            for kind in self.USE_KINDS:
                out[kind] = ["%04X" % w for w in self.use_windows(use, kind)]
        return out

    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            data = f.read()
        if data[:8] != MAGIC:
            raise ValueError("%s: not a NESCDL file" % path)
        version, hsize, prg, chr_ = struct.unpack_from("<HHII", data, 8)
        if version != VERSION:
            raise ValueError("%s: NESCDL version %d, this reader knows %d" % (path, version, VERSION))
        cdl = cls(prg, chr_, sha1=data[0x14:0x28].hex(), sha1_noheader=data[0x28:0x3C].hex())
        p = hsize
        cdl.prg_a[:] = data[p:p + prg]; p += prg
        cdl.prg_b[:] = data[p:p + prg]; p += prg
        cdl.chr[:] = data[p:p + chr_]; p += chr_
        cdl.ram[:] = data[p:p + RAM_SIZE]; p += RAM_SIZE
        cdl.wram[:] = data[p:p + WRAM_SIZE]; p += WRAM_SIZE
        cdl.readers = list(struct.unpack_from("<%dI" % prg, data, p))
        side_path = path + ".json"
        if os.path.exists(side_path):
            with open(side_path) as f:
                side = json.load(f)
            for fl in side.get("flows", []):
                cdl.add_flow(FLOW_IDS.get(fl["kind"], 0), parse_loc(fl["src"]), parse_loc(fl["dst"]),
                             None if fl["ptr"] is None else int(fl["ptr"], 16), fl["count"])
            for x in side.get("xdata", []):
                cdl.add_xdata(parse_loc(x["reader"]), x["bank"], x["count"])
            for ctx in side.get("contexts", []):
                cdl.add_context(ctx["banks"], ctx["count"])
                if "code" in ctx:
                    cdl.add_context_use(ctx["banks"], sum(
                        cls.use_mask(kind, [int(w, 16) for w in ctx.get(kind, [])])
                        for kind in cls.USE_KINDS))
            cdl.stats = side.get("stats", {})
            cdl.scenarios = side.get("scenarios", {})
        return cdl


if __name__ == "__main__":
    print(Cdl.load(sys.argv[1] if len(sys.argv) > 1 else "cdl/tmnt3.cdl").report())
