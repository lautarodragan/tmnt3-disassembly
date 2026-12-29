# Progress

**Milestone 1 (a matching build from a real disassembly) is done:** `make`
builds the cartridge byte for byte from `src/` and `assets/`. Every PRG bank
is a generated source file; every reference the analysis could resolve is a
label.

It has been checked against the emulator's code/data log
(`cdl/tmnt3.cdl`): every byte the game executed in the traces is decoded as
code, and nothing decoded as code was only read as data.

**Milestone 2 (names) is mostly done.** `src/` is hand-maintained source
(see [The disassembler](disassembler.md#after-milestone-1-src-is-source)),
renamed with `tools/rename.py`. Every name follows the evidence rule
([Contributing](contributing.md)): it says only what the code, a census of
the plays or an emulator test shows, and its comment says which.

Placeholder labels left (`sub_`/`data_`/`tbl_`/`ptrs_` with an address in the
name; `loc_` branch targets counted apart), per bank:

| banks | placeholders | `loc_` | what is left |
|---|---|---|---|
| 0, 1 | 3, 9 | 23, 26 | small data tables of the aux machines and the shared enemy code |
| 2, 3 | 1, 15 | 145, 146 | movement tables of the approach code (`tbl_enemy_move_modes`) |
| 4, 5 | 17, 22 | 174, 166 | boss helpers shared by several bosses, read only through other helpers |
| 6, 7 | 1, 15 | 59, 48 | player tables read by unnamed blocks of the movement code |
| 8, 9 | 0, 0 | 25, 146 | none (cutscenes and area exits: steps named by sequence and step) |
| 10, 11 | 18, 17 | 115, 73 | stage-object data read inside unnamed blocks |
| 12, 13 | 4, 15 | 74, 152 | a few HUD and intro values; tables of the type `$70`-`$7E` handlers |
| 14 | 9 | 46 | collision tables |
| 15-18, 20, 22-25 | 0 | 0 | data banks (graphics, maps, sound) |
| 19 | 18 | 16 | the OPTION menu's helpers |
| 21 | 14 | 52 | scene card and game-over helpers |
| 26 | 2 | 29 | sound engine |
| 30, 31 | 51, 28 | 83, 17 | fixed banks |

Banks 0-25: 178 placeholders (the whole cartridge had 2,711 when the milestone
started) and
1,486 `loc_` labels. RAM: 203 `ram_`/`zp_` placeholders left in
`src/ram.inc`.

Why the rest is left: most remaining data tables are read only by code
that has no name yet (a `loc_` block after another routine's `rts`), so no
reader vouches for what the values are; naming them needs that code read
first. The `loc_` labels are mostly join points inside named routines; they
are not renamed unless a reader needs them. Names of the form
`<reader>_<field>_table` say only who reads a table and where its value is
stored; they can be refined as the readers are understood.

**Milestone 3 (shiftable) is under way:** a build with filler bytes in
every bank (`make shift-test`) plays the same as the normal one through the
attract mode, every stage start and the scripted plays. How references are
written, what the test does and what is still fixed:
[Shiftability](shiftability.md).

What is left:

- longer traces (whole stages, every boss, the ending) to confirm the code
  the static analysis found but the traces never ran, and to find code only
  reached through data;
- real names (milestone 2; see [Related disassemblies](references.md) for
  candidates); pointers in data that only untraced code reads (milestone 3,
  see [Shiftability](shiftability.md#known-fixed-references)).

The rest of this page is `docs/disasm_report.md`, as the generator wrote it.

---

{{#include ../../docs/disasm_report.md:3:}}
