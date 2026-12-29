# Related Konami disassemblies

Two disassemblies of other Konami NES games were read as references (cloned
read-only; no code was copied from them, only compared):

- [AaronBottegal/TMNT2-NES-Reverse-Engineered](https://github.com/AaronBottegal/TMNT2-NES-Reverse-Engineered)
  — *TMNT II: The Arcade Game* (MMC3, 1990), commit `35b7a15`. No licence.
- [ghostdogtm/tmnt_tf_disassembly](https://github.com/ghostdogtm/tmnt_tf_disassembly)
  — *TMNT: Tournament Fighters* (MMC3, 1993; ca65/ld65, byte-identical),
  commit `104876d`. MIT licence for its tools, labels and documentation (its
  LICENSE file); the sound driver's names come from it (book: Sound driver).

`tools/refmatch.py` compares routines by their code (the first instructions
up to the first `rts`/`rti`/`jmp`, at most 8, as mnemonic + addressing mode
+ immediate values; addresses ignored) and lists the signatures of at least
6 instructions that are unique on both sides:

    python3 tools/refmatch.py --ref NAME=path/to/checkout ... [--markdown OUT]

What it found (on the static disassembly of milestone 1):

- **Little code is shared with TMNT II at the instruction level.** The same
  ideas are there (an inline jump-table engine after `jsr`, 16 KB bank pairs
  selected with `lda #bank` / `jsr` / `ldy #$47`, a Konami sound driver), but
  the routines differ in details (TMNT II's jump engine saves Y first, for
  instance), so names don't carry over mechanically. The matches are the
  NMI handler, the joypad reading and the PPU scroll/control setup in the
  fixed bank 31, the mode timer `tick_mode_timer` and the PPU text queue
  `draw_text`; the short ones (`VAL_EQ_ZERO`, `SHIFTED_ONE`, `NE_TWO`,
  `SKIP_UNK`, `TODO`) are tails too generic to mean anything.
- **The sound driver (bank 26) is the one of Tournament Fighters**, a year
  later: its command handlers (`CmdSetDuty`, `CmdSetVibrato`, `CmdCall`,
  `SaveLoopStart`, `ReadJumpTarget`, `EnvelopeControl`, `AddDetune`), and
  its inline jump-table engine `SndJumpTable` = `sound_dispatch_jump_table`, which the hints
  list in `jump_engines`. Tournament Fighters' sound documentation should
  apply to bank 26 almost as is (milestone 2).
- Also shared with Tournament Fighters: reset, the joypad routines, the PPU
  text routine (`DrawText` = `draw_text`), the MMC3 IRQ setup per frame
  (`SetIrqForFrame` at `loc_1FF55D`).

These are **candidates** for names, not names: each must still be checked
in this game (book: Contributing, the evidence rule).

### TMNT II: The Arcade Game (AaronBottegal/TMNT2-NES-Reverse-Engineered)

16 unique matches (of 2916 routines with a signature here, 1685 there).

| here | there | file |
|---|---|---|
| `loc_02A9AB` | VAL_EQ_ZERO | TMNT2.bank11.asm |
| `loc_0CA63B` | X_INDEX_LOOP | TMNT2.bank30.asm |
| `loc_1FF630` | LOOP_PPU_BOGUS_MANUAL_CLOCK | TMNT2.bank31.asm |
| `loc_1FF914` | CTRL_FAIL_NO_NEW_PRESSES | TMNT2.bank31.asm |
| `loc_1FF92A` | LOOP_READ_CTRL | TMNT2.bank31.asm |
| `award_boss_points` | TODO | TMNT2.bank22.asm |
| `exit_place_surfboard` | SHIFTED_ONE | TMNT2.bank10.asm |
| `ending_type_cast_name` | MAP_ARRAYS_UPDATE? | TMNT2.bank16.asm |
| `draw_text` | PREMADE_UPDATE_BUF_QUEUE | TMNT2.bank28.asm |
| `tick_mode_timer` | SUB_40/41_TIMER_RET_FLAG | TMNT2.bank30.asm |
| `edge_to_map_point` | NE_TWO | TMNT2.bank22.asm |
| `nmi_handler` | NMI_HANDLER | TMNT2.bank31.asm |
| `set_scroll` | SET_PPU_ADDR/SCROLL/CTRL | TMNT2.bank31.asm |
| `read_joypads` | CTRL_READ_SAFE | TMNT2.bank31.asm |
| `update_pad_buttons` | CTRL_X_PROCESS | TMNT2.bank31.asm |
| `next_camera_event` | SKIP_UNK | TMNT2.bank06.asm |

### TMNT: Tournament Fighters (ghostdogtm/tmnt_tf_disassembly)

21 unique matches (of 2916 routines with a signature here, 661 there).

| here | there | file |
|---|---|---|
| `loc_1AA805` | SetStateStep0 | 03_hit_check.asm |
| `loc_1E84CE` | FarSetFighterPose | 0F_banking.asm |
| `loc_1FF55D` | SetIrqForFrame | 0F_irq_mmc3.asm |
| `loc_1FF914` | ClearJoyPressed | 0F_core.asm |
| `setup_area` | HighlightOptionRow | 0C_option.asm |
| `draw_text` | DrawText | 08_ppu_text.asm |
| `envelope_control` | EnvelopeControl | 00_sound_frame.asm |
| `transpose_down` | TempSubMasked | 00_sound_music.asm |
| `apply_detune` | AddDetune | 00_sound_music.asm |
| `cmd_set_duty` | CmdSetDuty | 00_sound_music.asm |
| `cmd_set_vibrato` | CmdSetVibrato | 00_sound_music.asm |
| `cmd_set_tempo_divider` | CmdEStep9 | 00_sound_music.asm |
| `save_loop_start` | SaveLoopStart | 00_sound_stream.asm |
| `cmd_call` | CmdCall | 00_sound_stream.asm |
| `read_jump_target` | ReadJumpTarget | 00_sound_stream.asm |
| `sound_dispatch_jump_table` | SndJumpTable | 00_sound_start.asm |
| `tick_mode_timer` | CountModeTimer | 0F_game_modes.asm |
| `reset_handler` | Reset | 0F_core.asm |
| `set_scroll` | SetScrollAndCtrl | 0F_core.asm |
| `read_joypads` | ReadJoypads | 0F_core.asm |
| `update_pad_buttons` | UpdateJoypadState | 0F_core.asm |
