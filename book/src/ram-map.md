# RAM map

All RAM names are in `src/ram.inc`, one per line, sorted by address, each
with a comment saying what it is and how that is known (the routine that
shows it, or the emulator experiment). Every RAM address the code uses as an
operand has a symbol; most are still placeholders named after their address
(`zp_XX` in the zero page, `ram_XXXX` for `$0100-$07FF`): "not named yet".

## Layout

| range | what |
|---|---|
| `$00-$0F` | scratch shared by many routines (left as `zp_XX`, see [Contributing](contributing.md)) |
| `$10-$FF` | zero-page variables: game state, joypads, scroll, bank stack, IRQ trampoline |
| `$0100-$01FF` | stack |
| `$0200-$02FF` | `oam_buffer`, copied to OAM by sprite DMA in `nmi_handler` |
| `$0300-$037E` | `ppu_queue`, emptied into VRAM by `flush_ppu_queue` |
| `$0380-$03FF` | variables (cleared by `clear_game_ram`) |
| `$0400-$04D1` | object slots: 7 fields × 30 slots (see [Objects](objects.md)) |
| `$04D3-$0528` | player fields: 2 bytes each (`player_`) |
| `$0529-$0690` | enemy fields: 8 bytes each (`enemy_`) |
| `$0691-$074C` | aux object fields: 6 bytes each (`aux_`) |
| `$074D-$07FF` | variables (stage position, spawn list, ...) |

No code uses PRG RAM (`$6000-$7FFF`; see [The cartridge](cartridge.md)).

## Arrays and structure fields

An array has one name, at its first byte: the other bytes are `name+N`
(`obj_x+2`, `bank_stack+1`). `python3 tools/rename.py --array NAME ADDR LEN`
folds the placeholders of a range into that form. The object slots are a
structure of arrays: `lda obj_x+2,x` with X an enemy index (0-7) is that
enemy's X, since enemy *i* is slot *i* + 2 (`SLOT_ENEMIES`).

## Named variables

The table is written by `python3 tools/ram_map.py` from the comments of
`src/ram.inc` (`make book-check` fails when it is out of date).

<!-- ram-map:begin -->
| name | address | meaning |
|---|---|---|
| `game_mode` | `$20` | top-level mode, dispatched by run_game_frame (tbl_game_modes): 2 title, 3 attract demo, 6 game (emulator: tools/emu/game.py) |
| `game_submode` | `$21` | step within game_mode (dispatched by tbl_title_steps in the title mode) |
| `frame_counter` | `$23` | +1 per frame whose game logic ran (inc at the top of run_game_frame) |
| `nmi_busy` | `$24` | set while the NMI's frame work runs; an NMI that finds it set takes the lag path (nmi_handler) |
| `render_off_frames` | `$25` | while > 1, the NMI writes PPUMASK with background and sprites off and counts it down; set to 3 by blank_next_frames |
| `ppu_queue_end` | `$26` | offset of the end of ppu_queue; the NMI writes the 0 terminator there, flush_ppu_queue clears it |
| `demo_active` | `$27` | 1 during the attract demo (setup_demo), 0 in a game (start_new_game): play_sound and check_pause do nothing while it is set |
| `game_type` | `$28` | number of players - 1, copied from title_cursor (init_game_type): 0 1 TURTLE, 1 both 2 TURTLES modes (start_from_title sets title_cursor 2 to 1 and keeps the A/B choice in friendly_fire; emulator); non-zero: update_players runs player 2 too |
| `title_cursor` | `$29` | title menu cursor 0-2 (1 TURTLE, 2 TURTLES A, 2 TURTLES B); Select advances it (update_title_menu); start_from_title turns 2 into 1 when the game starts |
| `sound_call_busy` | `$2A` | 1 while play_sound or stop_all_sounds runs (they map the sound bank): update_sound_lagged then skips the sound frame; update_sound increments it around sound_frame |
| `demo_number` | `$2C` | which of the 8 attract demos comes next: indexes the demo's area (data_1E824A) and p1_turtle (data_1E8252) in setup_demo |
| `game_options` | `$2D` | options of the OPTION menu (update_option_menu; emulator: Right on SCENE adds 1, on DIFFICULTY sets bit 7 and shows EASY, on PLAYERS adds $10 and shows 5, 7): bits 0-3 the starting area, bits 4-5 the lives (data_1E8390), bit 7 easy; apply_game_options reads it |
| `option_code_entered` | `$2E` | 1 once a title code is complete (check_title_codes): update_option_menu then shows the menu of option_menu instead of skipping it; in the menu it is the cursor's row, 1-5 (move_option_cursor: SCENE, DIFFICULTY, PLAYERS, SOUND, EXIT), cleared on leaving |
| `option_menu` | `$2F` | which menu play_state 2 shows (update_option_menu dispatches on it; 0, the OPTION menu, for the code that works in this ROM: check_title_codes); 3 goes to it at once (init_play) |
| `chr_bank_0000` | `$30` | MMC3 R0 (2 KB CHR at $0000), written by the NMI (set_chr_banks) |
| `chr_bank_0800` | `$32` | MMC3 R1 (2 KB CHR at $0800), written by the NMI (set_chr_banks) |
| `chr_banks_1000` | `$0034` | MMC3 R2-R5 (1 KB CHR at $1000/$1400/$1800/$1C00), written by the NMI (set_chr_banks), which also copies them to chr_banks_1000_lag |
| `chr_banks_1000_lag` | `$0038` | the R2-R5 values the last full NMI wrote; a lagged NMI writes these (set_chr_banks_lag) |
| `friendly_fire` | `$3C` | 1 in 2 TURTLES A, 0 otherwise (set from title_cursor, loc_1E8126; emulator): check_object_hits lets a player's attack hit the other player |
| `tamper_vram` | `$3D` | 1 when the text checked by check_tamper_vram is not in the nametable ($226A) or CHR ($0B70) as expected: doubles the damage to the players and halves the players' (hit_player_by_enemy, hit_enemy_by_player) |
| `high_score` | `$3E` | the high score (2 BCD bytes with high_score_lo), kept through the session (cleared at the licence screen; update_high_score) |
| `high_score_lo` | `$3F` | its second byte |
| `play_state` | `$40` | step within game_mode 6, dispatched by tbl_play_states (update_game): 1-13 story and stage setup, $0E playing (update_stage) |
| `play_substate` | `$41` | step within play_state: the play-state routines dispatch on it (update_intro_story, update_turtle_select ...); cleared when play_state advances |
| `players_busy` | `$42` | scratch of the cutscenes: the players a scene step is still moving (bit 7 player 1, bit 0 player 2, from scene_players; each bit cleared as that player arrives); in the turtle select (bank 6) bits 0 / 1 the players still choosing |
| `random_hi` | `$43` | random number, high byte: a 16-bit shift register stirred by the idle loop of reset_handler (ror random_hi / ror random_lo); also bumped with inc by some routines |
| `random_lo` | `$44` | random number, low byte (see random_hi) |
| `game_paused` | `$45` | 1 while the game is paused: Start in a stage toggles it (check_pause); update_game then runs the pause routine of pause_step |
| `pause_step` | `$48` | routine of tbl_pause_steps run while paused (update_game); 0 when the pause starts |
| `mode_timer` | `$004A` | 16-bit countdown of the screens outside the stages (title, demo, story; tick_mode_timer, set_mode_timer) |
| `area_time` | `$53` | TIME of the SCENE CLEAR screen: set when an area starts (set_area_time, area_time_limits: 150 or 200, 0 for the areas that go on with the scene's time), -1 every 256 frames in update_stage, counted into the score on the SCENE CLEAR screen (update_scene_clear; emulator: TIME 018 after area 0) |
| `player_input_new` | `$0054` | 2 bytes, per player: the game's copy of p1_buttons_new / p2_buttons_new (update_pad_buttons), which the player code reads and update_players clears while zp_A4 is set; bit 7 (A) climbs up from a ledge (update_player_hanging), A on pad 2 makes player 2 join (check_player2_join) |
| `player_input` | `$0056` | 2 bytes, per player: the game's copy of p1_buttons / p2_buttons (update_pad_buttons); the movement code clears the Right/Left bits at the screen edges (move_player_airborne) |
| `area` | `$58` | section of the game, 0-14: incremented in bank 21 until $0F, which ends the game (game_mode + 1); selects the spawn list (spawn_stage_objects). Poking 0-7 during the story starts the stage the plays call 1-8 (tools/emu/game.py) |
| `map_bank` | `$59` | bank pair of the area's map data, from its header (load_area_map); the far calls to the map routines push it (far_get_bg_collision ...) |
| `tamper_prg` | `$5C` | 1 when the sum of text_konami_1992 and text_konami_1991 or the bytes of start_from_title do not match (check_tamper_prg, play_state 13): the same effects as tamper_vram |
| `hud_join_step` | `$5E` | the row of a joining player's HUD panel being drawn (draw_join_hud_row): 0-7, 8-15 at the copy, $10 done (update_player_joining waits for it); bit 7 idle |
| `difficulty` | `$60` | 1 on EASY (bit 7 of game_options, apply_game_options), 0 otherwise: when bit 0 is set, init_enemy_type halves the enemies' health; award_enemy_points uses the second half of ptrs_enemy_points when non-zero |
| `bg_chr_anim` | `$62` | background CHR animation of the area (animate_bg_chr: chr_bank_0800 cycles through bg_chr_anim_banks), from setup_area_bg_chr_anim_table by area; bit 7: none (camera event type 5 sets $FF) |
| `bg_pal_anim` | `$65` | the background palette animation of the area part (animate_bg_palettes; 1-10, 0 none), set by a camera event of type 3 |
| `bg_pal_anim_step` | `$66` | its step |
| `bg_pal_anim_delay` | `$67` | frames to its next step |
| `p1_turtle` | `$68` | turtle of player 1: 0 Leonardo, 2 Michelangelo (emulator, start_game's choices); indexes the per-turtle animations (set_player_anim) |
| `p2_turtle` | `$69` | turtle of player 2, $FF (negative) without one (select_place_cursors) |
| `p1_lives` | `$6A` | player 1's lives (the R= counter, 3 at start; $9F for the absent player) |
| `p2_lives` | `$6B` | player 2's lives |
| `p1_score` | `$006C` | player 1's score in BCD, high byte first, in hundreds: $00 $40 is 4000 on the HUD (emulator); add_score adds to it |
| `p2_score` | `$006E` | player 2's score (as p1_score) |
| `hud_redraw` | `$0074` | 2 bytes, per player: parts of the HUD to redraw (update_hud): bit 0 the health bar (pay_special_health, player_fell_off_screen ...), bit 2 the lives, bit 7 the turtle's portrait and name (a new turtle: update_player_select_turtle); hud_redraw_2 gets the same bits |
| `hud_redraw_2` | `$0076` | 2 bytes, per player: a second copy of hud_redraw's bits, which update_hud handles after the first |
| `scroll_mode` | `$78` | directions the camera follows the players in (scroll_camera): 0 right, 1 right and down together (diagonally), 2 right and up together, 3 left and up together, 4 and up each direction freely; set by the camera events (next_camera_event, type 0). Bit 7 locks the scroll: set by a spawn-list entry with the lock flag (bit 3), cleared by update_enemies when no enemy with bit 5 of enemy_flags_4 and no wave is left (and stops the self-scrolling of areas 1 and 10, update_stage_objects); bits 0-6 are also read by the player movement (bank 6, move_player_y_scrolled) |
| `scroll_dx` | `$79` | how far the camera moved right this frame: the player pushing the screen sets 1 (bank 6, loc_06BBDB); subtracted from the X of the objects (sub_1FFDD0, the enemy code) |
| `scroll_dy` | `$7A` | the same vertically |
| `camera_x` | `$007B` | X of the camera in the area's map (16 bits): scroll_x is its low byte, aligned to 8 by load_area_map; get_bg_collision adds it to screen points; stage_pos_x is copied from it |
| `camera_y` | `$007D` | Y of the camera in the map (16 bits; bit 0 of the high byte picks the nametable, load_area_map) |
| `map_screens` | `$0086` | table of screen pointers, index row * (map_width_m1 + 1) + column (map_point_to_block); each screen is 8 x 8 block numbers of 32 x 32 pixels (load_area_map) |
| `map_blocks` | `$0088` | the blocks: 16 tile numbers each, 4 x 4 tiles of 8 x 8 (block_tiles_ptr adds 16 x block number) |
| `map_block_attrs` | `$008A` | attribute-table byte of each block, queued for the PPU at $23C0+ (draw_map_block) |
| `map_tile_collision` | `$008C` | collision code of each tile number, a nibble per tile (even tile: high nibble); get_bg_collision maps it through bg_collision_flags |
| `map_width_m1` | `$8E` | number of screens per row of the map, minus 1 (map_point_to_block multiplies the screen row by it + 1) |
| `hud_draw_step` | `$91` | HUD row that irq_status_bar draws this frame: location x 8 + row (rows 0-3, then 4 the attribute row, which ends it); bit 7: nothing to draw (update_hud_location starts it) |
| `hud_vram_addr` | `$0092` | VRAM address of the HUD (2 bytes), set by set_hud_location from hud_location_vram: irq_status_bar points the PPU there for the bottom of the screen |
| `hud_location` | `$94` | which of the HUD's places (0-3, hud_location_vram) the status bar is at (set_hud_location) |
| `map_flags` | `$95` | from the map header (load_area_map). Bit 7: no collision map; get_bg_collision then answers solid above Y $70 and free below |
| `hud_copy_location` | `$96` | the HUD place irq_status_bar has just drawn, where the flagged parts are redrawn (hud_redraw_2 = $87); $FF none |
| `bg_collision` | `$97` | result of get_bg_collision (bg_collision_flags): bit 7 the point is an obstacle (players: blocked unless they are high enough, move_player_knocked) |
| `bg_height` | `$98` | result of get_bg_collision: signed height of the obstacle at the point ($10, $20 ...; negative: a drop). The players add it to their ground height (obj_z+16) to step up or fall (move_player_knocked) |
| `camera_event_x` | `$0099` | camera X (2 bytes, low first) at which the next camera event of the area happens (check_camera_event, next_camera_event) |
| `boss_attack_damage` | `$A5` | damage of the boss's attack: hit_player_by_enemy uses it instead of enemy_type_damage for an enemy with bit 5 of enemy_flags_3 (a boss); set with the attack by set_boss_attack (Y) |
| `auto_mode` | `$A7` | AUTO MODE, entered by pressing Down at the turtle select (select_check_auto_mode): each lost life brings a random turtle (pick_random_turtle), and the respawn waits are shorter |
| `area_y_max` | `$AE` | the bottom of the walkable band (area_y_maxes: $BE, $A0 in area 2, $90 in area 7) |
| `area_y_min` | `$AF` | the top of the walkable band: the least Y a player or enemy may have (init_area_state, area_y_mins: $40, $5A in area 3) |
| `draw_order` | `$00B0` | slots 0-15 to draw this frame, sorted by obj_y (sort_draw_order); draw_order-1 is read as the previous entry while sorting |
| `sound_stream` | `$00D0` | stream pointer of the channel being read. Tournament Fighters: sndStream |
| `sound_temp` | `$00D2` | scratch of the sound driver. Tournament Fighters: sndTemp |
| `sound_save_x` | `$D4` | sound_start and sound_dispatch_jump_table keep X here. Tournament Fighters: sndSaveX |
| `sound_save_y` | `$D5` | sound_start keeps Y here. Tournament Fighters: sndSaveY |
| `sound_header_ptr` | `$00D6` | header of the sound sound_start is starting. Tournament Fighters: sndHeaderPtr |
| `sound_period` | `$00D8` | period being written. Tournament Fighters: sndPeriod |
| `sound_channel_flags` | `$00DA` | per-channel flags. Tournament Fighters: sndChanFlags (by the matched code) |
| `irq_split_mode` | `$E0` | screen split scheme chosen by set_irq_split_mode (index into irq_first_lines) |
| `irq_split_on` | `$E1` | non-zero: the NMI arms the MMC3 IRQ for the split (start_irq_splits) |
| `irq_first_line` | `$E2` | MMC3 IRQ latch for the first split (from irq_first_lines) |
| `irq_trampoline` | `$00E3` | the IRQ vector points here: $4C (JMP) and the handler's address, from tbl_irq_handlers (install_irq_handler) |
| `irq_count` | `$E6` | IRQ splits taken this frame: cleared by start_irq_splits, incremented by the handlers |
| `irq_handler_chain` | `$E8` | 2 x handler that irq_status_bar installs after its last split (0: none), for modes that run their own split before the HUD (irq_animated_tiles sets $22, irq_fix_scroll_below $1A) |
| `bank_select_copy` | `$E9` | last value written to MMC3_BANK_SELECT, written back by the interrupt handlers that select other registers |
| `mirroring_copy` | `$EA` | last value written to MMC3_MIRRORING (0 vertical, 1 horizontal), rewritten by the NMI |
| `irq_handler_pending` | `$EE` | 2 x handler number to install at the next NMI (0: none); start_irq_splits installs it |
| `bank_stack_depth` | `$F2` | number of entries in bank_stack (push_bank_pair / pop_bank_pair) |
| `bank_stack` | `$00F3` | banks saved by push_bank_pair / push_bank_a000 (the number mapped at $A000), popped by pop_bank_pair / pop_bank_a000 |
| `p1_buttons_new` | `$F8` | player 1's buttons newly pressed this frame (read_joypads); bit 7 A, 6 B, 5 Select, 4 Start, 3 Up, 2 Down, 1 Left, 0 Right |
| `p2_buttons_new` | `$F9` | player 2's buttons newly pressed this frame |
| `p1_buttons` | `$FA` | player 1's buttons held this frame (read_joypads) |
| `p2_buttons` | `$FB` | player 2's buttons held this frame |
| `scroll_y` | `$FC` | PPUSCROLL Y, written by set_scroll |
| `scroll_x` | `$FD` | PPUSCROLL X, written by set_scroll |
| `ppu_mask_copy` | `$FE` | PPUMASK value, written by the NMI |
| `ppu_ctrl_copy` | `$FF` | PPUCTRL value, written by set_scroll and the NMI |
| `sound_base_len` | `$0100` | base length (frames per length unit) of each of the 6 channels. Tournament Fighters: sndBaseLen (by the matched code) |
| `sound_timer` | `$0106` | frames left of each channel's note. Tournament Fighters: sndTimer |
| `sound_channel_id` | `$010C` | sound id playing on each channel (0 idle; SQ1, SQ2, TRI, drums, effect square, effect noise): an effect takes a channel only if its id is not lower (sound_start). Tournament Fighters: sndChanId |
| `sound_channel_bank` | `$0112` | bank of each channel's data, mapped at $C000 (R6) before the channel is updated (sound_frame): $1B for effects, $0F/$1A-$1D for songs by id range (sound_start); not in Tournament Fighters |
| `sound_volume` | `$0118` | current volume (envelope step). Tournament Fighters: sndVolume (by the matched code) |
| `sound_streams_left` | `$011A` |  |
| `sound_channel` | `$011B` | channel being updated (sound_frame). Tournament Fighters: sndChannel |
| `sound_duty` | `$011E` |  |
| `sound_new_id` | `$0120` | id sound_start is starting. Tournament Fighters: sndNewId |
| `sound_reg_offset` | `$0121` | APU register offset of the channel being updated (sound_channel_regs). Tournament Fighters: sndRegOffset |
| `sound_period_hi_out` | `$0123` |  |
| `sound_tri_note` | `$0126` |  |
| `sound_period_lo_out` | `$0128` |  |
| `fade_out_timer` | `$012B` | frames since the last fade step (update_fade_out). Tournament Fighters: fadeOutTimer |
| `sound_detune` | `$012D` |  |
| `fade_out_steps` | `$0130` | fade steps left (update_fade_out; 7 from fade_out_music). Tournament Fighters: fadeOutSteps |
| `sound_vib_flags` | `$0132` | bit 7: vibrato on. Tournament Fighters: sndVibFlags (by the matched code) |
| `sound_attenuation` | `$0137` |  |
| `fade_out_volume` | `$0139` | volume taken off the music channels, +1 per fade step. Tournament Fighters: fadeOutVolume |
| `fade_out_speed` | `$013A` | frames per fade step. Tournament Fighters: fadeOutSpeed |
| `sound_sweep_reg` | `$013C` |  |
| `sound_echo_index` | `$013E` | write index of the channel's echo ring. Tournament Fighters: sndEchoIdx (by the matched code) |
| `sound_octave` | `$0141` |  |
| `sound_transpose` | `$0144` |  |
| `sound_note_period_lo` | `$0147` | period of the current note, before vibrato and detune. Tournament Fighters: sndNotePeriodLo (by the matched code) |
| `sound_note_period_hi` | `$014A` | Tournament Fighters: sndNotePeriodHi (by the matched code) |
| `sound_env_timer` | `$014D` | frames left of the envelope step. Tournament Fighters: sndEnvTimer (by the matched code) |
| `sound_paused_last` | `$014F` | game_paused as of the last frame (sound_frame). Tournament Fighters: sndPausedLast |
| `sound_vib_delay` | `$0150` | frames until the next vibrato step. Tournament Fighters: sndVibDelay (by the matched code) |
| `sound_env_pos` | `$0153` | position in the volume envelope. Tournament Fighters: sndEnvPos (by the matched code) |
| `music_skip_period` | `$0155` | every n-th frame the music skips its update (tempo divider, sound_frame). Tournament Fighters: musicSkipPeriod |
| `sound_vib_index` | `$0156` | index into the vibrato table. Tournament Fighters: sndVibIdx (by the matched code) |
| `sound_env_loop` | `$0159` | envelope loop position. Tournament Fighters: sndEnvLoop (by the matched code) |
| `music_skip_count` | `$015B` | counter for music_skip_period. Tournament Fighters: musicSkipCount |
| `sound_env_repeat` | `$015F` | envelope repeat counter. Tournament Fighters: sndEnvRepeat (by the matched code) |
| `music_skip_now` | `$0161` | 1 on a skipped frame. Tournament Fighters: musicSkipNow |
| `sound_vib_id` | `$0165` | envelope id of the vibrato's pitch steps. Tournament Fighters: sndVibId (by the matched code) |
| `sound_vib_depth` | `$0168` | vibrato depth and delay. Tournament Fighters: sndVibDepth (by the matched code) |
| `sound_vib_offset_lo` | `$016B` | pitch offset of the vibrato. Tournament Fighters: sndVibOffsetLo (by the matched code) |
| `sound_slide_offset_lo` | `$016E` |  |
| `sound_vib_offset_hi` | `$0171` | Tournament Fighters: sndVibOffsetHi (by the matched code) |
| `sound_slide_offset_hi` | `$0174` |  |
| `sound_slide_flags` | `$0177` |  |
| `sound_slide_step` | `$017A` |  |
| `sound_slide_speed` | `$017D` |  |
| `sound_slide_timer` | `$0180` |  |
| `sound_slide_length` | `$0183` |  |
| `sound_slide_count` | `$0186` |  |
| `sound_env_id` | `$0189` | envelope id. Tournament Fighters: sndEnvId (by the matched code) |
| `sound_release` | `$018C` |  |
| `sound_release_timer` | `$018F` |  |
| `sound_decay_steps` | `$0192` |  |
| `sound_fade_in` | `$0194` |  |
| `sound_duty_flags` | `$0196` | Tournament Fighters: sndDutyFlags (by the matched code) |
| `sound_base_volume` | `$0198` |  |
| `sound_min_volume` | `$019A` |  |
| `sound_echo_flags` | `$019C` | Tournament Fighters: sndEchoFlags (by the matched code) |
| `sound_echo_lo` | `$019E` | recent note periods (8 bytes). Tournament Fighters: sndEchoLo (by the matched code) |
| `sound_echo_hi` | `$01A6` | Tournament Fighters: sndEchoHi (by the matched code) |
| `oam_buffer` | `$0200` |  |
| `ppu_queue` | `$0300` | PPU update queue, emptied into VRAM by the NMI (flush_ppu_queue, which documents the entry types 1-5: strings until $FF across or down, counted strings, runs of one byte); a 0 type ends it |
| `sequence_index` | `$0380` | the picture of a sequence being shown: the title's animated intro (update_title_intro: the scene of the intro, tables title_intro_for_far_set_palette_set_table ...) and the ending (update_ending: the cast member, 18, ending_setup_cast_member; then the staff line, ptrs_staff_texts); init_title_menu keeps the music when it is not 0 |
| `bg_tile` | `$03C1` | tile number at the last point get_bg_collision read |
| `bg_collision_code` | `$03C2` | collision code (0-9) at the last point get_bg_collision read |
| `debug_chr_bank` | `$03CA` | the CHR bank number the debug CHR viewer shows (debug_chr_viewer) |
| `debug_menu_choice` | `$03CC` | entry of the debug pause menu (debug_pause_menu): 0 none, 1 F, 2 P, 3 S; cleared by check_pause |
| `fade_mode` | `$03D0` | palette fade running (update_palette_fade, routine of tbl_fade_modes): 1 to black, 2 from black (from palette_buffer's targets), 3 to white; bit 7: with an IRQ split during the fade; 0 when done. Set with fade_delay by the screens (init_play: 2/8, the story's Start: 1/8 ...) |
| `fade_delay` | `$03D1` | frames per step of the fade (fade_mode) |
| `fade_timer` | `$03D2` | frames left before the next fade step |
| `fade_step` | `$03D3` | fade step done, 0-4 (the fade ends after 4) |
| `fade_mask` | `$03D4` | one bit per palette (from bit 7, background first) left out of the fade |
| `backdrop_color` | `$03D5` | the colour every palette starts with (colour 0: build_palettes; $0F black by clear_palettes) |
| `palette_numbers` | `$03D8` | 8 bytes: the palette number of each of the 4 background and 4 sprite palettes (build_palettes reads its colours from palette_colors); set per area (setup_area), per palette set (set_palette_set); sprite palettes 0-1 are the turtles' (p1_turtle, p2_turtle + 7: init_play ...), 3 the enemies' (set_sprite_palette_3) |
| `palette_buffer` | `$03E0` | 32 bytes: the colours for $3F00-$3F1F, built by build_palettes and queued for the NMI by queue_bg_palettes / queue_sprite_palettes |
| `obj_flags` | `$0400` | bit 7: not drawn (and left out of draw_order); bit 6: OR $40 into the tile numbers (draw_metasprite); bit 5: tested by update_enemy_common |
| `obj_sprite` | `$041E` | metasprite number, 0: none. Bits 0-6 index the pointer table chosen by obj_sprite_set, bit 7 the second half (draw_metasprite) |
| `obj_attr` | `$043C` | EORed into each sprite's OAM attributes; bit 6 also mirrors the metasprite horizontally (draw_metasprite). For enemies, set from which side the target player is (face_target_player) |
| `obj_sprite_set` | `$045A` | bits 0-1: which metasprite pointer tables (banks $10-$12) draw_metasprite uses; bit 7: clip sprites near the top differently |
| `obj_x` | `$0478` | X on screen (low byte; enemies' high byte in enemy_x_hi, players' fraction in player_x_frac) |
| `obj_y` | `$0496` | Y of the ground position on screen (the draw order sorts by it); the sprite is drawn at obj_y - obj_z |
| `obj_z` | `$04B4` | height above the ground: grows during a jump while obj_y stays (emulator, player 1 jumping) |
| `player_x_frac` | `$04D3` | fraction of obj_x (players): + player_x_vel_frac each frame (bank 6) |
| `player_y_frac` | `$04D5` | fraction of obj_y (players) |
| `player_z_frac` | `$04D7` | fraction of obj_z (players) |
| `player_x_vel` | `$04D9` | X velocity, integer part (signed): added to obj_x with player_x_vel_frac (bank 6) |
| `player_x_vel_frac` | `$04DB` | X velocity, fraction |
| `player_y_vel` | `$04DD` | Y velocity, integer part (signed) |
| `player_y_vel_frac` | `$04DF` | Y velocity, fraction |
| `player_z_vel` | `$04E1` | Z velocity, integer part: 6.00 at the start of a jump, -0.25 per frame (emulator) |
| `player_z_vel_frac` | `$04E3` | Z velocity, fraction |
| `player_anim_timer` | `$04E5` | frames left of the animation frame (animate_player) |
| `player_anim_frame` | `$04E7` | index of the animation frame (animate_player) |
| `player_action` | `$04E9` | what the player is doing in player_state 0 (update_player_control; emulator, Leonardo in stage 3): bit 0 in a jump (A), bit 1 attacking (B: also with a jump kick, action 3), bit 2 the special (with bits 0-1: 7, enter_special_state) |
| `player_anim` | `$04EB` | animation number (set_player_anim). The turtle's own are $20 + $10 x turtle + n (Leonardo: $20 attack, $23 special, $25 standing, $26 walking, $27 crouching to jump; Michelangelo $40-$47); shared ones below $20 ($04 in the air). Bit 7 set when it ends (emulator). Bits 4-6 and 0-1 index player_attack_damage |
| `player_body_box` | `$04ED` | body box of the player for check_object_hits (bits 0-2 index the hitbox_ranges tables); bit 7: cannot be hit (set after a hit, cleared when player_invuln_timer runs out) |
| `player_damage` | `$04EF` | damage taken this frame, subtracted from player_hp by sub_06A442 (set by hit_player_by_enemy, hit_player_by_aux ...) |
| `player_hp` | `$04F1` | health, $7F full, -6 per hit (emulator) |
| `player_attack_box` | `$04F3` | attack box of the player's current animation frame (sub_07C4F6), bit 7: no attack ($80, $FE, $FF seen while not attacking) |
| `player_attack_x` | `$04F5` | X of the attack box: obj_x + player_attack_dx (update_player) |
| `player_attack_z` | `$04F7` | Z of the attack box: obj_z + player_attack_dz |
| `player_body_z` | `$04F9` | height of the player's body box above obj_z (check_object_hits) |
| `player_attack_depth` | `$04FB` | extent of the attack box in Y (check_player_attack_vs_enemy) |
| `player_hit_kind` | `$04FD` | how the player reacts to the hit: the routine of tbl_06A4DF the hurt state (sub_06A4D9) runs; from enemy_hit_kind or aux_hit_kind; 6 knocked back, $11 hit by the other player |
| `player_invuln_timer` | `$04FF` | frames the player cannot be hit after a hit ($10, $20): update_player_invuln counts it down and then clears bit 7 of player_body_box |
| `player_state` | `$0505` | player state, dispatched by tbl_player_states (bank 7) |
| `player_substate` | `$0507` | step within player_state (dispatched by the tables of the hurt state, tbl_hit_flinch_steps ...) |
| `player_gravity` | `$0509` | subtracted from player_z_vel_frac every frame in the air ($40: -0.25, move_player_knocked) |
| `player_hurt_timer` | `$050B` | frames left of the hurt reaction (hit_flinch_step_6: then end_player_hurt ends it) |
| `player_ledge_side` | `$0511` | which edge the player hangs from (start_player_hanging, from bg_collision): 0 the bottom edge (climbing back moves up: emulator, stage 3), 1 / 2 a side (facing, animation $13 instead of $12) |
| `player_return_z` | `$0513` | the ground height to come back to: the shadow's obj_z when the player grabs a ledge (start_player_hanging); update_player_hanging and update_player_fallen land on it |
| `player_attack` | `$051B` | attack number of the animation (player_anim - $20 when its low nibble is below 5, else $FF; set_player_anim) |
| `player_attack_dx` | `$051D` | X offset of the attack box from the player (data_07CA46, mirrored with the facing) |
| `player_attack_dz` | `$051F` | Z offset of the attack box |
| `player_pit_x` | `$0523` | X where the player fell (start_player_ledge_fall, stepping into a pit at bg_collision $80): update_player_fallen drops the player back in there |
| `player_pit_y` | `$0525` | Y where the player fell (see player_pit_x) |
| `enemy_type` | `$0529` | type: 0 free; 1-$4F handlers from tbl_enemy_types, $50-$6F tbl_enemy_types_50, $70-$7F ptrs_enemy_types_70, $80-$FF tbl_enemy_types_80 (dispatch_enemy); types >= $80 include objects that are not enemies (a type $E9 stays in a slot all through stage 1) |
| `enemy_state` | `$0531` | state: 0 enters with the entrance chosen by start_enemy_entrance; then picks the handler in the type's table (dispatch_enemy) |
| `enemy_x_hi` | `$0539` | high byte of the X position (0 on screen; the enemy is hidden otherwise, update_enemies) |
| `enemy_y_hi` | `$0541` | high byte of the Y position |
| `enemy_z_hi` | `$0549` | high byte of the Z position |
| `enemy_x_frac` | `$0551` | fraction of the X position (+ enemy_x_vel_frac) |
| `enemy_y_frac` | `$0559` | fraction of the Y position |
| `enemy_z_frac` | `$0561` | fraction of the Z position |
| `enemy_x_vel` | `$0569` | X velocity, integer part (signed) |
| `enemy_x_vel_frac` | `$0571` | X velocity, fraction |
| `enemy_y_vel` | `$0579` | Y velocity, integer part |
| `enemy_y_vel_frac` | `$0581` | Y velocity, fraction |
| `enemy_z_vel` | `$0589` | Z velocity, integer part |
| `enemy_z_vel_frac` | `$0591` | Z velocity, fraction |
| `enemy_anim` | `$0599` | animation number (set_enemy_anim): step_enemy_anim reads its frames (metasprite, duration, body height) from the tables indexed by it (the boss tables when bit 5 of enemy_flags_3 is set); 0 not animated (animate_enemies) |
| `enemy_anim_frame` | `$05A1` | index of the next frame of enemy_anim (step_enemy_anim; back to 0 when the animation ends, which sets bit 5 of enemy_flags) |
| `enemy_anim_timer` | `$05A9` | frames left of the current animation frame (animate_enemy counts it down, step_enemy_anim sets it) |
| `enemy_timer` | `$05B1` | decremented every frame by update_enemies, whatever the state |
| `enemy_timer2` | `$05B9` | decremented every frame by update_enemies, whatever the state |
| `enemy_target` | `$05C1` | where the enemy goes around its target player: bits 0-1 its side (1 left, 2 right; 0 or 3 none: counted in player_side_counts), bit 2 the target player (get_target_player, target_counts), bits 3-5 the distance class (set_enemy_target_distance, approach_target_player: data_01D91A), bit 6 placed by sub_1E97DC (re-targeting after ram_0671 frames), bit 7 set by enemy_leave_ground (tested by the hurt handlers, update_enemy_shadow) |
| `enemy_flags` | `$05C9` | bit flags of the enemy: bit 7 flying after a throw (check_thrown_enemy_vs_enemies), bit 6 landed (move_enemy_z, check_enemy_landed), bit 5 the animation has ended (step_enemy_anim), bit 4 hit (take_enemy_damage), bit 3 holding a player (enemy_var_3), bit 2 facing locked (lock_enemy_facing; bits 2-4 stop face_target_player), bits 0-1 from the spawn entry |
| `enemy_flags_2` | `$05D1` | bit flags of the enemy: bits 4-5 a mode (sub_1E9BC7 sets 1, 2 and 3 are tested; mode 2 stops face_target_player and is cleared by unlock_enemy_facing), bit 6 does not land / defeated at once (update_enemies), bit 7 shadow shown (show_enemy_shadow); bits 0-3 the movement mode (set_enemy_move_mode, tbl_enemy_move_modes) |
| `enemy_flags_3` | `$05D9` | bit flags of the enemy: bits 0-1 from the spawn entry or group, bits 2-4 the speed class (set_enemy_speed_class, set_enemy_velocity_to_point), bit 5 a boss (update_boss, boss_attack_damage), bits 6-7 which player its attack hit (hit_player_by_enemy) |
| `enemy_flags_4` | `$05E1` | bit flags of the enemy: bit 0 cleared by a player's hit, set by a thrown enemy's; bit 3 from the spawn entry; bit 5 must be beaten before the lock of the spawn list opens (scroll_mode); bit 6 set for spawn-list enemies (not counted in wave_enemy_count) |
| `enemy_hit_kind` | `$05E9` | the player_hit_kind the enemy's attack causes (hit_player_by_enemy) |
| `enemy_var_1` | `$05F1` | per-enemy variable whose use depends on the handler: for most, the fraction of the gravity apply_enemy_z_velocity subtracts (set_enemy_jump, set_enemy_leap); counters in others (bank 10); the story uses it for its pictures' frames |
| `enemy_var_2` | `$05F9` | per-enemy variable as enemy_var_1: mostly the integer part of the gravity |
| `enemy_var_3` | `$0601` | per-enemy variable whose use depends on the handler: the player a brawler holds (brawler_grab), the charges left of Groundchuck (boss 2), a countdown ... |
| `enemy_body_box` | `$0609` | body box of the enemy for check_object_hits (index bits of the hitbox_ranges tables); bit 7: cannot be hit ($FF when the slot is set up, bank 0) |
| `enemy_body_z` | `$0611` | height of the enemy's body box above obj_z |
| `enemy_hit` | `$0619` | damage taken this frame (low bits) and the player who dealt it (bit 7), set by hit_enemy_by_player and check_thrown_enemy_vs_enemies |
| `enemy_hp` | `$0621` | health: set per type when the enemy is set up (init_enemy_type, tables by type range, halved when bit 0 of difficulty is set); take_enemy_damage subtracts the damage of enemy_hit and at 0 makes it type 4 (defeated) |
| `enemy_invuln_timer` | `$0629` | non-zero: the enemy cannot be hit (hit_enemy_by_player); counted down every frame by update_enemies |
| `enemy_attack_box` | `$0631` | attack box of the enemy, bit 7: none |
| `enemy_attack_x` | `$0639` | X of the enemy's attack box |
| `enemy_attack_depth` | `$0641` | extent in Y of the enemy's attack box (centred on obj_y) |
| `enemy_attack_z` | `$0649` | Z of the enemy's attack box |
| `enemy_resume_type` | `$0651` | the type resume_enemy gives the enemy back (with enemy_resume_state and enemy_resume_anim), e.g. after its hurt reaction (tbl_enemy_hurt); set from a table by set_enemy_resume. award_enemy_points finds the points by its range |
| `enemy_resume_state` | `$0659` | the state resume_enemy gives back with enemy_resume_type. When the enemy is defeated, take_enemy_damage puts the killing attack here (player_attack, 5 for a thrown enemy) for award_enemy_points |
| `enemy_resume_anim` | `$0661` | the animation resume_enemy starts with enemy_resume_type (set_enemy_anim_timed, 8 frames) |
| `enemy_delay` | `$0689` | frames before a spawned enemy starts acting while scroll_mode bit 7 is set (update_enemies; set from the slot number at spawning, update_spawn_wave); for a boss, the blink after a hit (update_boss_flash: bit 0 of obj_attr follows it) |
| `aux_type` | `$0691` | type of the object in slot 10+x, 0: free; handlers per type and aux_state from ptrs_aux_types (dispatch_aux). Seen: enemies' shots and thrown or rolling hazards |
| `aux_state` | `$0697` | state, index into the type's handler table |
| `aux_owner` | `$069D` | the enemy that made the aux object (spawn_aux_from_enemy); set_aux_ground_from_owner takes its obj_z |
| `aux_x_frac` | `$06A3` | fraction of obj_x (aux objects): + aux_x_vel_frac in move_aux_x |
| `scene_vars` | `$06A3` | the code of the screens between stages (banks 6, 8, 9, 13, 15: turtle select, story, stage transitions, scene clear) uses $06A3-$06EA as its own variables; no aux objects exist then (those banks never read aux_type) |
| `aux_y_frac` | `$06A9` | fraction of obj_y (move_aux_y) |
| `aux_z_frac` | `$06AF` | fraction of obj_z (apply_aux_z_velocity) |
| `aux_x_hi` | `$06B5` | high byte of the X position (non-zero with aux_y_hi or aux_z_hi: hidden, update_aux_objects) |
| `aux_y_hi` | `$06BB` | high byte of the Y position |
| `aux_z_hi` | `$06C1` | high byte of the Z position |
| `aux_x_vel_frac` | `$06C7` | X velocity, fraction (move_aux_x; set_aux_velocity, set_aux_x_velocity: negated when the object faces left) |
| `aux_x_vel` | `$06CD` | X velocity, integer part (signed) |
| `aux_y_vel_frac` | `$06D3` | Y velocity, fraction (move_aux_y) |
| `aux_y_vel` | `$06D9` | Y velocity, integer part (signed) |
| `aux_z_vel_frac` | `$06DF` | Z velocity, fraction: aux_gravity is subtracted from it every frame (apply_aux_z_velocity) |
| `aux_z_vel` | `$06E5` | Z velocity, integer part (signed) |
| `aux_anim` | `$06EB` | animation number of the aux object (set_aux_anim); step_aux_anim reads its frames (metasprite, duration) from the frame lists it indexes |
| `aux_anim_frame` | `$06F1` | index of the next frame of aux_anim (step_aux_anim; 0 again when it ends, which sets bit 5 of ram_06FD) |
| `aux_anim_timer` | `$06F7` | frames left of the current frame of aux_anim (animate_aux) |
| `aux_move_flags` | `$06FD` | bits 0-4: the movement routine of tbl_aux_movements (move_aux); bit 5 set when aux_anim wraps; bit 6 landed on aux_ground_z (move_aux_z, check_aux_landed); bit 7 falls (set with aux_ground_z) |
| `aux_hit_kind` | `$0709` | the player_hit_kind the aux object causes |
| `aux_gravity_frac` | `$070F` | subtracted from aux_z_vel every frame (apply_aux_z_velocity), fraction |
| `aux_gravity` | `$0715` | gravity, integer part (see aux_gravity_frac) |
| `aux_x_accel` | `$071B` | added to aux_x_vel every frame by aux_move_xyz_accel (signed) |
| `aux_hit_box` | `$0721` | hit box of the aux object (check_object_hits): bits 0-4 the index into the hitbox_ranges tables, bit 6 can be deflected by an attack, bit 7 none |
| `aux_hits` | `$0727` | incremented when the aux object hits a player (hit_player_by_aux); $80 when an attack deflected it |
| `aux_ground_z` | `$072D` | height where a falling aux object lands (move_aux_z: then bit 6 of aux_move_flags); 0 or the owner's obj_z (set_aux_ground_from_owner) |
| `hit_spark_timer` | `$0757` | frames left of the hit spark of player x (slot 28 + x, metasprite $4E): set to 6 by hit_enemy_by_player, counted down by update_hit_sparks |
| `stage_pos_x` | `$0761` | how far the stage has scrolled horizontally (16 bits), compared with the spawn list by spawn_stage_objects; copied from zp_7B/zp_7C, or +1 per frame in area 1 (the surfing stage scrolls by itself) |
| `stage_pos_y` | `$0763` | the same vertically (16 bits; area $0A scrolls it by itself); copied from zp_7D/zp_7E |
| `spawn_wave_active` | `$0765` | 1 from a spawn-list entry with bit 5 (a wave or a boss) until the wave's $FF (update_spawn_wave); while set, update_enemies keeps bit 7 of scroll_mode |
| `spawn_index` | `$0766` | index of the next entry of the area's spawn list (spawn_stage_objects): grows as the stage advances |
| `spawn_pos` | `$0767` | X, Y, Z where the group's enemies appear (update_spawn_wave), read by start_enemy_entrance |
| `spawn_wave_index` | `$076A` | offset of the next group in the wave (update_spawn_wave) |
| `spawn_group_type` | `$076B` | enemy_type of the current group |
| `spawn_group_count` | `$076D` | enemies of the current group left to spawn (bits 0-2 of the group's second byte) |
| `spawn_group_entrance` | `$076E` | entrance of the group's enemies (bits 3-7 of its second byte), read by start_enemy_entrance |
| `wave_enemy_count` | `$076F` | enemies alive that count for the waves: +1 for each enemy set up, -1 when one is removed (free_enemy_slot) or comes from a single spawn-list entry |
| `spawn_wave` | `$0770` | wave number of the running wave (index into ptrs_spawn_waves, ptrs_spawn_waves_80 for $80 and up), from the spawn-list entry |
| `spawn_group_flags` | `$0771` | last byte of the group: bits 0-1 go to enemy_flags_3, bit 2 to bit 3 of enemy_flags_4, bit 3: no entry delay (enemy_delay) |
| `target_counts` | `$0773` | enemies that have each player as their target (bit 2 of enemy_target): low nibble player 1, high nibble player 2; sub_1E9796 clears a player's, remove_enemy takes one off |
| `player_side_counts` | `$0774` | 2 bytes, per player: the enemies placed at its sides by bits 0-1 of enemy_target (1: high nibble, 2: low nibble); approach_target_player sends an enemy to its side; remove_enemy takes one off |
| `spawn_wave_next_now` | `$0781` | non-zero: update_spawn_wave reads the next group without waiting for the current one to be beaten (a $FE after the group; 1 when a wave starts) |
| `palette_request` | `$0782` | 1: update_enemies loads the sprite palettes (load_sprite_palettes) once ppu_queue has room (set_sprite_palette_3) |
| `spawn_count` | `$0785` | how many enemies a spawning stage object has left to make (pod_spawner, creature_spawner, hopper_spawner, hover_spawner ...) |
| `boss_number` | `$0788` | boss of the area, from its spawn-list entry (1-12; area 0 has boss 1): the boss is enemy slot 7 with bit 5 of enemy_flags_3, run by update_boss; init_enemy_type then reads the boss health tables |
| `sprite_wave_y` | `$078D` | subtracted from every object's obj_z when drawing; only set in area 1 (from update_enemies_sprite_wave_y_table by frame_counter): the surfing stage's waves |
| `boss_intro_timer` | `$07A9` | counted down by update_boss before the boss acts; at a per-boss value it plays the boss's sound (boss_intro_sounds) |
| `continues_left` | `$07B0` | continues left (3 at start, or the OPTION menu's CONTINUE setting; draw_continues_left) |
| `scene_players` | `$07B6` | the players in a cutscene: bit 7 player 1, bit 0 player 2 (the scenes of banks 8 / 9) |
| `sound_ptr_lo` | `$07C0` | stream position of each channel. Tournament Fighters: sndPtrLo |
| `sound_ptr_hi` | `$07C6` | Tournament Fighters: sndPtrHi |
| `sound_loop_lo` | `$07CC` | loop starts, two levels of 6. Tournament Fighters: sndLoopLo (by the matched code: save_loop_start) |
| `sound_loop_hi` | `$07D8` | Tournament Fighters: sndLoopHi |
| `sound_loop_count` | `$07E4` | repeat counter per loop level. Tournament Fighters: sndLoopCount (cmd_repeat) |
| `sound_return_lo` | `$07F0` | return address of a stream call. Tournament Fighters: sndReturnLo (cmd_call) |
| `sound_return_hi` | `$07F6` | Tournament Fighters: sndReturnHi |
<!-- ram-map:end -->
