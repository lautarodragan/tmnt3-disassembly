# Where the frame goes: stage 2 (surfing) in 2 players

Stage 2 is the stage that lags the most (`docs/lag-report.md`): 21.0% of
the frames in 2 players, 5.3% in 1 player. This page measures where the
CPU time goes, why the lagged frames are lagged, and how much an
optimisation of the NES code, or a port to a faster machine, could gain.

Numbers come from `make profile` (`tools/profile.py`, the exact cycle
profiler of the patched core: `cores/patches/mesen-profile.patch`,
`tools/emu/prof.py`). They cover the scripted plays `stage2_2p` (11424
frames) and `stage2` (26801 frames) of `tools/emu/plays.py`, only while
stage 2 is being played. The full tables are in
`docs/profile/stage2_2p.md` and
`docs/profile/stage2.md`; this page is their reading.

## How a frame is spent

All the game's work is done in `nmi_handler` (`tools/emu/game.py`). One
execution of its full path is a *run* here: one frame of game logic, from
the NMI to the RTI. The next NMI comes 29781 CPU cycles (one NTSC frame)
after the run started. If the run is still going, that NMI takes the short
path and the picture repeats: the frame is lagged. The profiler confirms
the rule exactly: in both plays every run whose work (its wall cycles
minus the short-path NMI nested in it) stays at or under 29781 cycles was
on time, and every run over it lagged (on-time runs reach 29777 cycles,
lagged ones start at 29805).

Cycles per run in 2 players, inclusive (a routine with what it calls),
over the 6629 on-time and the 2395 lagged runs:

| Part | Routine | on time | lagged |
|---|---|---:|---:|
| Game logic | `run_game_frame` | 8864 | 15249 |
| of it: enemies | `update_enemies` | 5207 | 11307 |
| of it: players | `update_players` | 1335 | 1333 |
| Sprites: the OAM buffer | `draw_objects` | 8012 | 10713 |
| Sound driver | `update_sound` | 1814 | 2059 |
| Joypads | `read_joypads` | 873 | 873 |
| Handler's own code, OAM DMA (513-514 cycles) included | `nmi_handler` | 667 | 667 |
| IRQ set-up, CHR banks, scroll, PPU queue | `start_irq_splits` and others | 313 | 314 |
| Raster IRQs (water) that fall inside the run | `irq_scroll_bands`, `irq_status_bar` | 2467 | 3646 |
| Short-path NMI, only when the run lags | `nmi_handler`, `update_sound_lagged` | 0 | 2286 |
| **Run, wall cycles** | | **23010** | **35809** |

And in 1 player, for contrast: `run_game_frame` 7923 / 15829,
`draw_objects` 5178 / 10218, sound 1766 / 2190, on-time runs 18768 cycles
on average, lagged runs 35940.

What the numbers say:

* **The frame is full even when it is on time.** An average on-time run
  in 2 players uses 23010 of 29781 cycles (77%); 1 in 20 uses more than
  29130. A 10% heavier frame is enough to lag.
* **What tips it over is the enemies.** From on-time to lagged runs the
  work grows by 9334 cycles on average (2 players): 6100 of them are
  `update_enemies` (more enemies alive and acting: `far_update_enemy_common` and
  `update_enemy_common`, the per-enemy common steps: facing, damage taken, movement, grow from 1672 to
  4788), 2700 are `draw_objects` (more sprites), 250 the sound driver.
  The raster IRQs and the short-path NMI then add their own cycles to the
  longer run.
* **Two players cost mostly sprites.** On time, 2 players draw 47 sprites
  per frame against 26 in 1 player; `draw_objects` costs 8012 cycles
  against 5178. The game logic costs 900 cycles more (a second player
  object, enemies checking two players). Lagged runs are close to the
  64-sprite limit of the OAM buffer: 60 sprites on average in 2 players,
  54 in 1 player. Lag share by sprites drawn (2 players): 3.8% of the runs
  with 40-47 sprites lag, 25.5% with 48-55, 47.7% with 56-63.
* **How far over.** In 2 players, of the lagged runs 29% are less than
  2000 cycles over the frame, 36% between 2000 and 4000, 35% more than
  4000, 8.6% more than 8000. In 1 player the spread is the same.

## The hot spots

Ranked by self cycles (executed with the routine on top of the call
stack), per run, all runs, 2 players:

| # | Routine | self | share | why it costs |
|---:|---|---:|---:|---|
| 1 | `draw_metasprite` | 5014 | 19.0% | the metasprite renderer: one loop iteration per hardware sprite, about 106 cycles each (41.7 iterations per run, plus 9.6 at 119 cycles in `draw_player2_metasprite`) |
| 2 | `irq_scroll_bands` | 1785 | 6.8% | the raster IRQ of the water (13.6 per frame, 184 cycles each with the `delay_y` delay loop that waits for the end of the scanline) |
| 3 | `update_enemies` | 1316 | 5.0% | the loop over the 8 enemy slots itself (timers, flags), before each enemy's handler |
| 4 | `draw_player2_metasprite` | 1206 | 4.6% | the metasprite of one particular slot (`draw_objects` calls it for slot 1; the same loop as `draw_metasprite` with a different attribute rule) |
| 5 | `draw_objects` | 1066 | 4.0% | per object and per pass (it draws the sorted list in two passes for flicker), seven fields copied to zero page |
| 6 | `update_channel` | 1038 | 3.9% | the sound driver, per channel (6.7 per run) |
| 7 | `read_joypad_bits` | 760 | 2.9% | both pads read twice (the usual DPCM-safe double read), 8 bits x 2 reads, 45 cycles a bit for both pads |
| 8 | `nmi_handler` | 694 | 2.6% | 513-514 of them are the OAM DMA |
| 9 | `sort_draw_order` | 677 | 2.6% | a bubble sort of the drawn slots by Y, every pair every time (n(n-1)/2 compares, no early exit): 529 on time, 1087 lagged |
| 10 | `update_enemy_common` | 643 | 2.4% | per-enemy common steps: facing, damage taken (take_enemy_damage), movement; the hit tests themselves are in check_object_hits |
| 11 | `delay_y` | 609 | 2.3% | the IRQ delay loop (`DEY` / `BPL`) |
| 12 | `map_bank_pair` and the bank stack (`push_bank_pair_00`, `push_bank_pair_02`, the restore `pop_bank_pair`) | ~1200 | ~4.5% | every enemy handler and every metasprite maps a bank pair (two MMC3 registers) and restores it: 11.4 + 7.5 calls per run, 36-65 cycles each, often mapping the pair already there |

Not significant: DMC DMA stalls (13 fetches per on-time run, 24 per
lagged run: about 4 cycles each, 50-100 cycles), the PPU queue
(`flush_ppu_queue`, 29), CHR bank and IRQ set-up (about 200). There is no
multiplication or division routine in the profile, no waiting loop in the
NMI handler, and no O(n^2) collision: enemies check the players (O(n x
players)); the only quadratic loop is `sort_draw_order`.

## What an NES-side optimisation could gain

Estimates per run, conservative, from the loops above (cycle counts of the
6502 instructions involved):

| Change | Saves | Notes |
|---|---:|---|
| Metasprite loop: attribute bit (`zp_1D` AND #$40) hoisted out of the loop (2), separate loops for horizontally flipped and plain metasprites (`BIT zp_08` / `BVC`: 6), the 64-sprite limit tested by the wrap of X instead of `DEC zp_0C` / `BMI` (5), the piece count by an end index (2) | ~15 per sprite, ~800 per run | about 15% of the loop; behaviour identical if the edge case of a full buffer is kept |
| Skip `map_bank_pair` when the pair is already mapped (the renderer maps the same pair for every object) | ~400 | needs a shadow of the mapped pair |
| `sort_draw_order` as an insertion sort over last frame's order (objects move a few pixels per frame: nearly sorted) | ~300 on time, ~800 lagged | |
| `draw_objects`: fields read in place instead of copied, one pass over the list instead of two | ~300 | |
| `read_joypad_bits`: `LDA JOY1 / AND #3 / CMP #1 / ROL` per bit (14 cycles instead of 20 per pad) | ~190 | keeps the double read; dropping the second read when no DMC sample plays would save 380 |
| Bank stack helpers inlined or replaced by a cheaper save/restore | ~500 | game logic, every enemy handler |

That is about 3000 cycles per lagged run: about a fifth of
`draw_objects` (1800 on time, 2300 lagged) plus 5% of the game logic.
The model below calls it "sprite builder -20%, joypads -190, game logic
-5%". The what-if model of
`tools/profile.py` subtracts the savings from each run's measured work
(keeping the raster IRQ time as measured, which is pessimistic: a shorter
run has fewer IRQs inside it):

| Scenario | 2P lag | 1P lag |
|---|---:|---:|
| as measured | 21.0% | 5.3% |
| sprite builder -20% | 15.6% | 4.0% |
| sprite builder -20%, joypads -190, game logic -5% (the table above) | 11.6% | 3.1% |
| sprite builder -35%, joypads -380, game logic -20%, sound -15% | 1.8% | 0.5% |

Verdict:

* **Realistic (the table above, local rewrites of a handful of
  routines): 2-player lag on stage 2 from 21% to about 12%, 1-player from
  5.3% to about 3%.** Roughly half the lag goes; the renderer alone
  (-20%) removes a quarter of it. Half of the lagged runs are more than
  3000 cycles over, and most of the excess is enemy logic.
* **Aggressive (a rewrite of the renderer, with pre-flipped metasprite
  data, and 20% off the enemy code): about 2% / 0.5%.** Getting there
  means optimising dozens of enemy handlers, not a few hot loops: after
  the renderer, no routine has more than 5% of the frame.
* **Zero lag is not reachable on the NES without changing the game**
  (fewer enemies at once, or updating half of them per frame): 8.6% of
  the lagged runs are more than 8000 cycles over, and the raster IRQs of
  the water effect take 2500 cycles a frame that the effect needs.
* No proof-of-concept build (`make OPT=1`) yet: the changes above are
  cheap to write but not to verify (the full-buffer edge case of the
  renderer, the scratch zero page the joypad loop writes, the bank
  registers other code expects), and the default build must stay
  byte-identical. The renderer loop is the first candidate.

## What an SNES port would gain instead

The 65816 runs this kind of 6502 code at about the same cycle counts, but
with cycles of 6 master clocks (3.58 MHz: FastROM, I/O) or 8 (2.68 MHz:
WRAM, SlowROM) against the NES's 1.79 MHz: about 1.4 times the NES's
cycles per frame with SlowROM, about 1.7 times with FastROM (DRAM refresh
taken off). The port would also lose work: the water's raster splits
become HDMA (no IRQs: -2500 cycles a frame), the joypads are read by the
hardware (-873). With 128 sprites and 32 per scanline (8 on the NES), the
64-sprite limit and the sprite flicker go too; drawing more than 64
sprites would cost about 106 cycles more per sprite, which the margin
covers.

| Scenario | 2P lag | 1P lag | demand p99, NES cycles |
|---|---:|---:|---:|
| CPU x1.4, no raster IRQs, no joypad loop | 3 frames (0.03%) | 1 frame | 24719 (2P) |
| CPU x1.7, no raster IRQs, no joypad loop | 0 | 0 | 20357 (2P) |

Even a SlowROM port with the NES code as it is would not lag on stage 2:
the 99th percentile of the work drops to 83% of a frame in 2 players,
68% with FastROM.

## Caveats

* The plays are scripted (seeded random input, infinite health): they
  push through the stage and fight what comes, but a human player may keep
  more or fewer enemies alive. The same profile of another play is one
  `make profile PROFILE=<play>` away.
* Cycle counts are Mesen's; it is cycle-accurate for the CPU, the MMC3 IRQ
  and DMA stalls (`docs/emulator.md`).
* The call tree in the generated pages splits a routine called from
  several places by its callers' shares; the per-callee tables of the NMI
  handler and of its direct callees are exact per run.
