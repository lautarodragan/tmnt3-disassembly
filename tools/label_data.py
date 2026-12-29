#!/usr/bin/env python3
"""Put labels on data and turn pointer bytes into .addr, in src/bank_XX.asm.

The generated banks keep most data as rows of `.byte`. This tool edits
those rows in place (the ROM must not change: run `make` afterwards):

    python3 tools/label_data.py label 16 A061 map_screens_area2 "screens of area 2"
        split the .byte row that holds $A061 of bank $16 and put the label
        (and the comment, if given) before that byte
    python3 tools/label_data.py words 1E 8FBB 15 [--bank 1E] [--name-missing PREFIX]
        turn the 15 little-endian words at $8FBB into `.addr` lines; each
        target is written as an existing label of bank --bank (default: the
        same bank); with --name-missing, a target that has no label gets one named
        PREFIX_XXXX (in the target bank) -- only for data banks, where the
        placeholders are being replaced by names anyway
    python3 tools/label_data.py tobytes 12 B5CE B9FF
        rewrite the instructions in [$B5CE, $B9FF] of bank $12 as .byte rows
        (data the generator decoded as code: false sub_/loc_ labels there that
        nothing refers to are dropped, with their "(not executed ...)" lines)
    python3 tools/label_data.py --map FILE
        a batch: one command per line ("label ..." / "words ..."), # comments

Addresses come from a debug build (ca65 -g, ld65 --dbgfile) of the current
source into build/label_data/; a byte that is part of an instruction, or a
label that already exists, is refused. Every edit of a batch is checked
before anything is written.
"""
import os
import re
import shlex
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
OUT = os.path.join(ROOT, "build", "label_data")
BYTE_RE = re.compile(r"^(\s*)\.byte\s+(.*?)\s*(;.*)?$")
LABEL_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):")


def build_dbg():
    os.makedirs(OUT, exist_ok=True)
    obj = os.path.join(OUT, "main.o")
    dbg = os.path.join(OUT, "tmnt3.dbg")
    subprocess.check_call(["ca65", "-g", "-I", "src", "--bin-include-dir", "assets",
                           "-o", obj, "src/main.asm"], cwd=ROOT)
    subprocess.check_call(["ld65", "-C", "src/tmnt3.cfg", "--dbgfile", dbg,
                           "-o", os.path.join(OUT, "x.nes"), obj], cwd=ROOT)
    return dbg


def parse_dbg(path):
    files, spans, segs, lines, syms = {}, {}, {}, [], []
    for raw in open(path):
        kind, _, rest = raw.rstrip("\n").partition("\t")
        if kind not in ("file", "span", "seg", "line", "sym"):
            continue
        d = dict(re.findall(r'(\w+)=("[^"]*"|[^,]+)', rest))
        if kind == "file":
            files[d["id"]] = d["name"].strip('"')
        elif kind == "span":
            spans[d["id"]] = d
        elif kind == "seg":
            segs[d["id"]] = d
        elif kind == "line":
            lines.append(d)
        else:
            syms.append(d)
    return files, spans, segs, lines, syms


class Bank:
    """One bank file: its lines and the address of each emitting line."""

    def __init__(self, num, info):
        self.num = num
        self.path = os.path.join(SRC, "bank_%02X.asm" % num)
        self.lines = open(self.path).read().split("\n")
        files, spans, segs, lines, syms = info
        rel = "src/bank_%02X.asm" % num
        fid = [i for i, n in files.items() if n == rel][0]
        self.at = {}            # line index (0-based) -> (address, size)
        for d in lines:
            if d["file"] != fid or "span" not in d:
                continue
            for sid in d["span"].split("+"):
                s = spans[sid]
                seg = segs[s["seg"]]
                if seg["name"].strip('"') != "BANK_%02X" % num:
                    continue
                a = int(seg["start"], 16) + int(s["start"])
                self.at[int(d["line"]) - 1] = (a, int(s["size"]))
        segid = [i for i, s in segs.items() if s["name"].strip('"') == "BANK_%02X" % num][0]
        self.labels = {}        # address -> name (normal labels only)
        for d in syms:
            if d.get("type") == "lab" and d.get("seg") == segid and "parent" not in d:
                self.labels.setdefault(int(d["val"], 16), d["name"].strip('"'))
        self.inserts = {}       # line index -> [new lines replacing it]

    def find(self, addr):
        for i, (a, sz) in self.at.items():
            if a <= addr < a + sz:
                return i, a, sz
        raise SystemExit("bank %02X: $%04X is not in any line" % (self.num, addr))

    def byte_values(self, i):
        m = BYTE_RE.match(self.lines[i])
        if not m:
            return None
        return [v.strip() for v in m.group(2).split(",")]

    def split(self, addr, before):
        """Insert the lines `before` ahead of the byte at addr."""
        i, a, sz = self.find(addr)
        vals = self.byte_values(i)
        if vals is None:
            if a == addr:   # a label in front of an instruction or other directive
                self.inserts.setdefault(i, [self.lines[i]])
                cur = self.inserts[i]
                self.inserts[i] = before + cur
                return
            raise SystemExit("bank %02X: $%04X is inside an instruction: %s"
                             % (self.num, addr, self.lines[i].strip()))
        if len(vals) != sz:
            raise SystemExit("bank %02X line %d: can't split %s" % (self.num, i + 1, self.lines[i]))
        cur = self.inserts.get(i)
        if cur is None:
            cur = [("b", v) for v in vals]
        k = addr - a
        # position of the k-th byte in cur
        n = -1
        for j, item in enumerate(cur):
            if isinstance(item, tuple):
                n += 1
                if n == k:
                    cur[j:j] = before
                    break
        self.inserts[i] = cur

    def replace_words(self, addr, words, per_line=1):
        """Replace the 2*len(words) bytes at addr by `.addr w` lines."""
        for n, w in enumerate(words):
            for b in (0, 1):
                i, a, sz = self.find(addr + 2 * n + b)
                if self.byte_values(i) is None:
                    raise SystemExit("bank %02X: $%04X is not .byte data" % (self.num, addr + 2 * n + b))
                cur = self.inserts.get(i)
                if cur is None:
                    cur = [("b", v) for v in self.byte_values(i)]
                    self.inserts[i] = cur
                k = addr + 2 * n + b - a
                m = -1
                for j, item in enumerate(cur):
                    if isinstance(item, tuple):
                        m += 1
                        if m == k:
                            cur[j] = ("w", w, n % per_line == 0) if b == 0 else ("x", None)
                            break

    def render(self):
        out = []
        for i, line in enumerate(self.lines):
            if i not in self.inserts:
                out.append(line)
                continue
            m = BYTE_RE.match(line)
            indent = m.group(1) if m else "    "
            row = []

            def flush():
                if row:
                    out.append("%s.byte %s" % (indent, ",".join(row)))
                    row.clear()
            for item in self.inserts[i]:
                if isinstance(item, tuple):
                    kind, v = item[0], item[1]
                    if kind == "b":
                        row.append(v)
                    elif kind == "w":
                        flush()
                        if not item[2] and out and out[-1].lstrip().startswith(".addr "):
                            out[-1] += ", " + v
                        else:
                            out.append("%s.addr %s" % (indent, v))
                else:
                    flush()
                    out.append(item)
            flush()
        return "\n".join(out)


def open_refs():
    """{symbol: number of uses outside its definition} over src/."""
    counts = {}
    for f in os.listdir(SRC):
        if not f.endswith((".asm", ".inc")):
            continue
        for line in open(os.path.join(SRC, f)):
            code = line.split(";", 1)[0]
            m = LABEL_RE.match(code)
            body = code[m.end():] if m else code
            for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", body):
                counts[w] = counts.get(w, 0) + 1
    return counts


def main(argv):
    cmds = []
    if argv[:1] == ["--map"]:
        for raw in open(argv[1]):
            raw = raw.strip()
            if not raw or raw.startswith("#"):
                continue
            cmds.append(shlex.split(raw))
    elif argv:
        cmds.append(argv)
    else:
        print(__doc__)
        return 1
    info = parse_dbg(build_dbg())
    banks = {}

    def bank(n):
        if n not in banks:
            banks[n] = Bank(n, info)
        return banks[n]
    rom = open(os.path.join(OUT, "x.nes"), "rb").read()[16:]
    new_labels = {}
    for c in cmds:
        if c[0] == "label":
            b, addr, name = int(c[1], 16), int(c[2], 16), c[3]
            comment = c[4] if len(c) > 4 else None
            bk = bank(b)
            if addr in bk.labels:
                raise SystemExit("bank %02X $%04X already has the label %s" % (b, addr, bk.labels[addr]))
            before = []
            if comment:
                before += ["; " + t for t in comment.split("\n")]
            before.append(name + ":")
            bk.split(addr, before)
            bk.labels[addr] = name
            new_labels[name] = (b, addr)
        elif c[0] == "words":
            b, addr, count = int(c[1], 16), int(c[2], 16), int(c[3])
            opts = dict(zip(c[4::2], c[5::2]))
            tb = int(opts.get("--bank", c[1]), 16)
            prefix = opts.get("--name-missing")
            base = opts.get("--base")
            bk, tbk = bank(b), bank(tb)
            if base:
                base_addr = [a for a, n in tbk.labels.items() if n == base]
                if not base_addr:
                    raise SystemExit("bank %02X: no label %s" % (tb, base))
                base_addr = base_addr[0]
            off = b * 0x2000 + (addr & 0x1FFF)
            words = []
            for n in range(count):
                w = rom[off + 2 * n] | rom[off + 2 * n + 1] << 8
                if w not in tbk.labels and base and w >= base_addr:
                    words.append("%s+$%02X" % (base, w - base_addr))
                    continue
                if w not in tbk.labels:
                    if not prefix:
                        raise SystemExit("bank %02X: no label at $%04X (word %d of $%04X)" % (tb, w, n, addr))
                    name = "%s_%04X" % (prefix, w)
                    tbk.split(w, [name + ":"])
                    tbk.labels[w] = name
                words.append(tbk.labels[w])
            bk.replace_words(addr, words, int(opts.get("--per-line", "1")))
        elif c[0] == "tobytes":
            b, lo, hi = int(c[1], 16), int(c[2], 16), int(c[3], 16)
            bk = bank(b)
            refs = open_refs()
            for i in sorted(bk.at):
                a, sz = bk.at[i]
                if not (lo <= a <= hi) or sz == 0:
                    continue
                if bk.byte_values(i) is not None or bk.lines[i].lstrip().startswith("."):
                    continue
                o = b * 0x2000 + (a & 0x1FFF)
                bk.inserts[i] = [("b", "$%02X" % v) for v in rom[o:o + sz]]
            # drop the CDL "not executed" notes and unreferenced placeholders in the range
            for i, line in enumerate(bk.lines):
                a = next((bk.at[j][0] for j in range(i, min(i + 8, len(bk.lines))) if j in bk.at and bk.at[j][1]), None)
                if a is None or not (lo <= a <= hi):
                    continue
                m = LABEL_RE.match(line)
                if line.strip() == "; (not executed in the CDL traces)":
                    bk.inserts[i] = []
                elif m and re.match(r"^(sub|loc)_[0-9A-F]{6}$", m.group(1)) and refs.get(m.group(1), 0) == 0:
                    bk.inserts[i] = []
        else:
            raise SystemExit("unknown command: %s" % " ".join(c))
    for bk in banks.values():
        if bk.inserts:
            open(bk.path, "w").write(bk.render())
            print("wrote", os.path.relpath(bk.path, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
