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

The game keeps a stack of mapped banks in zero page (`bank_stack_depth` is its depth,
`bank_stack` up its entries). In the fixed bank 30:

| routine | does |
|---|---|
| `push_bank_pair` | push the bank number read at `$A000`, then map the pair A (R7 = A, R6 = A + 1) |
| `map_bank_pair` | map the pair A without pushing |
| `pop_bank_pair` | pop and map that pair |
| `push_bank_a000` / `pop_bank_a000` | the same as `push_bank_pair` / `pop_bank_pair` for `$A000` only |
| `map_bank_a000_and_0f` | R7 = A, R6 = bank 15 |

and a row of entry points before them (`push_bank_pair_00`: `lda #$20` /
`bne push_bank_pair`, and so on for every pair) used by far-call veneers of the
form `jsr push_bank_pair_00` / `jsr routine` / `jmp pop_bank_pair`. The disassembler
knows the push and pop helpers from the hints (`bank_push`, `bank_pop`) and
simulates the others, so it knows which bank a call like that reaches.

`bank_select_copy` is a copy of the last value written to `MMC3_BANK_SELECT`; the
interrupt handlers that select other registers (CHR banks, the sound driver's
bank) write it back to `MMC3_BANK_SELECT` before returning, so that an
interrupted `sty MMC3_BANK_SELECT` / `sta MMC3_BANK_DATA` pair still writes
the register it selected.

## Interrupts

- **RESET** (`reset_handler`) waits two frames, clears RAM and then spins in a
  loop that only stirs a random number (`random_hi`/`random_lo`): the game runs from
  the NMI.
- **NMI** (`nmi_handler`) does the sprite DMA and the PPU updates, then calls
  the frame's routines (`flush_ppu_queue`, `run_game_frame`, `draw_objects` …) and the
  sound driver (`update_sound`, which maps bank 26 at `$A000` and calls it).
  A busy flag (`nmi_busy`) turns an NMI that arrives while the previous one is
  still running (a lag frame) into a short one that only refreshes the
  scroll and the sound (`update_sound_lagged`).
- **IRQ**: the vector points to RAM, **`$00E3`**, where the game writes a
  `JMP` (`$4C`, `irq_trampoline`) and the handler's address (`irq_trampoline+1`/`irq_trampoline+2`), taken
  from the table `tbl_irq_handlers` (23 handlers, `install_irq_handler`). The MMC3 scanline
  counter (`MMC3_IRQ_LATCH`, `MMC3_IRQ_ENABLE` …) splits the screen; the
  handlers switch CHR banks and scroll mid-frame. This trampoline is the only
  code that runs from RAM; there is no self-modifying code in ROM.

  `set_irq_split_mode` picks the split scheme: `irq_split_mode` N installs
  handler N at the next NMI, with the first split at `irq_first_lines`[N].
  Seen in the emulator (the plays and the attract mode, reading
  `irq_split_mode` every frame):

  | mode | where | handler |
  |---|---|---|
  | `$01` | most areas (0, 3-8) | `irq_status_bar`: the HUD at the bottom (CHR `$FE`, the HUD's VRAM address, scroll 0; more splits for the portraits and HUD updates) |
  | `$11` | area 0 (the beach) | `irq_animated_tiles`: cycles R1 through `animated_chr_banks` every 32 frames (animated background), then the HUD |
  | `$03` | area 1 (surfing) | `irq_scroll_bands`: one split per band, each with its own scroll |
  | `$05` | area 2 | `irq_parallax_bands` (keeps its own state in `$0390-$03A7`, sets `sprite_wave_y`) |
  | `$02` | area 3, briefly | `irq_top_band_scroll` |
  | `$0D` | area 5 | `irq_fix_scroll_below`: scroll 0 from its line, then the HUD |
  | `$09` | area 7 | `irq_nametable_bands`: the VRAM address `$2800` from line `ram_0395` (the lower part from the other nametable) |
  | `$16` | title | `irq_font_below` |
  | `$04`, `$0C`, `$0E` | story scenes of the attract mode | `irq_line_wave`, `irq_story_chr`, `sub_1FF2BA` |

  A handler that runs its own split above the HUD hands over to
  `irq_status_bar` and gets reinstalled through `irq_handler_chain`.

## DMC samples

The sound driver plays nine DMC sample ids, `$B3`-`$BB` (`play_sample`), from
the table `dmc_samples`: rate, initial level, address byte (`$C000 + 64 × n`)
and length byte (`16 × n + 1` bytes). They use five samples, 64-byte aligned
as the hardware requires; four are in the fixed bank 31, the long one in
bank 15 (`$0F`), which the title screen maps at `$C000`
(`map_bank_a000_and_0f`) just before it plays `$BB` when Start is pressed:

| label | ids | address | length |
|---|---|---|---|
| `dpcm_sample_b3` | `$B3`-`$B6` (four rates) | `$E000` | 321 bytes |
| `dpcm_sample_b7` | `$B7`, `$B8` (two rates) | `$E140` | 385 bytes |
| `dpcm_sample_b9` | `$B9` | `$E2C0` | 65 bytes |
| `dpcm_sample_ba` | `$BA` | `$E300` | 1025 bytes |
| `dpcm_sample_bb` | `$BB` | `$C000` of bank 15 | 4033 bytes |

The music's drums play `$B3`-`$BA` (`drum_sounds`). The table refers to the
samples as `<((dpcm_sample_b3 - $C000) >> 6)`, so it follows them if they
move (they must stay 64-byte aligned).

## CHR

The 32 CHR banks are `assets/chr/chr_00.bin` … `chr_1F.bin`, binary for now
(to be converted to PNG later). The game switches CHR in 1 KB and 2 KB pieces
(R0-R5) from the NMI and the IRQ handlers.
