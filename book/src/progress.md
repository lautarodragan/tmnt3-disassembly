# Progress

**Milestone 1 (a matching build from a real disassembly) is done:** `make`
builds the cartridge byte for byte from `src/` and `assets/`. Every PRG bank
is a generated source file; every reference the analysis could resolve is a
label.

What is left before milestone 2:

- the emulator's code/data log (CDL), to find the code the static analysis
  can't reach (most of the rest is reached only through data: object and
  stage scripts, pointers loaded from tables) and to confirm what it found;
- then real names (milestone 2) and the remaining number operands and data
  pointers (milestone 3).

The rest of this page is `docs/disasm_report.md`, as the generator wrote it.

---

{{#include ../../docs/disasm_report.md:3:}}
