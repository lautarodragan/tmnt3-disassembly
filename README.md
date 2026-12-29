# Teenage Mutant Ninja Turtles III: The Manhattan Project (NES, USA) — disassembly

A ca65 disassembly of *TMNT III: The Manhattan Project* (NES, USA) that
rebuilds the original cartridge image byte for byte:

    build/tmnt3.nes  sha1: 30b6afb694ab5045b88f723a1ade44575c33fb69
    (without the 16-byte iNES header: b3228341c41edd6751af37fd3dc83b07899a6d55)

**Status: milestone 1** (a matching build from a real disassembly). Every PRG
bank is a source file `src/bank_XX.asm` produced by the generator
`tools/disasm.py` (recursive descent from the CPU vectors, tracking the MMC3
bank mapping on each code path); every reference it could resolve is a label
(`sub_`/`loc_`/`tbl_`/`data_` + bank + address). What is decoded as code,
what as data and what is still unknown is in
[`docs/disasm_report.md`](docs/disasm_report.md). Nothing is named yet
(milestone 2). The generator also reads the emulator's code/data log
(`cdl/tmnt3.cdl`, from the harness in `tools/emu/`): every byte the game
executed in the traces is decoded as code, nothing decoded as code was only
read as data, and the source marks code the traces never ran and who read
each data block.

**[The book](https://lautarodragan.github.io/tmnt3-disassembly/)** (sources
in [`book/`](book/)) explains the project at length: building, the
cartridge and its mapper, how the disassembler works, and progress.

## Building

Requirements:

- GNU make
- [cc65](https://github.com/cc65/cc65) (`ca65`, `ld65`), tag V2.19 (what CI
  builds); `sudo apt install cc65` on Debian/Ubuntu gives a 2.19 too. To build
  it from source:

  ```
  git clone --depth 1 --branch V2.19 https://github.com/cc65/cc65
  make -C cc65 bin && sudo cp cc65/bin/ca65 cc65/bin/ld65 /usr/local/bin/
  ```

```
make            # builds build/tmnt3.nes and checks both SHA-1s of tmnt3.sha1
make compare    # same
make clean
```

The build does **not** need the original ROM: all code and data are in
`src/` and `assets/`. You only need your own copy of the ROM to rerun the
generator. Never commit a ROM (`*.nes` and `rom/` are ignored).

### Rerunning the generator

```
make disasm BASEROM=path/to/tmnt3.nes        # into build/disasm/, src/ untouched
python3 tools/disasm.py path/to/tmnt3.nes --cdl cdl/tmnt3.cdl --out . --report docs/disasm_report.md
                                              # regenerate src/ and assets/ in place
```

The generator's knowledge that isn't derived automatically (bank homes, the
bank-stack helpers, hinted tables, DMC sample tables) is in
`tools/disasm_hints.json`, so a rerun on the original ROM reproduces the
committed files exactly. With `--cdl cdl/tmnt3.cdl` it also uses the
emulator's code/data log.

## Layout

| path | what |
|---|---|
| `src/main.asm` | the one translation unit: includes everything below |
| `src/header.asm` | the iNES header |
| `src/bank_00.asm` … `src/bank_1F.asm` | the 32 PRG banks (8 KB each), generated |
| `src/chr.asm`, `assets/chr/chr_XX.bin` | the CHR ROM, 32 banks of 8 KB, as binary files for now (to be converted to PNG later) |
| `src/nes.inc` | PPU, APU and MMC3 register names |
| `src/ram.inc` | RAM placeholders (`zp_XX`, `ram_XXXX`), generated |
| `src/tmnt3.cfg` | ld65 layout (each bank at its home window), generated |
| `tools/disasm.py` | the generator; `tools/opcodes6502.py`, `tools/cdl.py` |
| `docs/disasm_report.md` | coverage per bank, jump tables, what is unresolved |

## The cartridge in short

MMC3 (mapper 4), 256 KB PRG ROM + 256 KB CHR ROM, no PRG RAM battery. The game
runs the MMC3 in PRG mode 1: bank 30 is fixed at `$8000`, bank 31 at
`$E000`; `$A000` and `$C000` are switched, mostly as 16 KB pairs (an even
bank at `$A000` with the next odd one at `$C000`). Every bank meant for
`$A000` starts with a byte `$20 + bank number`, which the game reads back at
`$A000` to save and restore the mapping on its bank stack. The sound driver
(bank 26 at `$A000`) maps its music data (banks 27–29) at `$C000`, and the
DMC samples are in the fixed bank 31 at `$E000`–`$E6FF`.
