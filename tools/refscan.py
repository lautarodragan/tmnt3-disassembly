"""Hardcoded ROM references in the source (tools/shift.py scan).

Works on a debug build of src/ (srcmap): every line knows its address and
bytes, so the instructions are decoded from the ROM itself while the source
text says whether an operand is a number or an expression.

Findings, each (kind, path, line, text):

  ERROR kinds (must not exist; scan fails):
    imm-pointer   an immediate pair (lo, hi) stored to P and P+1, or pushed
                  as a return address, that makes a ROM address, written
                  with a number (#$xx) instead of #<label / #>label
    abs-number    an operand written as a number that is a ROM address
                  ($8000-$FFFF), but the mapper registers
    data-number   .addr / .word with a number >= $8000
    bank-literal  a bank number written as a number before map_bank_pair,
                  push_bank_pair, map_bank_a000 ... (BANK_NUMBER / PAIR_NUMBER)
    table-number  a table read as pointers (lda T,r / sta P, lda U,r /
                  sta P+1 ... then (P),y or jmp (P); or pushed for an rts)
                  that holds bytes written as numbers

  CHECK kinds (reported with --list; checked lines are marked "[num]",
  code left as bytes "[unreached]", blocks read on into "LAYOUT:"):
    imm-pair      two immediates loaded within a few instructions (into a
                  register pair before a jsr, or stored near each other)
                  that make the address of a label: possibly a pointer
    word-run      a data label whose first words, written as numbers, point
                  just after it (a list of pointers into itself)
    code-bytes    a $20/$4C and the address of a reachable code label inside
                  .byte rows: code the generator left as data?
    read-past     (from the CDL readers, cdl/tmnt3.cdl) an instruction reads
                  two blocks: the later one needs a LAYOUT: comment
    rebase        an instruction names one label and only ever reads the
                  block after it (its operand should name that block)
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import opcodes6502  # noqa: E402
import srcmap  # noqa: E402

NUM_MARK = "[num]"
UNREACHED = "[unreached]"     # code no label or pointer reaches, left as bytes (checked)
ERRORS = {"imm-pointer", "abs-number", "data-number", "table-number", "bank-literal"}
BANK_CALLS = re.compile(r"^(jsr|jmp|bne|beq)\s+(map_bank_pair|push_bank_pair|map_bank_a000|push_bank_a000"
                        r"|map_bank_a000_and_0f)\b")
LABEL_RE = re.compile(r"^(@?[A-Za-z_][A-Za-z0-9_]*):")
MMC3_REGS = {0x8000, 0x8001, 0xA000, 0xA001, 0xC000, 0xC001, 0xE000, 0xE001}
WINDOW = 8


def home_banks(v):
    """Banks whose home window holds CPU address v."""
    if v < 0x8000:
        return []
    return [b for b, h in srcmap.HOME.items() if h <= v < h + 0x2000]


class Line:
    __slots__ = ("path", "no", "text", "code", "comment", "label", "addr", "size", "op", "mnem",
                 "mode", "operand", "bytes")

    def __init__(self, path, no, text):
        self.path, self.no, self.text = path, no, text
        code, _s, comment = text.partition(";")
        self.comment = comment
        m = LABEL_RE.match(code.strip())
        self.label = m.group(1) if m else None
        if m:
            code = code.strip()[len(m.group(0)):]
        self.code = code.strip()
        self.addr = self.size = None
        self.op = self.mnem = self.mode = self.operand = None
        self.bytes = b""

    @property
    def numeric_imm(self):
        return bool(re.search(r"#\$[0-9A-Fa-f]{1,2}\b", self.code)) and "<" not in self.code \
            and ">" not in self.code

    @property
    def marked(self):
        return NUM_MARK in self.comment


class Source:
    def __init__(self, m, rom, srcdir="src"):
        self.m = m
        self.rom = rom
        self.files = {}
        self.by_label_addr = {}
        for name, a in m.labels.items():
            self.by_label_addr.setdefault(a, []).append(name)
        for f in sorted(os.listdir(srcdir)):
            if not re.match(r"bank_[0-9A-F]{2}\.asm$", f):
                continue
            path = os.path.join(srcdir, f)
            lines = [Line(path, i + 1, t) for i, t in enumerate(open(path).read().split("\n"))]
            spans = None
            for p, d in m.lines.items():
                if os.path.basename(p) == f:
                    spans = d
            for ln in lines:
                sp = spans.get(ln.no) if spans else None
                if sp and len(sp) == 1:
                    ln.addr, ln.size = sp[0]
                    off = srcmap.rom_offset(ln.addr)
                    ln.bytes = rom[off:off + ln.size]
                    if ln.code and not ln.code.startswith(".") and ln.bytes:
                        op = ln.bytes[0]
                        if op in opcodes6502.OPCODES:
                            mn, mode = opcodes6502.OPCODES[op]
                            if 1 + opcodes6502.MODE_LEN[mode] == ln.size:
                                ln.op, ln.mnem, ln.mode = op, mn, mode
                                if ln.size == 2:
                                    ln.operand = ln.bytes[1]
                                elif ln.size == 3:
                                    ln.operand = ln.bytes[1] | ln.bytes[2] << 8
            self.files[path] = lines
        # zero-page (and absolute) addresses used as pointers: (P),y (P,x) jmp (P)
        self.pointers = set()
        for lines in self.files.values():
            for ln in lines:
                if ln.mode in ("izy", "izx", "ind"):
                    self.pointers.add(ln.operand)

    def label_at(self, v):
        """Names of labels at CPU address v in any bank that can be there."""
        out = []
        for b in home_banks(v):
            out += self.by_label_addr.get(b << 16 | v, [])
        return [n for n in out if not n.startswith("@")]


WRITES = {
    "a": {"lda", "pla", "txa", "tya", "adc", "sbc", "and", "ora", "eor", "asl", "lsr", "rol", "ror"},
    "x": {"ldx", "tax", "tsx", "inx", "dex"},
    "y": {"ldy", "tay", "iny", "dey"},
}


def scan(src):
    findings = []
    for path, lines in src.files.items():
        findings += scan_code(src, path, lines)
        findings += scan_data(src, path, lines)
    findings += scan_tables(src)
    findings += scan_word_runs(src)
    findings += scan_read_past(src)
    findings += scan_code_bytes(src)
    findings += scan_bank_literals(src)
    return findings


def scan_bank_literals(src):
    """A bank number ($20 + bank) written as a number right before a call
    that maps it: BANK_NUMBER(label) / PAIR_NUMBER(label) instead."""
    out = []
    for path, lines in src.files.items():
        stmts = [ln for ln in lines if ln.code and not ln.code.startswith(".") or ln.label]
        for k, ln in enumerate(stmts):
            if ln.label or not re.match(r"^lda\s+#\$(2[0-9A-F]|3[0-9A-D])$", ln.code) or ln.marked:
                continue
            for nxt in stmts[k + 1:k + 3]:
                if nxt.label:
                    break
                if BANK_CALLS.match(nxt.code):
                    out.append(("bank-literal", path, ln.no, "%s / %s" % (ln.code, nxt.code)))
                    break
    return out


def scan_code_bytes(src):
    """Code left as .byte: a $20 (jsr) or $4C (jmp) followed by the address
    of a code label that this bank can reach (its own pair, the fixed
    banks). The generator writes bytes the traces never ran and no path
    reached as data; if they are code, their operands are hardcoded."""
    code_labels = {}
    for p, lines in src.files.items():
        for k, ln in enumerate(lines):
            if ln.label and not ln.label.startswith("@"):
                nxt = next((x for x in lines[k:k + 8] if x.addr is not None), None)
                a = src.m.labels.get(ln.label)
                if nxt is not None and nxt.mnem and a is not None:
                    code_labels[a] = ln.label
    out = []
    for p, lines in src.files.items():
        run = []
        for ln in lines + [None]:
            if ln is not None and ln.addr is not None and ln.code.startswith(".byte") and not ln.label:
                run += [(ln.addr + i, v, ln) for i, v in enumerate(ln.bytes)]
                continue
            if ln is not None and ln.addr is None and not ln.label:
                continue
            for i in range(len(run) - 2):
                a, v, l = run[i]
                if v not in (0x20, 0x4C) or l.marked or UNREACHED in l.comment:
                    continue
                w = run[i + 1][1] | run[i + 2][1] << 8
                b = a >> 16
                reach = {0x1E, 0x1F, b, b ^ 1}
                hits = [code_labels[bb << 16 | w] for bb in reach if (bb << 16 | w) in code_labels
                        and srcmap.HOME[bb] <= w < srcmap.HOME[bb] + 0x2000]
                if hits:
                    out.append(("code-bytes", p, l.no, "%s %s at $%04X?" % (
                        "jsr" if v == 0x20 else "jmp", hits[0], a & 0xFFFF)))
            run = []
    return out


def has_layout(src, path, label):
    """Whether the label carries a LAYOUT: comment (on the comment lines just
    before or after it)."""
    lines = src.files[path]
    k = next((i for i, ln in enumerate(lines) if ln.label == label), None)
    if k is None:
        return False
    if "LAYOUT:" in lines[k].text:
        return True
    for j in list(range(k - 1, max(-1, k - 6), -1)) + list(range(k + 1, min(len(lines), k + 4))):
        t = lines[j].text.strip()
        if t.startswith(";"):
            if "LAYOUT:" in t:
                return True
        elif t:
            if j < k:
                continue
            break
    return False


def read_past(src, cdl_path=None):
    """From the CDL traces: for every instruction that reads ROM data with an
    absolute (indexed) operand, the data labels whose blocks it read.
    Returns {(reader path, line, bank read): [base address, bank, {labels read}, label at base]}."""
    import bisect
    import cdl as cdlmod
    path = cdl_path or os.path.join(srcmap.ROOT, "cdl", "tmnt3.cdl")
    if not os.path.exists(path):
        return {}
    c = cdlmod.load(path, 0x40000, 0x40000)
    if not c.readers:
        return {}
    by_bank = {}
    for name, a in src.m.labels.items():
        if not name.startswith("@"):
            by_bank.setdefault(a >> 16, []).append((a & 0xFFFF, name))
    for b in by_bank:
        by_bank[b].sort()

    def label_before(b, addr):
        lst = by_bank.get(b, [])
        i = bisect.bisect_right(lst, (addr, "\xff")) - 1
        return lst[i] if i >= 0 else None

    out = {}
    for off in range(0x40000):
        if not c.flags[off] & 0x04:
            continue
        r = c.readers[off]
        if not r or r == 0xFFFFFFFF or (r - 1) & 0x01000000:
            continue
        ro = (r - 1) & 0xFFFFFF
        op = src.rom[ro]
        if op not in opcodes6502.OPCODES or opcodes6502.OPCODES[op][1] not in ("abs", "absx", "absy"):
            continue
        base = src.rom[ro + 1] | src.rom[ro + 2] << 8
        b = off >> 13
        addr = srcmap.HOME[b] + (off & 0x1FFF)
        if not (srcmap.HOME[b] <= base < srcmap.HOME[b] + 0x2000) or base > addr:
            continue
        rb = ro >> 13
        rl = src.m.line_at(rb << 16 | (srcmap.HOME[rb] + (ro & 0x1FFF)))
        if not rl:
            continue
        key = (rl[0], rl[1], b)
        lb = label_before(b, addr)
        ent = out.setdefault(key, [base, b, set(), label_before(b, base)])
        if lb:
            ent[2].add(lb)
    return out


def scan_read_past(src, cdl_path=None):
    """Instructions whose operand names one label and which read another
    block: rebase (one block read: the operand should name it, as
    block-K,x) or layout (several blocks: the later ones need a LAYOUT:
    comment, which tools/shift.py --labels respects)."""
    out = []
    label_path = {}
    for p, lines in src.files.items():
        for ln in lines:
            if ln.label and not ln.label.startswith("@"):
                label_path[ln.label] = (p, ln.no)
    for (rp, rno, _b), (base, b, blocks, lbase) in sorted(read_past(src, cdl_path).items()):
        blocks = sorted(blocks)
        others = [x for x in blocks if x != lbase]
        if not others:
            continue
        reader = src.files[rp][rno - 1]
        named = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", reader.code.split(None, 1)[-1])
        if len(blocks) == 1 and blocks[0][1] in named:
            continue            # block-K,y: indexed from K, named after the block it reads
        if len(blocks) > 1 and blocks[0][1] in named:
            pass
        elif len(blocks) == 1:
            lp = label_path.get(blocks[0][1])
            if reader.marked or (lp and has_layout(src, lp[0], blocks[0][1])):
                continue
            out.append(("rebase", rp, rno, "%s  (reads only %s, at %s%+d)" % (
                reader.text.strip(), blocks[0][1], blocks[0][1], base - blocks[0][0])))
        else:
            for a, name in blocks[1:]:
                lp = label_path.get(name)
                if lp and not has_layout(src, lp[0], name):
                    out.append(("read-past", lp[0], lp[1], "%s is read through %s by %s:%d" % (
                        name, blocks[0][1], os.path.basename(rp), rno)))
    return out


def scan_word_runs(src):
    """Data labels whose first bytes, written as numbers, read as 3 words
    that are addresses just after the label: a list of pointers into
    itself (as the map_screens_ lists are)?"""
    out = []
    for path, lines in src.files.items():
        for k, ln in enumerate(lines):
            if not ln.label or ln.label.startswith("@") or ln.addr is None and not ln.label:
                continue
            a = src.m.labels.get(ln.label)
            if a is None:
                continue
            first = next((x for x in lines[k:k + 6] if x.addr is not None), None)
            if first is None or not first.code.startswith(".byte") or first.marked \
                    or not re.search(r"\$[0-9A-Fa-f]{2}", first.code):
                continue
            b = a >> 16
            lo, hi = srcmap.HOME[b], srcmap.HOME[b] + 0x2000
            if b < 0x1A:
                lo, hi = 0xA000, 0xE000
            off = srcmap.rom_offset(a)
            ws = [src.rom[off + 2 * i] | src.rom[off + 2 * i + 1] << 8 for i in range(3)]
            here = a & 0xFFFF
            if all(lo <= w < hi and here <= w < here + 0x800 for w in ws) and len(set(ws)) > 1:
                out.append(("word-run", path, first.no, "%s: %s" % (
                    ln.label, " ".join("$%04X" % w for w in ws))))
    return out


def scan_code(src, path, lines):
    out = []
    reg = {}            # 'a'/'x'/'y' -> (value, Line)
    stores = []         # (addr, value, Line(imm), Line(store), index)
    pushes = []         # (value, Line)
    seen = set()
    idx = 0
    for ln in lines:
        if ln.label:
            reg, stores, pushes = {}, [], []
        if ln.mnem is None:
            # numbers as operands of data-looking code (hw macros) are checked below
            if ln.code and not ln.code.startswith(".") and ln.addr is not None:
                pass
            continue
        idx += 1
        mn, mode = ln.mnem, ln.mode
        # abs-number: an operand written as a number into ROM
        mm = re.search(r"(?<![#<>\w])\$([0-9A-Fa-f]{4})\b", ln.code)
        if mm and mode in ("abs", "absx", "absy", "ind"):
            v = int(mm.group(1), 16)
            if v >= 0x8000 and not (mn in ("sta", "stx", "sty") and v in MMC3_REGS) and not ln.marked:
                out.append(("abs-number", path, ln.no, ln.text.strip()))
        if mode == "imm" and mn in ("lda", "ldx", "ldy"):
            reg[mn[2]] = (ln.operand, ln)
        else:
            for r, ops in WRITES.items():
                if mn in ops:
                    reg.pop(r, None)
        if mn in ("sta", "stx", "sty") and mode in ("zp", "abs", "zpx", "absx", "absy", "zpy"):
            r = mn[2]
            if r in reg:
                stores.append((ln.operand, reg[r][0], reg[r][1], ln, idx, mode))
                stores = [s for s in stores if idx - s[4] <= WINDOW]
                # a pair at P, P+1 (same indexing)
                v_hi, l_hi = reg[r]
                for (pa, pv, pl, _sl, _i, pmode) in stores[:-1]:
                    if pmode == mode and pa + 1 == ln.operand and pa in src.pointers:
                        val = pv | v_hi << 8
                        out += pair_finding(src, path, pl, l_hi, val, seen, strict=True)
                    elif pmode == mode and pa == ln.operand + 1 and ln.operand in src.pointers:
                        val = v_hi | pv << 8
                        out += pair_finding(src, path, l_hi, pl, val, seen, strict=True)
                    elif pl is not l_hi:
                        for lo, hi in ((pl, l_hi), (l_hi, pl)):
                            val = lo.operand | hi.operand << 8
                            if src.label_at(val):
                                out += pair_finding(src, path, lo, hi, val, seen, strict=False)
        if mn == "pha" and "a" in reg:
            pushes.append((reg["a"][0], reg["a"][1], idx))
            pushes = [p for p in pushes if idx - p[2] <= WINDOW]
            if len(pushes) >= 2:
                hi, lo = pushes[-2], pushes[-1]
                val = (lo[0] | hi[0] << 8) + 1
                if val >= 0x8000:
                    out += pair_finding(src, path, lo[1], hi[1], val - 1, seen, strict=True)
        if mn == "jsr":
            regs = [(r, reg[r]) for r in "axy" if r in reg]
            for i in range(len(regs)):
                for j in range(len(regs)):
                    if i == j:
                        continue
                    lo, hi = regs[i][1][1], regs[j][1][1]
                    val = lo.operand | hi.operand << 8
                    if val >= 0x8000 and src.label_at(val):
                        out += pair_finding(src, path, lo, hi, val, seen, strict=False)
        if mn in ("jsr", "jmp", "rts", "rti"):
            reg = {} if mn != "jsr" else {}
    return out


def pair_finding(src, path, lo, hi, val, seen, strict):
    if (lo.no, hi.no) in seen:
        return []
    if val < 0x8000:
        return []
    if not (lo.numeric_imm or hi.numeric_imm):
        return []
    if lo.marked and hi.marked:
        return []
    if not strict and (val & 0xFF == 0 or val >> 8 == 0xFF or lo is hi):
        return []           # page starts, the vectors' page, one value twice: numbers, mostly
    seen.add((lo.no, hi.no))
    names = src.label_at(val)
    what = "-> %s" % ",".join(names[:3]) if names else "-> $%04X" % val
    kind = "imm-pointer" if strict else "imm-pair"
    return [(kind, path, lo.no, "%s / %d: %s  %s" % (lo.text.strip(), hi.no, hi.text.strip(), what))]


def scan_data(src, path, lines):
    out = []
    for ln in lines:
        mm = re.match(r"^\.(addr|word)\s+(.*)$", ln.code)
        if not mm or ln.marked:
            continue
        for item in mm.group(2).split(","):
            item = item.strip()
            mv = re.fullmatch(r"\$([0-9A-Fa-f]{1,4})", item)
            if mv and int(mv.group(1), 16) >= 0x8000:
                out.append(("data-number", path, ln.no, ln.text.strip()))
                break
    return out


def scan_tables(src):
    """Tables read as pointers: lda T,r ... sta P and lda U,r ... sta P+1."""
    out = []
    tables = {}    # (path of the table's lines) -> set of (addr lo-table, addr hi-table)
    for path, lines in src.files.items():
        loads = []
        for k, ln in enumerate(lines):
            if ln.label:
                loads = []
            if ln.mnem is None:
                continue
            if ln.mnem == "lda" and ln.mode in ("absx", "absy", "abs") and ln.operand >= 0x8000:
                loads.append((ln.operand, ln, ln.mode))
                continue
            if ln.mnem in ("sta",) and ln.mode in ("zp", "abs") and loads:
                last = loads[-1]
                loads[-1] = (last[0], last[1], last[2], ln.operand)
                done = [x for x in loads if len(x) == 4]
                for x in done:
                    for y in done:
                        if x is not y and y[3] == x[3] + 1 and x[2] == y[2] and x[3] in src.pointers:
                            tables.setdefault((x[0], y[0]), (x[1], y[1]))
                continue
            if ln.mnem in ("jsr", "jmp", "rts", "rti"):
                loads = []
    # map table addresses to their lines (the bank of the reading code)
    for (lo_t, hi_t), (l_lo, _l_hi) in tables.items():
        bank_of_code = l_lo.addr >> 16
        if home_banks(lo_t) != home_banks(lo_t + 2):
            lo_t, hi_t = lo_t + 2, hi_t + 2     # indexed from 1, its base in the window below
        cands = [b for b in home_banks(lo_t) if b == bank_of_code or b in (0x1E, 0x1F)
                 or (b ^ 1) == bank_of_code]
        for b in cands[:1]:
            if not looks_like_pointers(src, b, lo_t, hi_t):
                continue
            for t in sorted({lo_t, hi_t}):
                out += check_table(src, b << 16 | t, l_lo, interleaved=(hi_t == lo_t + 1))
    return out


SEEN_TABLE_LINES = set()


def table_extent(src, addr):
    """Bytes from addr to the next label of its bank (at most 128)."""
    b = addr >> 16
    nxt = min([a for a in src.by_label_addr if a >> 16 == b and a > addr] + [addr + 128])
    return min(nxt - addr, 128)


def data_start(src, addr):
    r = src.m.line_at(addr)
    if r is None:
        return None
    for ln in src.files.get(r[0], [])[r[1] - 1:]:
        if ln.addr is None:
            continue
        if ln.addr > addr + 8:
            return None
        if ln.code.startswith((".byte", ".addr", ".word")):
            return max(ln.addr, addr)
    return None


def looks_like_pointers(src, b, lo_t, hi_t):
    """Most entries of the table(s) are ROM addresses ($8000-$FFFF)."""
    lo_a, hi_a = b << 16 | lo_t, b << 16 | hi_t
    if hi_t == lo_t + 1:
        # a table indexed from 1 has its base on the code before it
        ds = data_start(src, lo_a)
        if ds is not None and ds > lo_a:
            lo_a += (ds - lo_a + 1) & ~1
    off_lo, off_hi = srcmap.rom_offset(lo_a), srcmap.rom_offset(hi_a)
    if hi_t == lo_t + 1:
        n = max(1, table_extent(src, lo_a) // 2)
        hs = [src.rom[off_lo + 2 * i + 1] for i in range(n)]
    else:
        n = max(1, min(table_extent(src, lo_a), table_extent(src, hi_a)))
        hs = [src.rom[off_hi + i] for i in range(n)]
    lead = 0
    while lead < len(hs) and hs[lead] >= 0x80:
        lead += 1
    return lead >= min(2, len(hs)) or sum(1 for h in hs if h >= 0x80) * 2 > len(hs)


def check_table(src, start, reader, interleaved):
    """The first data line at or just after start (a table may be indexed
    from 1, its base a label of the code before it): written as numbers?"""
    r = src.m.line_at(start)
    if r is None:
        return []
    path, no = r[0], r[1]
    lines = src.files.get(path)
    if lines is None:
        return []
    for ln in lines[no - 1:]:
        if ln.addr is None:
            continue
        if ln.addr > start + 8:
            break
        if not ln.code.startswith((".byte", ".addr", ".word")):
            continue
        if ln.code.startswith(".byte") and re.search(r"\$[0-9A-Fa-f]{2}", ln.code) and not ln.marked:
            if (path, ln.no) in SEEN_TABLE_LINES:
                break
            SEEN_TABLE_LINES.add((path, ln.no))
            return [("table-number", path, ln.no, "%s  (read by %s:%d)" % (
                ln.text.strip()[:60], os.path.basename(reader.path), reader.no))]
        break
    return []
