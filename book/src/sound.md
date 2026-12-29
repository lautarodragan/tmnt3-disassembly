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
matched code uses is named. The rest of the driver (`update_channel`,
the stream parsers, the commands, the register writers; 0.54 with
Tournament Fighters' UpdateChannel, where the two differ most) was named by
reading it; its comments say what each part does.

## Sound data

All of it is labelled: `ptrs_sounds` / `ptrs_sounds_80` point to one
header per effect (`sfx_01` … `sfx_94`, bank 26), `ptr_songs` to the song
headers (`song_headers` for `$95`, then `song_96` … `song_B2`), and every
stream they point to has a label named after the sound and its channel:
`sfx_31_noise`, `song_A4_tri` (channels `sq1`, `sq2`, `tri`, `drums`,
`sfxsq` = the effect channel on square 1, `noise`). Effects are in bank 27
(`$1B`); songs in the banks of the table above. Envelopes: `ptrs_envelopes`.

### Headers

An effect header is one 3-byte entry per stream: a byte whose high nibble
is the number of entries that follow and whose bits 0-2 are the channel
(0-5), then the stream's address. A song header is four addresses (square
1, square 2, triangle, drums), always on the music channels 0-3.

### Music streams

A stream is a list of commands; a note waits its length, everything else
runs at once (`read_stream`). By byte:

| byte | meaning |
|---|---|
| `$00`-`$CF` | note: high nibble the pitch (`$1` C … `$C` B, `$0` a rest), low nibble the length × base length (0 = 16). Drums: the high nibble picks a sound from `drum_sounds` (noise effects `$01`-`$03`, `$0B`, the DPCM samples) |
| `$D0`-`$DE` | attenuation (subtracted from the volume, `sound_attenuation`); triangle: the last note again an octave up, the low nibble its length |
| `$DF` | switch to the effect format below (not on drums) |
| `$E0` len vol env rel | base length; squares: duty << 4 \| volume, envelope id (bit 7: linear decay: frames per step in bits 4-6, steps in the low nibble), release; triangle: `$E0` len rel; drums: `$E0` len |
| `$E1` n | base length |
| `$E2` n | duty: 0 clears `sound_duty_flags`; n with a low nibble: `sound_duty_flags` = n; else `sound_duty` = n (`cmd_set_duty`) |
| `$E3` n | squares: lowest volume (high nibble) and volume (low); triangle: release |
| `$E4` n | envelope id |
| `$E5` n | release: cut the note after n/16 of its length; triangle n ≥ `$10`: linear counter n − `$10` |
| `$E6` n | fade-in at each note: starting volume (high nibble), frames per step (low) |
| `$E7` 0 / `$E7` a b | vibrato off / on: pitch envelope a − `$50`, b: delay (high nibble, × base length) and depth (low) |
| `$E8` n | transpose by n notes (bit 7: down) |
| `$E9` n | detune: subtracted from the period (bit 7: added) |
| `$EA` n | echo (`sound_echo_flags` = n \| `$90`; 0 off) |
| `$EB` / `$EC` step b len | pitch slide over each note: step per move, b = frames per move (high nibble) and mode (low), len; step 0 = off |
| `$ED`-`$EF` n | tempo divider: the music skips every n-th frame |
| `$F0`-`$FA` | octave |
| `$FB` / `$FC` | loop start (two levels) |
| `$FD` addr | call (one level; `$FF` returns) |
| `$FE` n | back to the loop start until it ran n times |
| `$FE $FF` addr | go to addr (how songs loop) |
| `$FF` | return from a call, else the channel stops (`tbl_channel_end`) |

The numbering differs from Tournament Fighters' (its lengths are `$D0`-`$DD`
and its commands start at `$E6`), but most commands have a counterpart there.

### Effect streams

Effects (and a music stream after `$DF`) use a format that gives the period
of each note directly (`read_sfx_stream_at_y`):

| byte | meaning |
|---|---|
| `$01`-`$0F` | base length, then the channel's setup: squares a volume/duty byte and a sweep byte, triangle the linear counter, noise nothing |
| `$00` | a rest of one base length |
| `$E8`-`$EF` | commands (`tbl_sfx_commands`; not on noise): `$E8` n base length, `$E9` n duty, `$EA` n sweep, `$EB` n detune, `$EC` hold the period and move it by the detune (the notes then have no period byte), `$ED` n attenuation, `$EE`/`$EF` back to the music format |
| `$FB`-`$FF` | as in music |
| other | a note of one base length: squares and triangle volume << 4 \| period high, then the period's low byte; noise volume << 4 \| noise period (a `$10` before it: the next byte is the note; `$20` toggles the noise mode) |

### Checked

`tools/sound_check.py` walks every stream from its label with these rules
(following calls, gotos and loops): it reaches 31 179 bytes in banks 15
and 26-29. Every byte the driver read from those banks in the
emulator traces (18 478, from `cdl/tmnt3.cdl`) is a command or an argument
of that walk, and no two streams disagree about a byte except twice, on
purpose: the triangle of song `$A0` and the drums of song `$A8` are the
single `$FF` that ends the previous channel's `$FE $FF` goto (an empty
channel for free). What no stream reaches: the free space at the end of
each bank (32 to 81 bytes) and 12 bytes in bank 27 at `$CBDC`, a complete
square-channel effect stream that no header points to (an unused effect;
see [Curiosities](curiosities.md)).

Not checked by ear: what the echo and the slide sound like; the DPCM samples
and drums are named by id.

## Song titles

The OPTION menu's sound test names thirteen songs (`ptrs_sound_test`, see
[Game flow](game-flow.md#the-option-menu)); with `area_music`:

| sound | title | played |
|---|---|---|
| `$95` | LET'S GO TURTLES | area 0 (the beach) |
| `$96` | MOVE OUT | areas 1-2 |
| `$97` | BRIDGE OF DANGER | area 3 |
| `$98` | CITY OF HALF SHELL | area 5 |
| `$99` | CRAZY ATTACK | |
| `$9A` | BAD SOLDIER | |
| `$9B` | DOUBLE TROUBLE | area 6 |
| `$9C` | MECHANICAL WALKIN' | area 8 |
| `$9D` | TURTLE POWER | |
| `$9E` | BREAK DOWN | area 11 |
| `$9F` | THEME OF HALF SHELL | areas 12-13 |
| `$A2` | TATSUJIN | |
| `$A3` | THEME OF KRANG | |

Areas 7 and 14 start sounds `$A0` and `$A5`, which the sound test does not
list; areas 4, 9 and 10 start none (the music goes on).
