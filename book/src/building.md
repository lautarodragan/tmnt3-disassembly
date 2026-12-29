# Building

## Requirements

- GNU make, Python 3 (only for the tools, not for the build);
- [cc65](https://github.com/cc65/cc65): `ca65` and `ld65`. CI builds tag
  V2.19 from source (`.github/workflows/build.yml`); `apt install cc65` on
  Debian/Ubuntu gives a 2.19 as well. Only the assembler and the linker are
  needed:

```sh
git clone --depth 1 --branch V2.19 https://github.com/cc65/cc65
make -C cc65 bin
sudo cp cc65/bin/ca65 cc65/bin/ld65 /usr/local/bin/
```

## Building and checking

```sh
make            # build/tmnt3.nes, then compare
make compare    # check build/tmnt3.nes against tmnt3.sha1
make clean
```

`tmnt3.sha1` has two lines: the SHA-1 of the whole iNES file
(`30b6afb694ab5045b88f723a1ade44575c33fb69`) and of the same without its
16-byte header (`b3228341c41edd6751af37fd3dc83b07899a6d55`, the hash ROM
databases list for headerless dumps). `make compare` checks both.

The build is one ca65 translation unit, `src/main.asm`, which includes the
header (`src/header.asm`), the 32 PRG bank files `src/bank_00.asm` …
`src/bank_1F.asm` and the CHR ROM (`src/chr.asm`, which includes the 32 files
of `assets/chr/` with `.incbin`). `src/tmnt3.cfg` places each bank at its
home window (see [The cartridge](cartridge.md)) and writes the iNES file in
order: header, PRG, CHR. ld65 also writes `build/tmnt3.map` and
`build/tmnt3.lbl` (every label with its address, usable by emulators).

## Shifted builds

```sh
make shift-scan    # hardcoded ROM references left in the source (must be none)
make shift-build   # build/shift/tmnt3.nes: filler bytes in every bank
make shift-test    # the shifted build against the normal one in the emulator
```

See [Shiftability](shiftability.md). CI runs the scan and a shifted build on
every push (`.github/workflows/build.yml`) and the emulator comparison on
pushes to `main` (`.github/workflows/shift.yml`).

## Rerunning the generator

```sh
make disasm BASEROM=path/to/tmnt3.nes [CDL=cdl/tmnt3.cdl]
diff -r src build/disasm/src
```

writes the generator's output into `build/disasm/` without touching
`src/`. The generator reads `tools/disasm_hints.json`, so the same ROM (and
CDL) always gives the same files.

`src/` is no longer regenerated in place: it was the generator's output
up to milestone 1, and since milestone 2 it is hand-maintained source
(names, comments; see [Contributing](contributing.md)). The generated
tree is still useful to see what a new CDL trace or a better hint would
change: the diff is against the milestone-1 names, so carry such a change
over by hand.
