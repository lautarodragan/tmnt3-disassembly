# Introduction

This book goes with the disassembly of *Teenage Mutant Ninja Turtles III:
The Manhattan Project* (NES, USA; Konami, 1992) in
[lautarodragan/tmnt3-disassembly](https://github.com/lautarodragan/tmnt3-disassembly).

The goal is a source tree that:

1. **builds the original cartridge byte for byte** with ca65/ld65
   (milestone 1, done: `make` checks the SHA-1 of the whole iNES file and of
   the image without its header, see [Building](building.md));
2. has **real names** for its routines, tables and variables, each one with
   the evidence for it (milestone 2, see [Contributing](contributing.md));
3. is **shiftable**: every reference between code and data is a label, so
   code and data can grow or move (milestone 3).

The source is produced by a disassembler written for this game,
`tools/disasm.py` (see [The disassembler](disassembler.md)), which follows
the code from the CPU vectors while keeping track of which banks the MMC3
mapper has mapped on each path. How much of the ROM is decoded as code, as
data, or not at all yet is on the [Progress](progress.md) page.

The ROM is not in the repository and never will be: the build doesn't need
it. You need your own copy only to rerun the generator.

The project follows the conventions of the Contra III: The Alien Wars disassembly by
the same owner.
