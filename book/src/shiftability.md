# Shiftability

Milestone 3 makes the source *shiftable*: inserting or removing bytes
anywhere must not break the game, because every reference between code and
data goes through a label instead of a ROM address written as a number.
This page says how the source writes references, how that is tested, what
passes and what is still fixed by the hardware or the layout.

## How references are written

- **Code operands** into ROM were labels since milestone 1. What was left
  were numbers hidden in other forms, found by `tools/shift.py scan` (below)
  and by running shifted builds:
  - **pointers in data**: tables written as `.byte` pairs are `.addr` rows
    now (`ptrs_enemy_points`, `ptrs_demo_inputs`, `ptrs_oam_metasprites`,
    the palette pointer `data_0EA292`, `camera_event_collision`); lists that
    point into themselves are `label+offset` (`map_screens_area5`,
    `map_screens_area16`, like the other areas' screen lists);
  - **sound streams**: the `$FD` (call) and `$FE $FF` (goto) commands of
    every music and effect stream ([Sound driver](sound.md)) take an
    address; all 404 are `.addr` now, their targets named after the stream
    (`song_A2_sq2_loop`, `song_A3_drums_sub`); the driver reads an address
    below `$C000` from bank 26, at or above from the stream's own bank, so a
    stream's calls and gotos must stay in its bank (none crosses);
  - **code compared with code**: `check_tamper_prg` compares the operands of
    the two `jsr` in `start_from_title` with `tamper_expected_target_1` and
    `tamper_expected_target_2`, which were the numbers `$86ED` and `$B35D`
    (moving `map_bank_pair_0C` or `check_tamper_vram` would have set
    `tamper_prg`, see [Curiosities](curiosities.md)); they are `.addr` of the
    two routines;
  - **code left as bytes**: the generator writes what the traces never ran
    and no path reached as `.byte`. A state table pointed at such bytes with
    `.addr $BFFB`; they are `charger_35_state_2` now, decoded, its `jsr` and
    `jmp` labels. Bank 30's unused `push_bank_pair` veneers were bytes with
    relative branches.
- **Immediates.** Pointers loaded into registers are `#<label` / `#>label`.
  The generator had also turned a few numbers into such pairs: the scroll
  speed `$FF01` into `#<data_1FFF01` / `#>data_1FFF01` (a label it had put in
  the middle of the `$FF` run before the vectors) and the CHR banks
  `$8D`/`$8E` into a pointer to a routine; they are numbers again.
- **Verified numbers** carry `[num]` in their comment: an immediate pair
  that `scan` takes for a possible pointer (two values that make the address
  of some label), a `.byte` row whose words look like pointers, after it
  was checked that they are positions, velocities, CHR banks, PPU addresses
  (`lda #$E0 ; X offset -32 (zp_10) [num]`).
- **Banks.** Banks do not move in a shifted build, only what is inside them,
  so the bank numbers are not what breaks. Still, where a bank number goes
  with a label it is computed from it: the PRG memory areas of
  `src/tmnt3.cfg` have `bank =` attributes and `src/nes.inc` defines
  `BANK_NUMBER(label)` (`$20` + its bank: the number byte at the start of the
  bank, what `map_bank_a000` takes) and `PAIR_NUMBER(label)` (what
  `map_bank_pair` and `push_bank_pair` take for the pair holding the label).
  The first byte of each switchable bank, which `push_bank_pair` reads
  through `BANK_NUMBER_A000`, is `bank_number_0C:` / `.byte
  BANK_NUMBER(bank_number_0C)`.
- **DMC samples** must start on a 64-byte boundary at `$C000` or above
  (`$4012` holds (address - `$C000`) / 64). Each `dpcm_sample_` label has an
  `.align 64` before it (the segments `BANK_0F` and `BANK_1F` are aligned to
  `$40` in the config), `dmc_samples` computes the `$4012` values from the
  labels, and an `.assert` per sample checks the boundary.
- **The CPU vectors** end bank 31: an `.assert` before them.

### `LAYOUT:` comments

Some blocks are read past their end into the next labelled block: a table
indexed on into the following table (`thrown_enemy_x_vel` into
`thrown_enemy_z_vel`), a checksum loop over two texts (`text_konami_1992`
and `text_konami_1991`), a sound stream that runs on into a label inside it
(a `_loop` target), the 65 bytes of `dpcm_sample_b9` that end with the
first byte of `dpcm_sample_ba`. The later block's label carries a comment
with `LAYOUT:` (on the line before or after it, or on its own line), which
says why, and `tools/shift.py --labels` does not move it. There are about a
hundred.

Where an instruction names one label but only ever reads another block (a
table indexed from a high value whose base falls in the routine before
it), the operand names the block it reads: `lda data_0BC86D-3,y` instead of
`lda loc_0BC869+1,y`.

## The shift test

`tools/shift.py build` copies `src/` to `build/shift/src/`, inserts filler
bytes (`$EA`, NOP, harmless if it ever runs) and assembles
`build/shift/tmnt3.nes`, and the same source without filler as
`build/shift/base/tmnt3.nes`. Line numbers in the copy stay those of
`src/`, so `tools/shift.py diff` lists, per source line, the bytes that
relocated.

**Units.** Most even/odd bank pairs are one 16 KB block at `$A000-$DFFF`:
code runs from the end of the even bank into the odd one (bank 0's last
`jsr` has its high byte at `$C000` of bank 1) and tables continue across the
boundary. A pair is merged when its odd bank's first byte is not under a
label; the shifted build links it as one memory area, so whatever crosses
`$C000` stays contiguous and the odd bank moves with the even one. Banks 14
and 15 (nothing crosses: bank 15 starts with its DMC sample) and 26-31 are
units of their own. A merged pair is only
correct because the game never runs the code at the end of an even bank, or
reads the data at the start of the odd one, with another bank mapped beside
it (`snes/views.txt` lists the combinations the traces saw).

**Where the filler goes**, per bank (`--amounts`: `default`, `alt`, `max`,
a number, or `0C=8,1F=4`; `--banks` limits it):

- after the bank number byte, which stays at `$A000` (banks 27-29 have one
  at `$C000` too);
- in the odd bank of a merged pair, before its first label (or as NOPs
  between two instructions, or on the line of a code label);
- in bank 15 after its DMC sample, which starts the bank (its `.align`
  would turn any filler before it into 64 bytes, more than the bank has
  free);
- at the start of banks 30 and 31 (the samples of bank 31 then move by 64
  bytes, their `.align`).

**Free space.** The bytes come from the end of each unit: the linker's free
space, then the regions listed in `FREE` in `tools/shift.py`, bytes nothing
reads: `$FF` runs and stale copies of other banks' bytes at the same
addresses (leftovers of an earlier build in the EPROM image: bank 7's tail
is bank 15's, with an older "MSTR" and date), never read in the traces and
after the bank's last label; bank 31's from the end of its `$FF` run before
`data_1FFFEF`. Banks 4/5 have no free byte at all: `ROTATE` moves the
routine at the end of bank 5 (`sub_05DFF1`, 15 bytes, only called with the
pair mapped) to just after bank 4's number byte, which shifts everything
between by 15 bytes. Banks 24/25 have 4 free bytes.

**Data labels** (`--labels P --seed S`): one more byte before a fraction P
of the data labels (appended to the `.byte` line before the label), within
each unit's free space: blocks move relative to each other, which catches a
table read past its end. Labels with `LAYOUT:` are left alone.

```sh
make shift-test                                       # default amounts, then the comparison
make shift-test SHIFT=alt SHIFT_FLAGS="--labels 0.3 --seed 2"
make shift-test SHIFT=max
python3 tools/shift.py build --banks 1B               # only bank 27
SHIFT_DIR=build/shift python3 tools/shift_check.py stage3 --frames 3000
```

### Comparing two builds that are not cycle-identical

A shifted build takes other cycles: a page crossing costs one more, the
NOPs two each when they run. Three things in this game depend on cycles,
and the comparison removes them:

- **lag**: both machines run with Mesen's lag-free overclock
  (`LAG_FREE` in `tools/emu/sync.py`), so no frame lags;
- **random numbers**: the idle loop of `reset_handler` stirs
  `random_hi`/`random_lo` until the NMI comes, so the number depends on how
  long the frame took. Both ROMs are **VERIFY builds** (`-D VERIFY`): the
  loop copies the number from a mailbox (`VERIFY_RNG_MAILBOX`, `$6000`, PRG
  RAM) that the harness writes before every frame, in a loop of the same
  size (the layout is the normal build's);
- **joypads**: `read_joypads` reads both pads twice and drops the frame's new
  buttons when the reads differ, which happens when a DMC sample's DMA
  steals a cycle in the middle of a read, at a moment that depends on the
  build. VERIFY builds do not start the samples (`play_sample` writes `$0F`
  to `SND_CHN` instead of `$1F`).

`tools/shift_check.py` runs both builds side by side (two copies of the
core), with the same inputs: the attract mode, a stage from its start, or a
play of `tools/emu/plays.py`. Every 4 frames the pictures must be equal; a
difference confined to a few dots at an IRQ split (the handler's write
lands after the instruction it interrupted) is counted apart, one of up to
128 pixels is tolerated unless it lasts 30 comparisons (a nametable column
a few cycles later in the first frames of a stage). The APU writes are
compared as one stream, the `$4012` values through the samples' labels in
each build. `make shift-test` runs `tests/test_shift.py`: the attract mode
(4000 frames), the start of each stage (1500 frames each) and the twelve
plays, cut to `SHIFT_PLAY_FRAMES` game frames (6000 by default): about 15
minutes. `make emu-test` leaves it out (it runs with `SHIFT_TEST=1`).

### Finding what breaks

- `tools/shift_diag.py SCENARIO --out build/shift_x` runs the pair with the
  code/data logger of the patched core on, maps every PRG byte each build
  executed or read back to its source line and byte, and stops at the first
  chunk of frames where the shifted build executes or reads something the
  normal build never did, or reads it with another instruction. It prints
  the reading instruction: with `lda (zp_08),y` reading the middle of
  `palette_colors`, the pointer `data_0EA292` was the culprit.
- Shifting one unit at a time (`--banks 0E`, `--banks 0C,0D`) says which
  bank holds the bad reference.

### What the scan checks

`python3 tools/shift.py scan` (`make shift-scan`; `tools/refscan.py` does
the work on a debug build) fails on:

- `imm-pointer`: two immediates stored to P and P+1, where P is used as a
  pointer somewhere (`(P),y`, `jmp (P)`), or pushed for an `rts`, making a
  ROM address, written as numbers;
- `abs-number`: an operand written as a number in `$8000-$FFFF` (not a
  mapper register);
- `data-number`: `.addr` / `.word` with such a number;
- `table-number`: a table read as pointers (`lda T,y` / `sta P`, `lda U,y` /
  `sta P+1`, P a pointer) whose entries are mostly ROM addresses but written
  as numbers.

With `--list` it also prints what must be checked by hand, until marked:
`imm-pair` (immediates loaded near each other, or into two registers before
a `jsr`, that make a label's address), `word-run` (a data label whose first
words point just after it), `code-bytes` (a `$20`/`$4C` and the address of a
reachable code label inside `.byte` rows: marked `[unreached]` when it is
code no label or pointer reaches), `read-past` and `rebase` (from the
traces' readers, `cdl/tmnt3.cdl`: an instruction that reads a block other
than the one its operand names). CI runs the scan, builds a shifted ROM with
`--labels 0.3` and its diff; another job runs `tests/test_shift.py`.

## Status

The default shift (every bank by 1-14 bytes, banks 4/5 by the rotation,
bank 31 by 64) passes `tests/test_shift.py`: the attract mode, the eight
stage starts and the twelve plays, also at their full length
(`SHIFT_PLAY_FRAMES=60000`: about 430,000 game frames, through every stage,
its bosses and the stage clears). So do (each a full run of the 21 tests,
plays of 4000 game frames):

```sh
make shift-test SHIFT=alt SHIFT_FLAGS="--labels 0.3 --seed 2"    # 508 data labels moved
make shift-test SHIFT=max SHIFT_FLAGS="--labels 0.5 --seed 3"    # up to 256 bytes per pair, 508 labels
```

and the attract mode and stage starts with `--labels 0.6` and seeds 4, 5
and 6 (about 880 labels each) and `--labels 0.9 --seed 7` (1,245). Each `--labels` seed passed when last run; adding a `LAYOUT:`
comment changes which labels a seed picks, and a seed may still find a
block read past its end on a path the traces never took (an alt seed found
`map_tile_collision_area16`, which lies inside an OAM metasprite).

What was converted for it: 4 pointer tables (63 pointers) and 3 single
pointers in data, 16 pointers in screen lists, the 404 sound stream
operands, the 2 tamper-check operands, one state-table entry and the code
it pointed at (8 operands), 6 false pointers back to numbers; 96 `LAYOUT:`
comments and 11 operands rebased; 99 bank numbers written as
`BANK_NUMBER` / `PAIR_NUMBER` (17 of them the number bytes) and 6 as
`.bank`; 107 lines marked `[num]`, 13 `[unreached]`.

## Known fixed references

These are fixed on purpose, or by the hardware:

- **The bank number byte** first in each switchable bank (`push_bank_pair`
  reads `$A000` to know the mapped pair).
- **The vectors** at `$FFFA`; the code they point to can move.
- **DMC samples** on 64-byte boundaries; growing what is before one moves it
  to the next boundary. Bank 15's sample starts the bank: anything inserted
  before it costs 64 bytes.
- **Pairs.** Code and tables that cross `$C000` tie the two banks of a pair
  together; most of the game's data is reached through the pair mapped by
  `map_bank_pair`, so a table can move inside its pair, not to another pair;
  a sound stream and its call and goto targets share a bank (banks 15, 26,
  27-29: the driver maps the stream's bank at `$C000`, bank 26 is at
  `$A000`).
- **Free space** is small: 0 bytes in banks 4/5 (the rotation), 4 in banks
  24/25, 33 in banks 2/3; the `--labels` runs move only as many labels per
  unit as there are free bytes.
- **Coverage.** `LAYOUT:` comments and `rebase` come from the traces: a
  table read past its end only on a path the traces never took has no
  comment yet, and a `--labels` seed that moves the next label breaks it
  there (`tools/shift_diag.py` finds it). Likewise a pointer in data that
  only untraced code reads may still be a number if `scan` cannot see the
  read (double indirection, pointers copied through RAM).
- **Unreached code** left as bytes (13 places marked `[unreached]`): its
  operands are numbers, harmless as long as nothing reaches it.
- **The SNES build** (`make snes`) assembles the same source with `-D SNES`
  in the NES layout; it does not use the shifted layout.
