# Objects

Everything that moves on screen in a stage is an **object slot**. The slots
are a structure of arrays: each field is an array of 30 bytes
(`OBJ_SLOTS`), one per slot, at `$0400-$04D1`; each class of object has
more fields in its own arrays after them. The names are in `src/ram.inc`;
`tools/emu/game.py` reads them (`game.objects`, `game.players`,
`game.enemies`, `game.aux_objects`).

## Slots

| slots | class | own fields | updated by |
|---|---|---|---|
| 0-1 | players 1 and 2 | `player_` (2 bytes each, `$04D3-$0528`), indexed by player 0/1 | `update_players` (bank 7) |
| 2-9 | enemies (and some stage objects) | `enemy_` (8 bytes each, `$0529-$0690`), indexed by enemy 0-7 = slot − 2 | `update_enemies` (bank 1) |
| 10-15 | aux objects: enemies' shots, thrown and rolling hazards | `aux_` (6 bytes each, `$0691-$074C`), indexed by 0-5 = slot − 10 | `update_aux_objects` (bank 0) |
| 16-29 | linked slots: slot *i* + 16 follows slot *i* | none | the owner's code |

So the same X means two things: in `update_enemies` X is an enemy index,
and the common fields of that enemy are `obj_x+2,x`, `obj_y+2,x` ... (the
`+2` is `SLOT_ENEMIES`); the aux code uses `obj_flags+10,x` and so on
(`SLOT_AUX`). The linked slots' fields appear as `obj_x+16,x` (player),
`obj_x+18,x` (enemy).

How this was found: the write watch of the emulator harness over
`$0300-$07FF` during a stage (the writers of each address), dumps of the
RAM as a 7 × 30 grid with enemies on screen, and the code that reads the
fields: `draw_objects` (every common field, slots 0-29), `update_enemies`
(eight slots from 7 down to 0, indexing both the 8-byte arrays and the
30-byte ones at +2) and `update_aux_objects` (six slots, `obj_flags+10,x`).

## Common fields

| field | meaning |
|---|---|
| `obj_flags` | bit 7: not drawn (and left out of the draw order); the enemy and aux loops set it when the object is off screen. Bit 6: OR `$40` into the tile numbers. Bit 5: tested by `update_enemy_common`. |
| `obj_sprite` | metasprite number, 0 for none |
| `obj_attr` | EORed into the OAM attributes of every sprite; bit 6 also mirrors the metasprite (the object's facing: `face_target_player`) |
| `obj_sprite_set` | which metasprite pointer tables (banks `$10`-`$12`) |
| `obj_x` | X on screen |
| `obj_y` | Y of the object's ground position on screen; the draw order sorts by it, so objects lower on screen are drawn in front |
| `obj_z` | height above the ground: the sprite is drawn at `obj_y` − `obj_z`. Seen in the emulator: when player 1 jumps, `obj_z` goes up and down (velocity 6.00, −0.25 per frame) while `obj_y` stays. |

Positions are bytes on screen; the classes add the rest. Players have
fractions (`player_x_frac`, `player_y_frac`, `player_z_frac`) and 8.8
velocities (`player_x_vel` / `player_x_vel_frac`, and so on for Y and Z),
added every frame by the movement code of bank 6. Enemies have the same
plus a high byte per axis (`enemy_x_hi`: 0 while on screen; the enemy is
hidden otherwise) and velocities `enemy_x_vel` ... `enemy_z_vel_frac`
(cleared by `clear_enemy_velocity`). Aux objects have the high bytes
(`aux_x_hi`, `aux_y_hi`, `aux_z_hi`), fractions and velocities
(`aux_x_vel` …, `aux_gravity`), and a movement routine picked by bits 0-4
of `aux_move_flags` (`tbl_aux_movements`: X only, X and Y, X Y Z, falling
onto `aux_ground_z` …, run by `move_aux`); `spawn_aux_from_enemy` creates
one at an enemy's position and keeps the enemy in `aux_owner`. Enemies and
aux objects both animate the same way: an animation number (`enemy_anim`,
`aux_anim`) picks a list of frames (metasprite and duration), stepped by
`animate_enemies` / `animate_aux_objects`.

The screens between stages (turtle select, story, the end of an area) reuse
the aux area `$06A3-$06EA` for their own variables (`scene_vars`).

Other named fields: `player_hp` (health, `$7F` full), `player_state`
(dispatched by `tbl_player_states`), `enemy_type` and `enemy_state`,
`enemy_timer` and `enemy_timer2` (decremented every frame), `aux_type` and
`aux_state`. The other `ram_` placeholders in `$0529-$074C` are fields not named
yet; their address tells the class and the slot (an 8-byte array from
`$0529` is an enemy field, a 6-byte one from `$0691` an aux field).

## A frame of a stage

`nmi_handler` → `run_game_frame` → `update_game` (play state `$0E`) →
`update_stage`, which runs, among others:

1. `update_players` (through a far call to bank 7): player 2 if there is
   one (`game_type`), then player 1, each through `tbl_player_states` by
   `player_state`;
2. `update_stage_objects`:
   - `stage_pos_x` / `stage_pos_y` (how far the stage has scrolled);
   - `spawn_stage_objects`: the area's spawn list (`ptrs_spawn_lists`,
     by `area`), read from `spawn_index` while its positions are reached;
   - `update_enemies`: for each enemy slot 7 … 0, its timers, then
     `dispatch_enemy`, then common steps (`far_update_enemy_common`, a far call to
     bank 3's `update_enemy_common`, which among others calls `face_target_player`;
     `update_enemy_shadow`, which sets the linked slot's metasprite), then
     off-screen hiding;
   - `update_aux_objects`: for each aux slot 5 … 0, `dispatch_aux`, then
     off-screen hiding.

and at the end of the NMI, `draw_objects` builds `oam_buffer` for the next
frame.

## Dispatch

**Enemies.** `dispatch_enemy` is a two-level jump table: `enemy_type`
picks a table of handlers and `enemy_state` the handler in it, with the
banks `$02`/`$03` mapped. The type range picks the outer table:

| `enemy_type` | outer table | state 0 |
|---|---|---|
| `$01-$4F` | `tbl_enemy_types` | for types ≥ 5, `start_enemy_entrance` (entry point chosen by `spawn_group_entrance`); state *n* is entry *n* − 1 |
| `$50-$6F` | `tbl_enemy_types_50` | `start_enemy_entrance` |
| `$70-$7E` | `ptrs_enemy_types_70` (tables in bank `$0D`, handlers in banks `$0C`/`$0D`) | `start_enemy_entrance` |
| `$80-$FF` | `tbl_enemy_types_80` | entry 0 |

Types `$C0` and up take another path in `update_enemies` (`loc_01DB7F`).
Not every type is an enemy: a type `$E9` with no sprite stays in a slot all
through stage 1, and stages 3 and 8 have such objects too (types `$C1`,
`$C2`, `$F6`, `$FC` ...).

**Aux objects.** `dispatch_aux`: `aux_type` picks a table of handlers from
`ptrs_aux_types` (bank 0, one table per type), `aux_state` the handler.

**Players.** `player_state` indexes `tbl_player_states` (bank 7).

## Spawning

`spawn_stage_objects` (bank 0) reads the spawn list of the current `area`
(`ptrs_spawn_lists` → `spawn_list_area_00` … `spawn_list_area_14`), from
`spawn_index` on, while the entries' positions are reached; `spawn_index`
never goes back, which makes it a good measure of how far a stage has
advanced (the scripted plays use it). In `src/bank_00.asm` every entry is
one line with its meaning in a comment (they were decoded from the code
below and checked against the plays: the waves and bosses appear where
the lists say).

**Spawn-list entries** are 4 bytes, or 12 when bit 6 or bit 2 of the first
byte is set; `$FF` ends the list.

| byte | meaning |
|---|---|
| 0 | flags (below) |
| 1-2 | position, high byte first, compared with `stage_pos_x` (or `stage_pos_y` with bit 7) |
| 3 | enemy type, wave number or boss number |
| 4-11 | (12-byte entries) X and Y (high, low: relative to the screen, plus `scroll_dx`/`scroll_dy`), Z (high, low), then for an enemy a byte for `enemy_flags_3` (bits 0-1), `enemy_flags_4` (bit 2 → bit 3) and the entry delay `enemy_delay` (bit 3), and the initial `enemy_flags`; for a boss a byte for `enemy_flags_3` |

| flag | meaning |
|---|---|
| bit 7 | the position is vertical (`stage_pos_y`) |
| bit 6 | one enemy (`spawn_enemy`), at the position in the entry |
| bit 5 | with bit 2: the area's boss (`boss_number`, in enemy slot 7, bit 5 of `enemy_flags_3` set: `update_boss` runs it); without: start a wave (`spawn_wave`) |
| bit 3 | lock: sets bit 7 of `scroll_mode`, which `update_enemies` clears once no enemy with bit 5 of `enemy_flags_4` is left (an enemy entry with this bit gets it) and no wave runs; the player code reads `scroll_mode` (bank 6) |
| bit 1 | only with two players (skipped if either player's lives have bit 7) |
| bit 0 | only with one player |

A flag byte with neither bit 6 nor bit 5 (`$08`) only locks.

**Waves** (`ptrs_spawn_waves`, `ptrs_spawn_waves_80` for numbers `$80`
and up; `spawn_wave_00` …) are run by `update_spawn_wave` while
`spawn_wave_active` is set: groups of 6 bytes, `$FF` at the end.

| byte | meaning |
|---|---|
| 0 | enemy type (`spawn_group_type`) |
| 1 | bits 0-2: how many (`spawn_group_count`); bits 3-7: the entrance (`spawn_group_entrance`) |
| 2-4 | X, Y, Z where they appear (`spawn_pos`) |
| 5 | `spawn_group_flags`: bits 0-1 → `enemy_flags_3`, bit 2 → bit 3 of `enemy_flags_4`, bit 3: no entry delay |
| (6) | optional `$FE`: start the next group at once (`spawn_wave_next_now`) instead of waiting for this one to be beaten |

A group's enemies appear one per frame while a slot is free
(`find_free_enemy_slot`) and fewer than `get_wave_max_enemies` (3, or 8
for some type ranges: `wave_max_enemies`) are alive (`wave_enemy_count`).
An enemy starts in state 0, where `start_enemy_entrance` places it (by
`spawn_group_entrance`, at `spawn_pos`-`spawn_pos+2` or at a screen
edge).

There are 15 areas and 12 bosses: boss 1 ends area 0, 2 area 2, 3 and 4
area 3, 5 area 5, 6 areas 6 and 12, 7 area 7, 8 area 8, 9 area 9, 10 area
11, 11 area 13, 12 area 14 (the last); areas 1, 4 and 10 have none.

## Drawing

`draw_objects` (from `nmi_handler`, bank 30) fills `oam_buffer`:

1. slots 26-29;
2. slots 0-15, in `draw_order` (`sort_draw_order`: those with a sprite and
   not hidden, sorted by `obj_y`): first the ones whose `obj_x` bit 6
   matches the frame's parity, then the rest, so that when there are more
   than 64 sprites the ones dropped alternate between frames;
3. the linked slots 16-25, odd ones first on one frame and even ones on the
   next (`draw_linked_slots_odd`, `draw_linked_slots_even`);
4. the rest of `oam_buffer` with Y = `$F4` (off screen).

`draw_metasprite` reads a metasprite (a count, then Y offset, tile,
attributes and X offset per sprite) from the tables chosen by
`obj_sprite_set`, at `obj_x`, `obj_y` − `obj_z` (minus `sprite_wave_y` on the
surfing stage), mirrored if bit 6 of `obj_attr` is set. Slot 1 goes
through a variant (`draw_player2_metasprite`) with fixed tables.

## Open questions

- The linked slots. Slots 16-17 are the players' shadows (`SLOT_SHADOWS`;
  `set_player_shadow`: metasprite `$44`, the player's X and Y, `obj_z`
  the height of the ground under the player, which the movement code
  compares with the player's `obj_z` to land and to climb: see
  [Players](players.md)); shadows show under jumping turtles in the
  screenshots. Slots 28-29 are the hit sparks of the players' attacks
  (`SLOT_HIT_SPARKS`, `update_hit_sparks`). The enemies' linked slots 18-25 are their shadows too
  (`update_enemy_shadow`: metasprite `$0A`, `$5D` in some areas; a hurt
  enemy in the air has one at the ground's height), with a short
  animation (`$56`/`$57`, `$50`/`$51`) on some occasions.
- Why slot 1 is drawn with `draw_player2_metasprite`.
- The meaning of the remaining fields; see [Enemies](enemies.md) for the
  types seen in the plays.
