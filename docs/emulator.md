# Emulator harness

Everything that runs the game: `cores/`, `tools/emu/`, `tools/trace.py`,
`tools/lag.py`, `tests/`.

## The core

`make cores` (`cores/build.sh`) clones the libretro port of Mesen
(github.com/libretro/Mesen) at a pinned commit into `build/src/mesen`,
applies `cores/patches/mesen-cdl.patch` and builds
`build/cores/mesen_libretro.so`. Mesen was chosen over FCEUmm and Nestopia
for its accuracy (cycle-accurate 6502 and PPU, MMC3 IRQ, DMC DMA stalls:
what decides how many frames lag) and because every CPU access in it
already carries its kind (opcode, operand, data, dummy read, DMC fetch),
which keeps the patch small. The patch adds (`Core/NesCdl.*`,
`Libretro/nescdl_api.inc`):

* the CDL tracer (format: `docs/cdl-format.md`),
* a write watch over the CPU address space (RAM, PRG RAM, PPU/APU and
  mapper registers): writer PC and PRG location, value, frame,
* frame timing: per `retro_run`, CPU cycles, cycles spent in a given idle
  loop, NMIs and where they interrupted the CPU, IRQs,
* (`cores/patches/mesen-profile.patch`, applied after it: `Core/NesProf.*`)
  an exact cycle profiler: every instruction's cycles by location and by
  routine on a shadow call stack that follows S, (caller, callee) edges
  with inclusive cycles, interrupts kept apart, and NMI runs split into
  on-time and lagged ones (`tools/emu/prof.py`),
* side-effect-free access to the CPU and PPU buses, PRG/CHR ROM, internal
  RAM, PRG RAM, nametables, palette, OAM, the current PRG/CHR mapping and
  the CPU registers,
* (`cores/patches/mesen-windows.patch`, applied last) per MMC3 mapping
  context, the CPU windows it executed, read, and fetched by DMC or OAM DMA
  (the CDL's context fields; the SNES port's view set comes from them).

## SNES cores (the SNES port)

`make snes-cores` builds two libretro SNES cores for the SNES port
(`docs/snes-port.md`): snes9x (`cores/build.sh snes9x`) with the contra3
disassembly's CDL patch and this project's `cores/patches/snes9x-mem.patch`
(VRAM, CGRAM, OAM, ROM and 65816 register reads), and bsnes
(`cores/build.sh bsnes`, work RAM exposed) as a second opinion. Pinned
commits and those two patches come from the contra3 disassembly.
`tools/emu/snes.py` runs the SNES ROM behind the `retro.Console`
interface: the NES RAM is at the same addresses, `hold` takes NES button
names (mapped as the port maps them), so `game.py` and `plays.py` drive it
unchanged; `vram()`, `cgram()`, `oam()`, `regs()` on snes9x.

`tools/emu/sync.py` advances machines by the game's frame counter
(`run_logic`, `press_logic`, a `start_game` by logic frames, `record`: RAM
after every logic frame of a play) and names the machines: `nes`,
`nes-lagfree` (Mesen's `mesen_overclock` "Medium" with
`mesen_overclock_type` "After NMI": 250 more scanlines of CPU time after
each NMI; stage 2 in 2 players goes from 5% lagged frames to none),
`snes`, `snes-bsnes`. `tools/compare.py` records a play on two of them and
reports the first logic frame whose RAM differs:

```
python3 -m tools.compare stage2 --a nes --b nes-lagfree --frames 1500
```

(nes against nes-lagfree: identical for 1205 logic frames of stage 2, RNG
left out, then the RNG's different stirring shows.)

## The ROM

Never committed. `tools/emu/rom.py` looks for `$TMNT3_ROM`, then
`build/tmnt3.nes` (the matching build), then `rom/tmnt3.nes` (gitignored:
put or symlink your dump there), checking the SHA-1 of the defaults.

## Python

```python
from tools.emu import game, plays, retro
c = retro.Console("rom/tmnt3.nes")
game.start_game(c, stage=2, players=2)     # 2 TURTLES A, stage 2
c.hold("right", "b"); c.run(60)            # pad 1; port=1 for pad 2
c.image().save("out/x.png")
c.peek(game.STAGE), c.ram(0x400, 0x100), c.oam(), c.palette(), c.mapping()
blob = c.save_state(); c.load_state(blob)
c.watch(game.NMI_BUSY); c.run(1); c.watch_log()
c.timing(True, idle=[game.IDLE_LOOP]); c.run(60); c.frames()
c.cdl_enable(); c.run(600); c.cdl_snapshot().save("out/x.cdl")
```

RAM addresses and how they were found: `tools/emu/game.py`.

## Plays, tracer, lag

* `tools/emu/plays.py`: seeded scripted plays of each stage, 1P and 2P,
  with infinite health and lives (pokes of `HP_P1/HP_P2`, `LIVES_P1/LIVES_P2`,
  documented there). Stages are started by poking the stage index during
  the intro story.
* `make trace` merges every scenario into `cdl/tmnt3.cdl`
  (`make trace-quick`: plays cut to 3000 game frames).
* `make lag` writes the lag report (`python3 -m tools.lag --docs` writes
  `docs/lag-report.md` and its screenshots in `docs/lag/`).
* `make profile` (`tools/profile.py`): where the NMI handler's cycles go
  over a play's stage, ranked by routine, as a call tree, per interrupt,
  with a lag model and what-if savings (`out/profile/<play>.md`;
  `PROFILE=--docs` writes `docs/profile/`). Analysis of stage 2:
  `docs/profile-stage2.md`.
* `make emu-test`: golden screenshots (title, attract demo, every stage
  start, stage 2 in 2P), harness and CDL checks. `make goldens` rewrites
  the goldens. CI (`.github/workflows/emu.yml`) builds the core and runs the
  suite; without a ROM there, the emulator tests are skipped.
