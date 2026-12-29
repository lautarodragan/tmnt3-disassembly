# Collisions and damage

Two separate systems: hits between objects (attacks against bodies), once
per frame in `check_object_hits` (bank 14), and the background, asked point
by point with `get_bg_collision` (bank 30) by the movement code.

## Hit boxes

Every hit test compares two boxes by their distance on each axis, not by
their corners: a hit needs |ΔX| and |ΔZ| below the limits of a table
indexed by the two box numbers, and ΔY (the depth on the ground plane)
within a range.

| box | fields | bit 7 |
|---|---|---|
| player body | `player_body_box` (number), `obj_x`, `obj_y`, `obj_z` + `player_body_z` | cannot be hit |
| player attack | `player_attack_box`, `player_attack_x` (= `obj_x` + `player_attack_dx`), `player_attack_z` (= `obj_z` + `player_attack_dz`), `player_attack_depth` | no attack |
| enemy body | `enemy_body_box`, `obj_x+2`, `obj_y+2`, `obj_z+2` + `enemy_body_z` | cannot be hit |
| enemy attack | `enemy_attack_box`, `enemy_attack_x`, `enemy_attack_depth`, `enemy_attack_z` | no attack |
| aux object | `aux_hit_box`: bits 0-4 the box, bit 6 can be deflected | none |

The player's attack box comes from the animation: `animate_player` reads it
with each animation frame (`data_07CA46`: X offset, Z offset, box number),
mirrored with the player's facing.

The limits (pairs of X, Z distances) are in `hitbox_ranges_player_attack`
(player attack × enemy body), `hitbox_ranges_enemy_attack` (player body ×
enemy attack), `hitbox_ranges_aux` (player body × aux object) and
`hitbox_ranges_player_attack_aux` (player attack × aux object). The index
is 32 × the first box number + 2 × the second.

## `check_object_hits`

Called once per frame from `update_stage` (`far_check_object_hits`). On
each frame it takes one player as the target and the other as the
attacker, by `frame_counter` parity (with one player, the empty slot simply
has no boxes), so each player is tested every other frame in each role:

1. for each enemy with a body box:
   - the attacker's attack against the enemy's body
     (`check_player_attack_vs_enemy` → `hit_enemy_by_player`);
   - the enemy's attack against the target's body
     (`check_enemy_attack_vs_player` → `hit_player_by_enemy`);
   - an enemy flying after a throw (bit 7 of `enemy_flags`) against the other
     enemies (`check_thrown_enemy_vs_enemies`: 2 damage from the player who
     threw it);
2. for each aux object (shots, thrown hazards) with a box: against the
   target's body (`check_aux_vs_player` → `hit_player_by_aux`), and the
   attacker's attack against it (`check_player_attack_vs_aux`: deflected,
   `aux_hits` = `$80`);
3. with `friendly_fire` (2 TURTLES A), the attacker's attack against the
   target (`check_player_attack_vs_player`).

A hit also needs the two less than 128 pixels apart in X (the subtraction
must not wrap) and the enemy on screen and not in `enemy_invuln_timer`.
The first hit found ends `check_object_hits` for the frame (the hit
routines drop the return address with `pla`/`pla`).

## Damage

| who is hit | damage | where |
|---|---|---|
| player, by an enemy | `enemy_type_damage` by `enemy_type`: 6 for every type except `$8E` (`$20`); bosses (bit 5 of `enemy_flags_3`) use `boss_attack_damage` | `player_damage`, `player_hit_kind` = the enemy's `enemy_hit_kind` |
| player, by an aux object | `aux_type_damage` by `aux_type`: mostly 3 | `player_hit_kind` = `aux_hit_kind` |
| player, by the other player | `player_attack_damage` of the attacker's animation | `player_hit_kind` = `$11` |
| enemy | `player_attack_damage`, by the attacking turtle and attack: 4 entries per turtle; the special attack does 8 (Leonardo), 7 (Raphael), 11 (Michelangelo), 9 (Donatello), the ordinary attack 3 | `enemy_hit` (damage, and the player in bit 7) |

What happens next:

- **Players.** `apply_player_damage` subtracts `player_damage` from
  `player_hp` (`$7F` full), makes the player unhittable (bit 7 of
  `player_body_box`) and sets `player_state` 1 (hurt), whose reaction is
  the routine of `tbl_player_hit_kinds` for `player_hit_kind`. When it
  ends, `player_invuln_timer` (`$20`) counts down; the player blinks and
  can be hit again at 0. Below 0 health the player dies (`player_state` 2).
  The special attack costs 8 health itself.
- **Enemies.** `take_enemy_damage` (from `update_enemy_common`, unless bit
  5 of `obj_flags`) subtracts the damage from `enemy_hp` (set per type by
  `init_enemy_type`); the enemy becomes type `ENEMY_TYPE_HURT` (3) or, at 0,
  `ENEMY_TYPE_DEFEATED` (4) — see [Enemies](enemies.md).
  `enemy_invuln_timer` keeps it from being hit again for a while. Points go
  to the player in bit 7 of `enemy_hit` (`award_enemy_points`,
  `add_score`).
- **Hit sparks.** A player's hit puts a spark (metasprite `$4E`) in slot
  28 + player for 6 frames (`hit_spark_timer`, `update_hit_sparks`).

### The tamper flags

`tamper_prg` (`queue_ppu_byte`: a checksum of a block of bank 12 and four
bytes of `start_from_title`) and `tamper_vram` (`check_tamper_vram`: 8 bytes of a
nametable text and 8 bytes of CHR read back from the PPU) are 1 when the
check fails, 0 in the original game (emulator). When either is set,
`hit_player_by_enemy` doubles the damage to the players and
`hit_enemy_by_player` halves theirs, and some enemies get more health
(bank 5): the game quietly gets harder on a modified ROM or
with a modified text. A hack must keep these checks happy (or clear the
flags).

## The background

The area's map is described by a 12-byte header (`ptrs_area_maps`, by
`area`), loaded into zero page by `load_area_map`:

| field | meaning |
|---|---|
| `map_screens` | pointers to the screens, `row × (map_width_m1 + 1) + column` |
| `map_blocks` | 16 tile numbers per block (4 × 4 tiles of 8 × 8 pixels) |
| `map_block_attrs` | the attribute-table byte of each block |
| `map_tile_collision` | the collision code of each tile number, a nibble each |
| `map_width_m1` | screens per row − 1 |
| `zp_8F` | (compared with the screen row in the scrolling code) |
| `map_bank` | bank pair of the map data |
| `map_flags` | bit 7: no collision map |

A screen is 8 × 8 block numbers (blocks of 32 × 32 pixels; 240 pixels
make 7½ rows). `camera_x` / `camera_y` (16 bits) are the camera's position
in the map; `scroll_x` is the low byte of `camera_x`, and `scroll_dx` /
`scroll_dy` how far the camera moved this frame.

`get_bg_collision` takes a point on screen (`zp_00`, `zp_02`) and the
direction of motion (`zp_08`, `zp_09`), adds the camera, walks screen →
block → tile and returns the tile's collision code (0-9, `bg_collision_code`)
mapped through `bg_collision_flags` in `bg_collision`: 0 free, bit 7 an
obstacle. For the codes 1-7 it also probes the next tiles in the direction
of motion, 16 pixels at a time, to measure the obstacle: `bg_height`
(signed; negative is a drop). The players' movement (`move_player_knocked`)
compares `obj_z+16` (the ground under the player) + `bg_height` with the
player's height: if the player is not above the obstacle it stops,
otherwise the obstacle's top becomes the new ground; walking off a ledge
makes the player airborne (`player_state_airborne`). Without a collision
map (`map_flags` bit 7) everything above Y `$70` is solid.

`far_get_bg_collision` / `far_get_bg_collision_16` (a 16-bit point) map
`map_bank` around the call.
