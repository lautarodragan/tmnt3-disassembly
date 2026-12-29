# CDL format (NESCDL v1)

The tracer (`make trace`, `tools/trace.py`) plays the game in the patched
Mesen core (`cores/build.sh`, `cores/patches/mesen-cdl.patch`) and writes two
files:

* `cdl/tmnt3.cdl` — binary planes, one entry per PRG/CHR byte.
* `cdl/tmnt3.cdl.json` — sidecar: dynamic control flow (indirect jumps,
  RTS dispatch, interrupts, cross-bank calls), cross-bank data reads, MMC3
  mapping contexts, statistics, the scenarios that were merged.

Both are produced by `tools/emu/cdl.py` (`Cdl.save` / `Cdl.load`), which is
the reference reader (`python3 -m tools.emu.cdl` prints a coverage report).
Everything is little-endian. The CDL only ever grows: each trace is OR-merged
into the committed one.

## Addressing

Per-byte data is indexed by **PRG ROM offset** (0 to `0x3FFFF`, the `.nes`
file offset minus the 16-byte iNES header) and by **CHR ROM offset**
(0 to `0x3FFFF`, file offset minus `0x10 + 0x40000`).

TMNT III is MMC3 (mapper 4) with 32 PRG banks of 8 KB. The game runs MMC3
in PRG mode 1: `$8000-$9FFF` is fixed to bank 30 (offset `0x3C000`),
`$E000-$FFFF` to bank 31 (`0x3E000`), and `$A000-$BFFF` / `$C000-$DFFF` are
switched (R7 / R6: in PRG mode 1, MMC3's R6 selects `$C000` and R7 `$A000`;
every `$8000` write of the game is `$40-$47`). The tracer does not decode
the MMC3 registers: plane B, the locs and the mapping contexts are computed
from where each CPU address actually resolved in PRG ROM at that moment. Plane B records which CPU window every byte was seen
through, so a disassembler can give each bank its origin:

```
bank       = offset >> 13
cpu_addr   = window_base + (offset & 0x1FFF)   # window_base from plane B bits 0-3
```

### Locations

The sidecar and the readers plane name code locations with a 32-bit **loc**:

| Bits  | Meaning |
|-------|---------|
| 24    | 0: PRG ROM; 1: outside PRG ROM (internal RAM, PRG RAM, ...) |
| 0-23  | PRG ROM offset (bit 24 = 0) or CPU address (bit 24 = 1, bits 0-15) |
| 25-26 | PRG ROM only: CPU window it ran/was read in: 0 `$8000`, 1 `$A000`, 2 `$C000`, 3 `$E000` |

`0xFFFFFFFF` is "none". In JSON a loc is a string: `"prg:03C283@8283"`
(PRG offset `@` CPU address) or `"cpu:00E3"` (code in RAM: the IRQ vector
points to a `JMP` at `$00E3`).

## Binary file

| Offset          | Size   | Content                                         |
|-----------------|--------|-------------------------------------------------|
| `0x00`          | 8      | magic `"NESCDL\0\0"`                            |
| `0x08`          | u16    | version = 1                                     |
| `0x0A`          | u16    | header size H = 64                              |
| `0x0C`          | u32    | PRG size P (`0x40000`)                          |
| `0x10`          | u32    | CHR size C (`0x40000`)                          |
| `0x14`          | 20     | SHA-1 of the `.nes` file, header included (raw bytes) |
| `0x28`          | 20     | SHA-1 of PRG+CHR (the file without its 16-byte header) |
| `0x3C`          | 4      | reserved, zero                                  |
| `H`             | P      | **PRG plane A**, one flag byte per PRG byte     |
| `H+P`           | P      | **PRG plane B**, one flag byte per PRG byte     |
| `H+2P`          | C      | **CHR plane**, one flag byte per CHR byte       |
| `H+2P+C`        | 0x800  | **RAM plane**: plane-A flags for code run from internal RAM (`$0000-$07FF`, mirrors folded) |
| `H+2P+C+0x800`  | 0x2000 | **PRG RAM plane**: same for `$6000-$7FFF`       |
| `H+2P+C+0x2800` | 4·P    | **readers**: u32 per PRG byte                   |

For TMNT III: H = 64, P = C = `0x40000`, total `0xC2840 + 4·0x40000` bytes.

### PRG plane A

| Bit | Mask | Name       | Meaning |
|-----|------|------------|---------|
| 0   | 0x01 | `OPCODE`   | first byte of an executed instruction |
| 1   | 0x02 | `OPERAND`  | operand byte of an executed instruction |
| 2   | 0x04 | `DATA`     | read by the CPU as data (any addressing mode, incl. the pointer of `JMP (abs)` and the interrupt vectors). Dummy reads (page-crossing, RMW) are not counted. |
| 3   | 0x08 | `DMC`      | fetched by the APU's DMC (DPCM sample data) |
| 4   | 0x10 | `SUB`      | target of a `JSR` |
| 5   | 0x20 | `JUMP`     | target of `JMP abs` or of a *taken* conditional branch |
| 6   | 0x40 | `INDIRECT` | target of `JMP (abs)`, or of an RTS that did not return to its JSR (see `RTSDISP`) |
| 7   | 0x80 | `ENTRY`    | an interrupt handler's first instruction (reset, NMI, IRQ, BRK) |

The RAM and PRG RAM planes use the same bits (only `OPCODE`, `OPERAND`,
`SUB`, `JUMP`, `INDIRECT`, `ENTRY` occur there).

### PRG plane B

| Bit | Mask | Name       | Meaning |
|-----|------|------------|---------|
| 0   | 0x01 | `W8000`    | seen (executed or read) through `$8000-$9FFF` |
| 1   | 0x02 | `WA000`    | seen through `$A000-$BFFF` |
| 2   | 0x04 | `WC000`    | seen through `$C000-$DFFF` |
| 3   | 0x08 | `WE000`    | seen through `$E000-$FFFF` |
| 4   | 0x10 | `PTRTAB`   | read as the pointer of `JMP (abs)` or as an interrupt vector |
| 5   | 0x20 | `RTSDISP`  | an RTS landed here although the return address it pulled was not the one pushed by the matching JSR ("push address, RTS" dispatch, or a routine that skips inline data after its JSR: the target tells the inline data's length) |
| 6   | 0x40 | `INDDATA`  | read as data through `(zp),Y` or `(zp,X)` (tables reached by pointers, e.g. the inline jump tables after `JSR $8283`) |
| 7   | 0x80 | `OAMDMA`   | read by OAM DMA (`$4014`) |

The RTS check keeps a shadow of the stack: every JSR records the return
address it pushed at its stack slot; an RTS whose pulled address differs is
a dispatch.

### CHR plane

| Bit | Mask | Name     | Meaning |
|-----|------|----------|---------|
| 0   | 0x01 | `BG`     | fetched by the PPU as background pattern data |
| 1   | 0x02 | `SPRITE` | fetched by the PPU as sprite pattern data (only for sprites in range on the line; the dummy fetches of tile `$FF` for empty sprite slots are not counted) |
| 2   | 0x04 | `CPU`    | read by the CPU through `$2007` |

### Readers

`readers[i]` is `loc + 1` of the first instruction that read PRG byte `i` as
data, or 0 when never read (or read only by DMA / as a vector). Use it to
find the code that owns a table, and with the loc's window, the CPU address
the code used.

## JSON sidecar

```json
{
  "format": "NESCDL", "version": 1,
  "rom_sha1": "30b6afb6...", "rom_sha1_noheader": "b3228341...",
  "prg_size": 262144, "chr_size": 262144,
  "flows": [{"kind": "jmp_ind", "src": "prg:03C295@8295",
             "dst": "prg:03C026@8026", "ptr": "000A", "count": 258}, ...],
  "xdata": [{"reader": "prg:03E1C4@E1C4", "bank": 12, "count": 5120}, ...],
  "contexts": [{"banks": [30, 12, 13, 31], "count": 10587391,
                "code": ["8000", "A000", "E000"], "data": ["8000", "A000", "C000", "E000"],
                "dmc": ["E000"], "oamdma": []}, ...],
  "stats": {"rom_instructions": ..., "ram_instructions": ..., ...},
  "scenarios": {"attract": 3000, "play_stage2_2p": 30000, ...}
}
```

* **flows**: dynamic control-flow edges with how often they were taken.
  `kind`:
  * `jmp_ind` — `JMP (abs)`; `ptr` is the pointer address (hex). TMNT III's
    jump-table dispatcher at `$8283` pulls its return address and jumps
    through `($000A)`: every `dst` with `src` `$8295` is a jump-table
    target, and the table bytes are flagged `DATA|INDDATA` with reader
    `$828C`.
  * `rts_dispatch` — an RTS that did not return to its JSR (`dst` gets
    `RTSDISP`).
  * `nmi`, `irq`, `brk` — interrupts: `src` is where the interrupted code
    was (the next instruction), `dst` the handler.
  * `jsr`, `jmp` — `JSR`/`JMP abs` whose target is in another 8 KB bank (or
    outside PRG ROM) than the instruction: these resolve which switchable
    bank a call from the fixed banks reached.
* **xdata**: data reads by an instruction from a PRG bank other than its
  own: `reader` loc, `bank` (8 KB bank number) and the number of bytes
  read. A table read by fixed-bank code from `$A000` shows which banks it
  was mapped from.
* **contexts**: the MMC3 PRG mapping (bank number in the `$8000`, `$A000`,
  `$C000`, `$E000` windows; 255 = not ROM) and the number of instructions
  executed under it. `code`, `data`, `dmc`, `oamdma`: the CPU windows that
  context used, by kind: executed (opcode or operand fetch), read by the
  CPU as data (vector fetches included), fetched by the DMC, read by OAM
  DMA (`cores/patches/mesen-windows.patch`, core API
  `retro_cdl_context_use`; `Cdl.context_use`, a mask with one nibble per
  kind). Contexts traced before that patch have no such fields. This is
  what the SNES port's view set is computed from (`tools/snes/views.py`,
  `snes/views.txt`).
* **stats**: instructions executed from PRG ROM, internal RAM, PRG RAM,
  elsewhere.
* **scenarios**: name → emulated frames of every tracer scenario merged in.
