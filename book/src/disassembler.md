# The disassembler

`tools/disasm.py` reads the ROM (with or without its iNES header) and writes
(since milestone 2 only into `build/disasm/`, see below) the bank files `src/bank_00.asm` … `src/bank_1F.asm`, `src/ram.inc`, `src/tmnt3.cfg` and `assets/chr/`; the
hand-written files (`src/main.asm`, `src/header.asm`, `src/nes.inc`,
`src/chr.asm`) are not generated. Everything it knows that it doesn't work
out by itself is in `tools/disasm_hints.json`; `tools/opcodes6502.py` is the
instruction set (the 151 documented opcodes: an undocumented opcode or `BRK`
ends a path as "not code").

```sh
python3 tools/disasm.py ROM.nes [--hints tools/disasm_hints.json] \
    [--cdl cdl/tmnt3.cdl] [--out build/disasm] [--report build/disasm/disasm_report.md]
```

## Recursive descent with a bank mapping

The seeds are the RESET and NMI vectors, the hinted tables (the IRQ
handlers, the object handlers) and, with a CDL, every executed instruction.
From each seed the descent follows branches, jumps and calls. Each path
carries an abstract **state**:

- the last value written to `MMC3_BANK_SELECT`, and R6 and R7, the banks at
  `$C000` and `$A000` (or "unknown");
- the game's **bank stack** (see [The cartridge](cartridge.md#the-bank-stack));
- the constants known to be in A, X and Y, the carry, and "the last
  immediate load was zero/non-zero" (so `lda #$20` / `bne` is an
  unconditional branch; a flag computed in a loop never decides a branch);
- where the bytes of a few zero-page pointers were loaded from (for jump
  tables, below).

A code address is analysed once per distinct mapping (R6, R7, stack) it is
reached with — up to 12 per address, past which it is analysed once more with
everything unknown. Code running in a switchable bank fixes its own window to
itself, and for the 16 KB pairs assumes the partner in the other window if
the state doesn't know it. With `strict_pairs` (set in the hints) it assumes
the partner even when the state says otherwise: the game only ever maps the
two banks of a pair together, so a different bank there is a stale state from
the caller. Without it, code in bank 2 called from code that had bank `$0D`
at `$C000` sent its calls into bank `$0D`, and the false entry points it made
there came out as 56 bytes of "overlapping code" in eleven banks.

An absolute operand of `$8000` or more becomes a **label** when every
mapping the instruction was analysed with puts the same bank there;
otherwise it stays a number with a comment (`; bank depends on the caller`
or `; ROM, bank unknown`). Writes there are MMC3 registers (`src/nes.inc`).

### Calls and bank switches

After a `jsr`, the state is, in order of preference:

1. the result of **simulating** the callee, if it is a short straight-line
   bank-switch helper (with the caller's A, X, Y); the push and pop of the
   bank stack are given by the hints (`bank_push`, `bank_pop`: where the
   helper resumes after its bookkeeping);
2. the caller's own mapping, if the callee never writes `MMC3_BANK_DATA`,
   directly or through its callees (computed on the call graph of the
   previous pass);
3. the mapping the callee leaves on every exit, as seen in the previous pass
   for this exact entry mapping (so routines that push, switch and pop keep
   the caller's mapping);
4. otherwise unknown.

The analysis repeats until the set of mapping-changing routines and the
decoded code stop changing (usually 3 passes).

## Jump tables

- **Inline tables** (Konami's `jsr` + `.addr` list): a call to an "engine"
  whose code starts `asl a` / `tay` / `iny` / `pla` / `sta` / `pla` / `sta`
  (`dispatch_jump_table`) — or one listed in the hints' `jump_engines`, such as the
  sound driver's `sound_dispatch_jump_table` — is followed by a table of code pointers, not
  by code.
- **Indexed tables**: `lda tbl,y` / `sta p` / `lda tbl+1,y` / `sta p+1` /
  `jmp (p)`, also with split low/high tables, and the RTS trick
  (`lda hi,x` / `pha` / `lda lo,x` / `pha` / `rts`, entries minus one).
- **Tables of tables**: `lda tbl,y` / `sta p` … / `lda (p),y` / `sta q` /
  `iny` / `lda (p),y` / `sta q+1` / `jmp (q)` — the object handlers, a table
  per object type of handlers per state. The outer table ends where the
  first inner one starts; each inner one ends at the next or at the first
  word that isn't a plausible code pointer into the same bank pair.
- **Hinted tables** (`code_tables`): `words`, `rts` or `ptrs` (a table of
  pointers to tables of code pointers), with the mapping their targets run
  with. A `ptrs` hint's inner tables run up to the next one, unless
  `inner_counts` gives their lengths (`{"BB:AAAA": n}`): the tables of enemy
  types `$70`-`$7E` lie far apart, with their handlers between them.

Lengths of unhinted tables are guesses: they stop at the first entry that
isn't a plausible code pointer, at code or labels already known, and at the
lowest target that falls after the table. The report lists every table and
whether its length is guessed.

## Unreferenced code

After the descent, bytes right after the end of a routine (`rts`, `rti`,
`jmp`) that decode as a plausible routine of their own (at least four
instructions, ending in `rts`/`rti`/`jmp`, branches nearby, no absolute
addressing of the zero page or the unused RAM mirrors) are decoded too,
marked `; (unreferenced: found by the scan after a routine end)`. Many are
far-call veneers whose callers are reached only through data.

## Emission

Every byte not decoded as an instruction is `.byte` data. Labels:

| prefix | for |
|---|---|
| `sub_` | routines (`jsr` targets, table entries, entry points) |
| `loc_` | other jump and branch targets |
| `tbl_` | jump tables |
| `data_` | data an operand points to |
| `dpcm_` | DMC samples |

followed by the bank and the address in hex (`map_bank_pair` = bank `$1E`,
`$8705`). A reference into the middle of an instruction or right after
another data label is written `label+n`. RAM operands are the placeholders
of `src/ram.inc` (`zp_XX`, `ram_XXXX`); an absolute operand below `$100` is
written `a:zp_XX`, to keep the encoding.

## The CDL

`--cdl cdl/tmnt3.cdl` reads the emulator's code/data log (`tools/cdl.py`;
the project's NESCDL v1 format with its JSON sidecar, or a raw FCEUX/Mesen
`.cdl`). With it:

- after the static descent, every executed instruction start it hasn't
  decoded is a seed (with an unknown mapping, so the static mappings come
  first), repeated until nothing new is found;
- bytes the traces read as data and never executed are never decoded as
  code;
- a cross-bank `jsr`/`jmp` whose bank the static state doesn't know takes
  the one bank the traces saw it reach (the sidecar's `jsr`/`jmp` flows), and
  indirect jumps the patterns above don't resolve take the targets of its
  `jmp_ind` / `rts_dispatch` flows;
- the source gets comments: `; (not executed in the CDL traces)` where a
  run of never-executed code starts, and above data blocks `; CDL: read by
  sub_...` (the routine of the first instruction that read it, from the
  readers plane), `; CDL: not read in the traces` or `; CDL: DMC sample
  data`;
- the report gets a comparison per bank: executed bytes and how many are
  decoded as code, decoded code never executed, data read, data read but
  decoded as code (which must be 0), DMC bytes, and the CPU windows each bank
  was seen through (which must be its home).

The committed source was generated with `cdl/tmnt3.cdl` (the emulator
harness's first trace: attract mode, title, every stage start in 1P and 2P,
pause, game over). With it, every executed byte is decoded as code and no
byte decoded as code was only read as data; the static descent alone
already reached all the executed code (the CDL seeds nothing new in the
last pass). About 58,000 bytes of the decoded code were never executed by
these short traces, so the comments `; (not executed in the CDL traces)`
will thin out as the traces get longer.

## After milestone 1: `src/` is source

The generator wrote `src/` up to milestone 1. Since then `src/` is
maintained by hand: names, comments and later the data formats live only
there, so the generator is never run in place again (`make disasm` writes
`build/disasm/`). The alternative, a names file the generator would apply
on every run, was rejected: it would have to carry comments, cheap locals,
data reformatted into tables and split files too, which is a second source
format to keep in step. The Contra III disassembly made the same choice.

What the generator is still for: rerun on a longer CDL trace or with a new
hint, it shows what would change (`diff -r src build/disasm/src`, with the
milestone-1 names); carry the change over by hand. Renames go through
`tools/rename.py` (see [Contributing](contributing.md)).
