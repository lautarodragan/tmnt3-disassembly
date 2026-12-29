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
| `game_submode` | `$21` | step within game_mode (dispatched by tbl_1E8037 in the title mode) |
| `frame_counter` | `$23` | +1 per frame whose game logic ran (inc at the top of run_game_frame) |
| `nmi_busy` | `$24` | set while the NMI's frame work runs; an NMI that finds it set takes the lag path (nmi_handler) |
| `render_off_frames` | `$25` | while > 1, the NMI writes PPUMASK with background and sprites off and counts it down; set to 3 by sub_1FF8CC |
| `ppu_queue_end` | `$26` | offset of the end of ppu_queue; the NMI writes the 0 terminator there, flush_ppu_queue clears it |
| `demo_active` | `$27` | 1 during the attract demo (setup_demo), 0 in a game (start_new_game): play_sound and check_pause do nothing while it is set |
| `game_type` | `$28` | title choice copied from title_cursor (sub_1E8241): 0 1 TURTLE, 1 2 TURTLES A, 2 2 TURTLES B; non-zero: update_players runs player 2 too |
| `title_cursor` | `$29` | title menu cursor 0-2; Select advances it (sub_1E8056) |
| `demo_number` | `$2C` | which of the 8 attract demos comes next: indexes the demo's area (data_1E824A) and zp_68 (data_1E8252) in setup_demo |
| `chr_bank_0000` | `$30` | MMC3 R0 (2 KB CHR at $0000), written by the NMI (set_chr_banks) |
| `chr_bank_0800` | `$32` | MMC3 R1 (2 KB CHR at $0800), written by the NMI (set_chr_banks) |
| `chr_banks_1000` | `$0034` | MMC3 R2-R5 (1 KB CHR at $1000/$1400/$1800/$1C00), written by the NMI (set_chr_banks), which also copies them to chr_banks_1000_lag |
| `chr_banks_1000_lag` | `$0038` | the R2-R5 values the last full NMI wrote; a lagged NMI writes these (set_chr_banks_lag) |
| `play_state` | `$40` | step within game_mode 6, dispatched by tbl_play_states (update_game): 1-13 story and stage setup, $0E playing (update_stage) |
| `random_hi` | `$43` | random number, high byte: a 16-bit shift register stirred by the idle loop of reset_handler (ror random_hi / ror random_lo); also bumped with inc by some routines |
| `random_lo` | `$44` | random number, low byte (see random_hi) |
| `game_paused` | `$45` | 1 while the game is paused: Start in a stage toggles it (check_pause); update_game then runs the pause routine of pause_step |
| `pause_step` | `$48` | routine of tbl_pause_steps run while paused (update_game); 0 when the pause starts |
| `area` | `$58` | section of the game, 0-14: incremented in bank 21 until $0F, which ends the game (game_mode + 1); selects the spawn list (spawn_stage_objects). Poking 0-7 during the story starts the stage the plays call 1-8 (tools/emu/game.py) |
| `p1_lives` | `$6A` | player 1's lives (the R= counter, 3 at start; $9F for the absent player) |
| `p2_lives` | `$6B` | player 2's lives |
| `draw_order` | `$00B0` | slots 0-15 to draw this frame, sorted by obj_y (sort_draw_order); draw_order-1 is read as the previous entry while sorting |
| `irq_split_mode` | `$E0` | screen split scheme chosen by set_irq_split_mode (index into data_1FEA09) |
| `irq_split_on` | `$E1` | non-zero: the NMI arms the MMC3 IRQ for the split (start_irq_splits) |
| `irq_first_line` | `$E2` | MMC3 IRQ latch for the first split (from data_1FEA09) |
| `irq_trampoline` | `$00E3` | the IRQ vector points here: $4C (JMP) and the handler's address, from tbl_irq_handlers (install_irq_handler) |
| `irq_count` | `$E6` | IRQ splits taken this frame: cleared by start_irq_splits, incremented by the handlers |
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
| `oam_buffer` | `$0200` |  |
| `ppu_queue` | `$0300` | PPU update queue, emptied into VRAM by the NMI (flush_ppu_queue): entries of a type byte (1-3: data until $FF, a run of one byte, a count of bytes), the VRAM address and the data; a 0 type ends it |
| `obj_flags` | `$0400` | bit 7: not drawn (and left out of draw_order); bit 6: OR $40 into the tile numbers (draw_metasprite); bit 5: tested by sub_03D00B |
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
| `player_hp` | `$04F1` | health, $7F full, -6 per hit (emulator) |
| `player_state` | `$0505` | player state, dispatched by tbl_player_states (bank 7) |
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
| `enemy_timer` | `$05B1` | decremented every frame by update_enemies, whatever the state |
| `enemy_timer2` | `$05B9` | decremented every frame by update_enemies, whatever the state |
| `aux_type` | `$0691` | type of the object in slot 10+x, 0: free; handlers per type and aux_state from the table at $B7D7 (update_aux_objects). Seen: enemies' shots and thrown or rolling hazards |
| `aux_state` | `$0697` | state, index into the type's handler table |
| `aux_x_hi` | `$06B5` | high byte of the X position (non-zero with aux_y_hi or aux_z_hi: hidden, update_aux_objects) |
| `aux_y_hi` | `$06BB` | high byte of the Y position |
| `aux_z_hi` | `$06C1` | high byte of the Z position |
| `stage_pos_x` | `$0761` | how far the stage has scrolled horizontally (16 bits), compared with the spawn list by spawn_stage_objects; copied from zp_7B/zp_7C, or +1 per frame in area 1 (the surfing stage scrolls by itself) |
| `stage_pos_y` | `$0763` | the same vertically (16 bits; area $0A scrolls it by itself); copied from zp_7D/zp_7E |
| `spawn_index` | `$0766` | index of the next entry of the area's spawn list (spawn_stage_objects): grows as the stage advances |
| `sprite_wave_y` | `$078D` | subtracted from every object's obj_z when drawing; only set in area 1 (from data_01DDF3 by frame_counter): the surfing stage's waves |
<!-- ram-map:end -->
