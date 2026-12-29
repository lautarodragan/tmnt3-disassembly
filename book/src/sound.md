# Sound driver

The sound driver is in bank 26 (`$1A`, at `$A000`); its data is there and
in the banks it maps at `$C000` per channel. It is the driver of
*TMNT: Tournament Fighters* (Konami, 1993) in an earlier version: most
routines have the same code, so the names here follow the
[Tournament Fighters disassembly](https://github.com/ghostdogtm/tmnt_tf_disassembly)
(commit `104876d`; its tools, labels and documentation are under the MIT
licence) in this project's style (SoundFrame → `sound_frame`). Each name
taken from it says so in its comment, with how close the code is.

## Entry points

- `play_sound` (bank 31) → `sound_start`, A = sound id; nothing during the
  attract demo.
- `update_sound` (from the NMI) and `update_sound_lagged` (from a lagged
  NMI, unless a `play_sound` was interrupted) → `sound_frame`.

| id | what | from |
|---|---|---|
| `$01-$94` | sound effects | `ptrs_sounds` (`$00-$7F`), `ptrs_sounds_80` (`$80-$94`): a stream header per id |
| `$95-$B2` | songs | the headers at `ptr_songs`, 8 bytes per song (4 channel pointers); the data bank by id: `$95-$9A` bank `$1C`, `$9B-$A1` `$1D`, `$A2-$A8` `$0F`, `$A9-$AE` `$1B`, `$AF-$B2` `$1A` |
| `$B3-$BB` | DPCM samples | `play_sample`, `dmc_samples` (4 bytes each) |
| `$BC-` | fade the music out | `fade_out_music` |

## Channels

Six channels, every per-channel variable an array of 6 indexed by X:
music square 1, square 2, triangle, drums, then an effect channel on
square 1 and one on noise (`sound_channel_regs`). `sound_channel_id` is the
id playing on each (0 idle); an effect takes a channel only when its id is
not lower than the one there. The one thing Tournament Fighters does not
have: `sound_channel_bank`, the bank each channel's data is in, mapped at
`$C000` before the channel is updated (`$1B` for effects, by song for
music; the songs are spread over five banks).

`sound_frame`, once per frame: the pause (`sound_paused_last`), the
fade-out (`update_fade_out`: `fade_out_steps`, `fade_out_speed`,
`fade_out_volume`), the tempo divider (`music_skip_period`,
`music_skip_count`, `music_skip_now`), then each channel with an id.

## What was matched

`tools/refalign.py` compares every routine of bank 26 (from a normal label
to the next one) with every routine of Tournament Fighters' sound files by
their instructions (mnemonic, addressing mode, immediate values; addresses
ignored):

    python3 tools/refalign.py src/bank_1A.asm TF/src/prg/sound/00_sound_{frame,music,stream,start}.asm

Taken as names (ratio of equal instructions in brackets): `sound_frame`
(0.82; it is also the routine the NMI calls), `update_fade_out`,
`init_sweep_and_fade`, `envelope_next`, `envelope_control`,
`cmd_set_duty`, `save_loop_start`, `read_jump_target`,
`sound_dispatch_jump_table` (1.00); `vibrato_next` (0.92),
`vibrato_scale_depth` (0.91), `echo_period_load` (0.90), `scale_by_timer`
(0.95), `start_vibrato` (0.88), `cmd_set_vibrato` (0.88), `cmd_repeat`
(0.86), `echo_store` (0.84), `cmd_set_env` (0.82), `cmd_call` (0.81).
`sound_start`, `play_sample`, `fade_out_music` and `sound_stop_all` are
named by what they do here (they differ from Tournament Fighters':
more ids, banks). The RAM names come from pairing the operands of the
matched routines instruction by instruction (`sound_base_len` …
`sound_return_hi`, `sound_env_*`, `sound_vib_*`, `sound_echo_*`); the
layout in RAM is not the same as Tournament Fighters', so only what the
matched code uses is named. Left: `transpose_down` (TempSubMasked),
`cmd_set_transpose` (CmdEStep8), `square1_busy` (Sq1Busy, 0.80) match too but
their reference names say little; the routines below 0.8 (`update_channel`, the
channel update, 0.54 with UpdateChannel: the drivers differ most there)
need reading.

Stream commands are dispatched by `tbl_sound_commands` from `$E0` (`$E2`
`cmd_set_duty`, `$E4` `cmd_set_env`, `$E7` `cmd_set_vibrato`): the
numbering is not Tournament Fighters' (SC_DUTY is `$E9` there), so its
stream format applies by meaning, not by byte.
