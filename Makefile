# TMNT III: The Manhattan Project (NES, USA) disassembly -- build with ca65/ld65.
#
#   make            build build/tmnt3.nes and check it against tmnt3.sha1
#   make compare    the same
#   make disasm BASEROM=path/to/tmnt3.nes [CDL=cdl/tmnt3.cdl]
#                   rerun the generator into build/disasm/ (src/ untouched)
#   make clean
#   make book       the mdBook in book/ (needs mdbook), after book-check
#   make snes       the SNES port, build/tmnt3-snes.sfc (docs/snes-port.md)
#   make shift-test the emulator check of a shifted build (book: Shiftability)
#
# The build doesn't need the original ROM: everything is in src/ and assets/.

rom      := build/tmnt3.nes
sha1file := tmnt3.sha1

CA65   ?= ca65
LD65   ?= ld65
PYTHON ?= python3

CA65FLAGS := -I src --bin-include-dir assets
LD65FLAGS := -C src/tmnt3.cfg

# src/main.asm includes every bank file: it is the only translation unit.
src_files   := $(shell find src -name '*.asm' -o -name '*.inc')
asset_files := $(shell find assets -type f)

.DEFAULT_GOAL := all
.DELETE_ON_ERROR:
.PHONY: all compare clean disasm book book-check

all: compare

build:
	mkdir -p build

build/main.o: $(src_files) $(asset_files) | build
	$(CA65) $(CA65FLAGS) -o $@ src/main.asm

$(rom): build/main.o src/tmnt3.cfg
	$(LD65) $(LD65FLAGS) -m build/tmnt3.map -Ln build/tmnt3.lbl -o $@ build/main.o

# Check the built ROM against tmnt3.sha1: line 1 is the whole iNES file,
# line 2 the same without its 16-byte header (PRG + CHR only).
compare: $(rom)
	@if command -v sha1sum >/dev/null; then sha="sha1sum"; else sha="shasum -a 1"; fi; \
	 full=$$($$sha $(rom) | cut -d' ' -f1); \
	 bare=$$(tail -c +17 $(rom) | $$sha | cut -d' ' -f1); \
	 want_full=$$(sed -n 1p $(sha1file) | cut -d' ' -f1); \
	 want_bare=$$(sed -n 2p $(sha1file) | cut -d' ' -f1); \
	 ok=1; \
	 if [ "$$full" = "$$want_full" ]; then echo "$(rom): OK ($$full)"; \
	 else echo "$(rom): MISMATCH (got $$full, want $$want_full)"; ok=0; fi; \
	 if [ "$$bare" = "$$want_bare" ]; then echo "$(rom) without header: OK ($$bare)"; \
	 else echo "$(rom) without header: MISMATCH (got $$bare, want $$want_bare)"; ok=0; fi; \
	 [ $$ok = 1 ]

clean:
	rm -f build/main.o $(rom) build/tmnt3.map build/tmnt3.lbl
	rm -rf build/disasm build/snes build/shift build/dbg
	rm -f $(snes_rom) build/tmnt3-snes.views build/tmnt3-snes.map build/tmnt3-snes.lbl

# Rerun the generator (tools/disasm.py) into build/disasm/{src,assets} and
# its report into build/disasm/disasm_report.md.  Compare with
# `diff -r src build/disasm/src`.  src/ itself is hand-maintained since
# milestone 2 (names): never regenerate it in place; rename with
# tools/rename.py.
BASEROM ?=
CDL     ?= $(wildcard cdl/tmnt3.cdl)

disasm:
	@test -n "$(BASEROM)" || { echo 'usage: make disasm BASEROM=path/to/tmnt3.nes [CDL=...]'; exit 1; }
	$(PYTHON) tools/disasm.py $(BASEROM) $(if $(CDL),--cdl $(CDL)) \
	    --out build/disasm --report build/disasm/disasm_report.md

# The book (book/, published to GitHub Pages by .github/workflows/book.yml).
# book-check: every label, constant and path the book names must exist, and
# the RAM map's table must match src/ram.inc (tools/ram_map.py writes it).
MDBOOK ?= mdbook

book-check:
	$(PYTHON) tools/check_book_names.py
	$(PYTHON) tools/ram_map.py --check

book: book-check
	$(MDBOOK) build book

# --- Emulator harness (tools/emu/, tests/, cores/; docs/cdl-format.md) ---
# The core is a libretro build of Mesen (pinned commit) with the CDL /
# timing / watch patch. The emulator targets run the original ROM
# (tools/emu/rom.py: $TMNT3_ROM, build/tmnt3.nes or rom/tmnt3.nes).
CORE   := build/cores/mesen_libretro.so

.PHONY: cores emu-test goldens trace trace-quick lag profile

# The libretro core (Mesen, pinned commit + cores/patches/mesen-cdl.patch).
cores: $(CORE)
$(CORE): cores/build.sh $(wildcard cores/patches/*.patch)
	cores/build.sh mesen

# emu-test: the pytest suite (golden screenshots of the title and stage
# starts, CDL and harness checks). ROM: $$TMNT3_ROM, build/tmnt3.nes or
# rom/tmnt3.nes (see tools/emu/rom.py).
#   make emu-test [ROM=other.nes] [TESTS="tests/test_screens.py ..."]
TESTS ?= tests
emu-test: cores
	$(PYTHON) -m pytest $(TESTS) $(if $(ROM),--rom "$(abspath $(ROM))")

# goldens: rewrite tests/goldens/ (only after changing the tests or the core).
goldens: cores
	$(PYTHON) -m pytest tests/test_screens.py --update-goldens

# trace: run every tracer scenario with the CDL on and merge into cdl/tmnt3.cdl.
#   make trace [TRACE="attract play_stage2_2p"]
trace: cores
	$(PYTHON) -m tools.trace $(TRACE)

trace-quick: cores
	$(PYTHON) -m tools.trace --quick $(TRACE)

# lag: per stage and mode (1P/2P), the share of lagged frames and the worst
# stretches, with screenshots (out/lag/), summary in docs/lag-report.md.
lag: cores
	$(PYTHON) -m tools.lag $(LAG)

# profile: exact cycle profile of the NMI handler over a play's stage
# (tools/profile.py; default stage2_2p and stage2), ranked tables in
# out/profile/<play>.md; PROFILE="--docs" also writes docs/profile/.
#   make profile [PROFILE="stage2_2p --frames 3000"]
profile: cores
	$(PYTHON) -m tools.profile $(PROFILE)


# --- Shiftability (milestone 3; book: Shiftability) -----------------------
# shift-build: build/shift/tmnt3.nes, the source with filler bytes in every
# bank (tools/shift.py), and build/shift/base/tmnt3.nes, the same source
# unshifted; both with -D VERIFY (random numbers from a mailbox: see
# tools/shift_check.py). shift-test runs both side by side through the
# attract mode, every stage start and the plays (tests/test_shift.py).
#   make shift-test [SHIFT=default|alt|N|BB=N,...] [SHIFT_FLAGS="--labels 0.3 --seed 2"]
#   make shift-scan    hardcoded ROM references left in the source
SHIFT       ?= default
SHIFT_FLAGS ?=

.PHONY: shift-build shift-test shift-scan

shift-build:
	$(PYTHON) tools/shift.py build --amounts $(SHIFT) $(SHIFT_FLAGS)
	$(PYTHON) tools/shift.py diff

shift-test: shift-build compare cores
	SHIFT_TEST=1 $(PYTHON) -m pytest -ra tests/test_shift.py

shift-scan:
	$(PYTHON) tools/shift.py scan


# --- SNES port (docs/snes-port.md; snes/, tools/snes/) ----------------------
# build/tmnt3-snes.sfc: HiROM FastROM. The runtime (snes/*.asm, linked by
# snes/snes.cfg) plus the views of snes/views.txt, laid out by
# tools/snes/mkrom.py from the NES-shaped program. Milestone 0: the program
# is the NES build itself and the runtime a start-up stub with a test
# screen; nothing of src/ is assembled differently yet, `make` is unchanged.
#   make snes        build it
#   make snes-check  snes/views.txt up to date with cdl/tmnt3.cdl
#   make snes-cores  the SNES libretro cores (snes9x with CDL and memory API, bsnes)
snes_rom   := build/tmnt3-snes.sfc
snes_src   := $(wildcard snes/*.asm snes/*.inc)
SNES_CA65FLAGS := --cpu 65816 -I snes --bin-include-dir build/snes

.PHONY: snes snes-check snes-cores snes-sound snes-sound-test snes-runtime-test

snes: $(snes_rom)

build/snes:
	mkdir -p build/snes

build/snes/chr_00.2bpp: assets/chr/chr_00.bin tools/snes/chr.py | build/snes
	$(PYTHON) -m tools.snes.chr $< $@

build/snes/view_table.bin: snes/views.txt tools/snes/views.py | build/snes
	$(PYTHON) -m tools.snes.views --views snes/views.txt --table $@

build/snes/runtime.o: $(snes_src) | build/snes
	$(CA65) $(SNES_CA65FLAGS) -o $@ snes/boot.asm

# The runtime (snes/runtime/*.asm, linked with the start-up stub) and its
# data: the CHR images and the sound program, placed by tools/snes/layout.py
# in the lower halves of banks $C1 and up (build/snes/layout.inc, .json).
rt_modules := ppu oam vblank apu data verify init hwentry nmi irq build_id enemy
rt_objs    := $(patsubst %,build/snes/rt_%.o,$(rt_modules))
rt_src     := $(wildcard snes/runtime/*.asm snes/runtime/*.inc)

build/snes/layout.inc: $(rom) build/snes/apu.bin snes/runtime/nes_palette.txt tools/snes/layout.py | build/snes
	$(PYTHON) -m tools.snes.layout --nes $(rom) --apu build/snes/apu.bin

build/snes/rt_%.o: snes/runtime/%.asm $(rt_src) snes/snes.inc build/snes/layout.inc build/snes/view_table.bin | build/snes
	$(CA65) $(SNES_CA65FLAGS) $(RT_FLAGS) -I snes/runtime -I build/snes -o $@ $<

# The build id (snes/runtime/build_id.asm, docs/snes-native.md): the git
# commit, rewritten only when it changes ("unknown" without git).
build/snes/build_id.inc: FORCE | build/snes
	$(PYTHON) -m tools.snes.build_id --inc $@

build/snes/rt_build_id.o: build/snes/build_id.inc

.PHONY: FORCE
FORCE:

build/snes/runtime.bin: build/snes/runtime.o $(rt_objs) snes/snes.cfg
	$(LD65) -C snes/snes.cfg -m build/tmnt3-snes.map -Ln build/tmnt3-snes.lbl -o $@ build/snes/runtime.o $(rt_objs)

# The program: src/ assembled with -D SNES (src/hw.inc calls the runtime,
# whose addresses build/snes/rt_symbols.inc gives), linked in the shape of
# the cartridge by snes/program.cfg: the banks the views are made of.
build/snes/rt_symbols.inc: build/snes/runtime.bin
	sed -n 's/^al \([0-9A-F]*\) \.\(rt_[A-Za-z0-9_]*\)$$/\2 = $$\1/p' build/tmnt3-snes.lbl > $@

build/snes/program.o: $(src_files) $(asset_files) build/snes/rt_symbols.inc snes/irq_sites.inc | build/snes
	$(CA65) $(CA65FLAGS) -g -D SNES -I build/snes -I snes -o $@ src/main.asm

build/snes/program.nes: build/snes/program.o snes/program.cfg
	$(LD65) -C snes/program.cfg -m build/snes/program.map -Ln build/snes/program.lbl \
	    --dbgfile build/snes/program.dbg -o $@ build/snes/program.o

$(snes_rom): build/snes/program.nes build/snes/runtime.bin build/snes/layout.inc snes/views.txt tools/snes/mkrom.py tools/snes/views.py tools/snes/sprites.py
	$(PYTHON) -m tools.snes.mkrom --prg build/snes/program.nes --views snes/views.txt \
	    --sprites build/snes/program.dbg \
	    --runtime build/snes/runtime.bin --layout build/snes/layout.json \
	    --out $@ --map build/tmnt3-snes.views

# The runtime against the NES (tools/snes/runtime_test.py): a trace of the
# game's PPU, mapper and APU accesses played through it in snes9x, VRAM,
# CGRAM, OAM and the sound packets compared after every frame.
snes-runtime-test: $(rom) cores
	$(PYTHON) -m tools.snes.runtime_test --play stage2 --frames 4000 --apu

snes-check:
	$(PYTHON) -m tools.snes.views --check

snes-cores:
	cores/build.sh snes9x
	cores/build.sh bsnes

# The sound program (snes/sound/, docs/snes-port.md 3.7): build/snes/apu.bin,
# the SPC700 image the runtime will upload. snes-sound-test records stage 2's
# APU writes from the NES (Mesen), plays them through the program in snes9x
# and compares the audio (out/sound/stage2_{nes,snes}.wav, report on stdout).
snes-sound: build/snes/apu.bin

build/snes/apu.bin: $(rom) snes/sound/apu.s cdl/tmnt3.cdl tools/snes/apu_build.py tools/snes/brr.py tools/snes/spcasm.py | build/snes
	$(PYTHON) -m tools.snes.apu_build --nes $(rom) --out $@

snes-sound-test: $(rom) cores
	$(PYTHON) -m tools.snes.apu_log stage2 --frames 6000
	$(PYTHON) -m tools.snes.apu_test --solo
