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
python3 tools/rename.py sub_1E818A NEW_NAME                 # one symbol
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

## Conventions

ca65 symbols are case-sensitive; use these forms consistently.

| kind | style | examples |
|---|---|---|
| routine (called, or dispatched from a table) | `snake_case`, verb first | `push_bank_pair`, `play_dmc_sample` |
| predicate routine (returns a flag in carry or A) | `is_` / `has_` / `check_` | `is_object_on_screen` |
| jump target inside a routine | keep `loc_XXXXXX`, or a cheap local `@name` | `@loop`, `@done` |
| jump table (code pointers) | `tbl_` + what it dispatches | `tbl_irq_handlers` |
| table of data pointers | `ptrs_` + what they point to | `ptrs_stage_palettes` |
| other data | plain noun phrase, plural for arrays | `dmc_samples` |
| RAM variable | `snake_case` noun, no prefix; `p1_` / `p2_` for per-player copies | `bank_stack_depth`, `frame_counter` |
| constant, structure field offset | `UPPER_CASE` | `OBJ_STATE` |
| hardware register | as in `src/nes.inc` | `PPUCTRL`, `MMC3_BANK_SELECT` |

(The example names are illustrations, not names in the source yet.)

- **Placeholders.** `sub_`, `loc_`, `tbl_`, `data_`, `dpcm_` + six hex
  digits (bank, address) and `zp_XX` / `ram_XXXX` (RAM) mean "not named
  yet". Don't create new names in those forms.
- **References are labels** (milestone 3): never write a ROM address as a
  number. Pointers in code are `#<label` / `#>label`, pointers in data
  `.addr`.
- **Zero-page scratch.** `$00-$0F` are temporaries used by many routines with
  different meanings: leave them as `zp_XX` (or name them generically) rather
  than after their meaning in one routine.
- **English**, everywhere: names, comments, commit messages.
