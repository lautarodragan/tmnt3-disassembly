# The cartridge

| | |
|---|---|
| Board | Konami's MMC3 board (iNES mapper 4) |
| PRG ROM | 256 KB = 32 banks of 8 KB (`src/bank_00.asm` … `src/bank_1F.asm`) |
| CHR ROM | 256 KB = 32 banks of 8 KB (`assets/chr/`), switched in 1 KB / 2 KB pieces |
| PRG RAM | none used: no operand in the code is in `$6000-$7FFF` |
| Battery | no |

## The iNES header

`src/header.asm` writes it: `NES` `$1A`, 16 × 16 KB of PRG, 32 × 8 KB of
CHR, flags 6 = `$40` (mapper 4, no battery, no trainer, the mirroring bit
clear — the game sets the mirroring itself through `MMC3_MIRRORING`), and
eight zero bytes.

## PRG banking

Every write to `MMC3_BANK_SELECT` (`$8000`) in the code has bit 6 set (the
values are `$40`-`$47`), so the MMC3 is always in **PRG mode 1**:

| CPU | bank |
|---|---|
| `$8000-$9FFF` | bank 30 (`$1E`), fixed (the second-last bank) |
| `$A000-$BFFF` | R7, switched |
| `$C000-$DFFF` | R6, switched |
| `$E000-$FFFF` | bank 31 (`$1F`), fixed; the CPU vectors |

Bit 7 (CHR A12 inversion) is always clear.

Each switchable bank has one **home window**, the one its code and data are
assembled for (`src/tmnt3.cfg`):

- banks 0-24 are 16 KB pairs: the even bank at `$A000` and the odd bank
  after it at `$C000`. Code flows across the pair's `$BFFF`/`$C000`
  boundary (branches from one bank into the other, which the source writes
  as `.byte` opcode + `<(label - * - 1)` since ca65 can't range-check a
  branch across segments);
- bank 26 (`$1A`) at `$A000` is the sound driver; banks 27-29 (`$1B`-`$1D`)
  at `$C000` are its data: the driver maps, for each channel, the channel's
  data bank at `$C000` before reading it;
- every bank meant for `$A000` (and 27-29) starts with a byte `$20` + its
  number (`$20` for bank 0, `$3A` for bank 26 …). MMC3 ignores the upper bits
  of R6/R7 on a 256 KB board, so this byte is also the value to write back to
  select the bank: the game reads `$A000` to learn which bank is mapped.

### The bank stack

The game keeps a stack of mapped banks in zero page (`zp_F2` is its depth,
`zp_F3` up its entries). In the fixed bank 30:

| routine | does |
|---|---|
| `sub_1E86F9` | push the bank number read at `$A000`, then map the pair A (R7 = A, R6 = A + 1) |
| `sub_1E8705` | map the pair A without pushing |
| `sub_1E871C` | pop and map that pair |
| `sub_1E873A` / `loc_1E8751` | the same as `sub_1E86F9` / `sub_1E871C` for `$A000` only |
| `sub_1E8763` | R7 = A, R6 = bank 15 |

and a row of entry points before them (`sub_1E86A5`: `lda #$20` /
`bne sub_1E86F9`, and so on for every pair) used by far-call veneers of the
form `jsr sub_1E86A5` / `jsr routine` / `jmp sub_1E871C`. The disassembler
knows the push and pop helpers from the hints (`bank_push`, `bank_pop`) and
simulates the others, so it knows which bank a call like that reaches.

`zp_E9` is a copy of the last value written to `MMC3_BANK_SELECT`; the
interrupt handlers that select other registers (CHR banks, the sound driver's
bank) write it back to `MMC3_BANK_SELECT` before returning, so that an
interrupted `sty MMC3_BANK_SELECT` / `sta MMC3_BANK_DATA` pair still writes
the register it selected.

## Interrupts

- **RESET** (`sub_1FF7A8`) waits two frames, clears RAM and then spins in a
  loop that only stirs a random number (`zp_43`/`zp_44`): the game runs from
  the NMI.
- **NMI** (`sub_1FF814`) does the sprite DMA and the PPU updates, then calls
  the frame's routines (`sub_1E81A9`, `sub_1E8000`, `sub_1E9300` …) and the
  sound driver (`sub_1E9155`, which maps bank 26 at `$A000` and calls it).
  A busy flag (`zp_24`) turns an NMI that arrives while the previous one is
  still running (a lag frame) into a short one that only refreshes the
  scroll and the sound (`sub_1E9169`).
- **IRQ**: the vector points to RAM, **`$00E3`**, where the game writes a
  `JMP` (`$4C`, `zp_E3`) and the handler's address (`zp_E4`/`zp_E5`), taken
  from the table `tbl_1FEA20` (23 handlers, `sub_1FE9FA`). The MMC3 scanline
  counter (`MMC3_IRQ_LATCH`, `MMC3_IRQ_ENABLE` …) splits the screen; the
  handlers switch CHR banks and scroll mid-frame. This trampoline is the only
  code that runs from RAM; there is no self-modifying code in ROM.

## DMC samples

The sound driver plays eight DMC samples (`sub_1AA97C`) from the table
after `data_1AB517`: rate, initial level, address byte (`$C000 + 64 × n`) and
length byte (`16 × n + 1` bytes). The samples are in the fixed bank 31,
64-byte aligned as the hardware requires:

| label | address | length |
|---|---|---|
| `dpcm_1FE000` | `$E000` | 321 bytes |
| `dpcm_1FE140` | `$E140` | 385 bytes |
| `dpcm_1FE2C0` | `$E2C0` | 65 bytes |
| `dpcm_1FE300` | `$E300` | 1025 bytes |

The table refers to them as `<((dpcm_1FE000 - $C000) >> 6)`, so it follows
the samples if they move (they must stay 64-byte aligned).

## CHR

The 32 CHR banks are `assets/chr/chr_00.bin` … `chr_1F.bin`, binary for now
(to be converted to PNG later). The game switches CHR in 1 KB and 2 KB pieces
(R0-R5) from the NMI and the IRQ handlers.
