# Contributing: naming

Milestone 2 gives every routine, table and variable a real name. The work
will be spread over several people at once, so it follows the same
conventions as the Contra III disassembly.

## The rule

**A wrong name is worse than a number.** Name something only when the code
(or the game running in the emulator) shows what it is, and write down how
you know in a comment next to the definition. If you only have a guess, keep
the generated name and add a comment saying "probably ...".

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
