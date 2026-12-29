# Contributing: naming

Milestone 2 gives every routine, table and variable a real name. The work
will be spread over several people at once, so it follows the same
conventions as the Contra III disassembly.

## The rule

**A wrong name is worse than a number.** Name something only when the code
(or the game running in the emulator) shows what it is, and write down how
you know in a comment next to the definition. If you only have a guess, keep
the generated name and add a comment saying "probably ...".

## `src/` is source now

Up to milestone 1 `src/` was the output of `tools/disasm.py`. Since
milestone 2 it is maintained by hand and never regenerated in place (see
[The disassembler](disassembler.md#after-milestone-1-src-is-source)): edit
it directly, and rename with the tool below so that every use changes at
once.

## Renaming: `tools/rename.py`

```sh
python3 tools/rename.py tick_mode_timer NEW_NAME                 # one symbol
python3 tools/rename.py OLD1 NEW1 OLD2 NEW2                 # several
python3 tools/rename.py --map names.txt                     # a batch: "OLD NEW" per line, # comments
python3 tools/rename.py -n --map names.txt                  # dry run: show the files it would change
python3 tools/rename.py --scope ROUTINE @old @new           # a cheap local label, inside one scope
python3 tools/rename.py --array obj_x '$0478' 30           # fold an array's placeholders into obj_x+N
```

It replaces whole words (a name inside a path such as `src/bank_1F.asm` is
left alone) in every file of `src/`, comments included, and in the code
spans and code blocks of the book, `docs/` and `README.md` (not their
prose). Names that could be English words (no `_`, no digit) are not
renamed in comments. It refuses, writing nothing, when the old name isn't
defined in `src/`, when the new name is already used somewhere (a
collision), is not a valid ca65 identifier, or is a mnemonic or a register
name. A batch is checked as a whole and applied all at once. The files the
tools write (`tools/disasm_hints.json`, `docs/disasm_report.md`,
`docs/lag-report.md`) are not changed.

`--array NAME ADDR LEN` is for arrays and the fields of the object slots
(structures of arrays): every placeholder in the range (`ram_047A`,
`ram_0480` ...) becomes `NAME+offset` (`obj_x+2`, `obj_x+8`), and
`src/ram.inc` keeps one line, `NAME = $ADDR`. It refuses a range that holds
a name already.

Rename a placeholder rather than defining a second name for the same thing,
so that every use changes with it. After a rename: `make` (the ROM must
still match) and `make book-check`. When you rebase over someone else's
renames, rerun both: a line you added may still use an old name.

## Jump targets: `tools/localize.py`

A `loc_XXXXXX` that is only a branch target inside its routine can become a
cheap local label (`@loop`, `@next_enemy` …), visible only between two
normal labels. `tools/localize.py` (ported from the Contra III disassembly)
finds which ones can, names the obvious patterns itself and takes a map for
the rest:

```sh
python3 tools/localize.py analyze src/bank_0E.asm --list    # what can be converted, and why not
python3 tools/localize.py suggest src/bank_0E.asm > map.txt # the automatic names, to edit
python3 tools/localize.py apply src/bank_0E.asm --map map.txt --auto   # convert (-n: dry run)
```

The automatic names only state what the code shows: `@return` (an `rts`),
`@return_clc` / `@return_sec`, `@loop` (a backward branch target), `@done`
(the exit after a loop), `@next` (the "continue" point). Give the others a
name in the map when the code says what they are (`@abs_dx`: A holds |ΔX|
there; `@enemy_loop`), or leave them. A `loc_` that another routine jumps
to stays a normal label: name it like a routine (`bg_collision_lookup`) or
keep the number. The map may hold normal renames too (`loc_1E87E6
bg_collision_lookup`). Then `make` and `make book-check`.

## Conventions

ca65 symbols are case-sensitive; use these forms consistently.

| kind | style | examples |
|---|---|---|
| routine (called, or dispatched from a table) | `snake_case`, verb first | `push_bank_pair`, `update_enemies`, `draw_metasprite` |
| predicate routine (returns a flag in carry or A) | `is_` / `has_` / `check_` | `is_object_on_screen` |
| interrupt entry | `_handler` | `nmi_handler`, `reset_handler` |
| jump target inside a routine | keep `loc_XXXXXX`, or a cheap local `@name` | `@loop`, `@done` |
| jump table (code pointers) | `tbl_` + what it dispatches | `tbl_irq_handlers`, `tbl_play_states` |
| table of data pointers | `ptrs_` + what they point to | `ptrs_spawn_lists` |
| other data | plain noun phrase, plural for arrays | `dmc_samples` |
| RAM variable | `snake_case` noun, no prefix; `p1_` / `p2_` for per-player copies | `bank_stack_depth`, `frame_counter`, `p1_lives` |
| object field (an array of slots) | class prefix + noun: `obj_` (all 30 slots), `player_`, `enemy_`, `aux_` | `obj_x`, `player_hp`, `enemy_state` |
| constant, slot number, structure size | `UPPER_CASE` | `OBJ_SLOTS`, `SLOT_ENEMIES` |
| hardware register | as in `src/nes.inc` | `PPUCTRL`, `MMC3_BANK_SELECT` |

(`is_object_on_screen` is an illustration, not a name in the source yet;
the others are real.)

More rules:

- **Placeholders.** `sub_`, `loc_`, `tbl_`, `ptrs_`, `data_`, `dpcm_` + six
  hex digits (bank, address) and `zp_XX` / `ram_XXXX` (RAM, see
  [RAM map](ram-map.md)) mean "not named yet". Don't create new names in
  those forms.
- **Evidence.** Next to each name you give, a comment says how you know:
  the routine that shows it (`dispatched by tbl_play_states`), or the
  emulator experiment (`grows during a jump while obj_y stays`). The CDL
  comments (`; CDL: read by ...`, `; (not executed in the CDL traces)`) are
  evidence too; keep them. They come from the trace the generator used at
  milestone 1 (`docs/disasm_report.md`): code a later trace runs may still
  say "not executed".
- **Arrays and structure fields.** One name per array, at its first byte;
  the other bytes are `name+N` (`tools/rename.py --array`). The object
  slots are a structure of arrays (see [Objects](objects.md)): `lda
  obj_x+2,x` with X an enemy index is that enemy's X. Check what X (or Y)
  holds at the instruction before reading an operand as a field: an enemy
  index (0-7, offset `+2` in the `obj_` arrays), an aux index (0-5, `+10`),
  a player (0-1) or a slot (0-29).
- **Per-player variables.** Arrays of two (the `player_` fields) are
  indexed by the player; separate variables get `p1_` / `p2_`
  (`p1_lives`, `p2_lives`).
- **References are labels** (milestone 3): never write a ROM address as a
  number. Pointers in code are `#<label` / `#>label`, pointers in data
  `.addr`, bank numbers `BANK_NUMBER(label)` / `PAIR_NUMBER(label)`. A
  value checked to be a number where `tools/shift.py scan --list` suspects a
  pointer gets `[num]` in its comment; a block that the code reads on into
  from the block before gets a `LAYOUT:` comment by its label (see
  [Shiftability](shiftability.md)); `make shift-scan` must stay clean.
- **Zero-page scratch.** `$00-$0F` (and `$10-$1F`, which most routines use
  as locals too) are temporaries used by many routines with different
  meanings: leave them as `zp_XX` (or name them generically) rather than
  after their meaning in one routine.
- **English**, everywhere: names, comments, commit messages.

## Far-call veneers: `tools/veneers.py`

The fixed banks hold many three-line routines that map a bank pair, call
one routine there and map the previous pair back (book: The cartridge). Such
a veneer is named `far_` + its target; a routine that maps a pair and jumps
(`jsr map_bank_pair_08` / `jmp target`: the play states, the title steps) is
`far_jmp_` + its target. `tools/veneers.py` lists the veneers
that still have a placeholder name and whose target is named, as a rename
map:

```sh
python3 tools/veneers.py > m.txt && python3 tools/rename.py --map m.txt
python3 tools/veneers.py --all      # every veneer and its target
```

## Labels in data: `tools/label_data.py`

Data is still mostly rows of `.byte`. `tools/label_data.py` (it builds a
debug version of the ROM to know the address of every line) splits a row to
put a label on a byte, and turns pointer bytes into `.addr` lines:

```sh
python3 tools/label_data.py label 16 0xA001 map_screens_area3 "comment"
python3 tools/label_data.py words 1E 8F99 17 --per-line 1      # targets must have labels
python3 tools/label_data.py words 18 0xA001 48 --base map_screens_area0 --per-line 12
python3 tools/label_data.py --map edits.txt                    # a batch
```

`tobytes BANK START END` turns instructions back into `.byte` rows (data that
the generator decoded as code) and drops the false `sub_`/`loc_` labels
there that nothing refers to.

## Checking a change

```sh
make                  # the ROM must still match tmnt3.sha1
make book-check       # every name the book mentions must exist
make emu-test         # when code or data moves (needs make cores)
```

A rename that keeps `make` matching changes nothing in the ROM. When you
rename something the book names, `tools/rename.py` fixes the code spans in
the book and in `docs/`; check the prose around them still reads right.
Document what you name in [Objects](objects.md) or [RAM map](ram-map.md)
(the named-variables table there is written from the comments of
`src/ram.inc` by `python3 tools/ram_map.py`; `make book-check` fails when
it is stale).
Commit in small steps (one subsystem or one batch of names at a time),
`git fetch && git rebase origin/main` before pushing, and rerun `make`
after the rebase.
