# Progress

**Milestone 1 (a matching build from a real disassembly) is done:** `make`
builds the cartridge byte for byte from `src/` and `assets/`. Every PRG bank
is a generated source file; every reference the analysis could resolve is a
label.

It has been checked against the emulator's code/data log
(`cdl/tmnt3.cdl`): every byte the game executed in the traces is decoded as
code, and nothing decoded as code was only read as data.

**Milestone 2 (names) has started.** `src/` is now hand-maintained
source (see [The disassembler](disassembler.md#after-milestone-1-src-is-source)),
renamed with `tools/rename.py`.

What is left:

- longer traces (whole stages, every boss, the ending) to confirm the code
  the static analysis found but the traces never ran, and to find code only
  reached through data;
- real names (milestone 2; see [Related disassemblies](references.md) for
  candidates) and the remaining number operands and pointers in data
  (milestone 3).

The rest of this page is `docs/disasm_report.md`, as the generator wrote it.

---

{{#include ../../docs/disasm_report.md:3:}}
