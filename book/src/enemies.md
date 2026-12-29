# Enemies

The enemy slots (object slots 2-9, enemy index 0-7) hold enemies and also
invisible stage objects. Each has an `enemy_type` and an `enemy_state`;
`dispatch_enemy` runs the handler (see [Objects](objects.md#dispatch)),
then `update_enemy_common` faces the target player, applies the frame's
damage (`take_enemy_damage`) and moves it.

## Life of an enemy

1. A spawn-list entry or a wave (see [Objects](objects.md#spawning))
   calls `spawn_enemy`: `init_enemy_type` sets `enemy_type` and
   `enemy_hp` (from tables by type range; halved when bit 0 of `difficulty` is
   set), the position and velocity are cleared.
2. State 0: `start_enemy_entrance` brings it in (by
   `spawn_group_entrance`).
3. The type's handlers run, one per state; many types share handler
   tables, and a table can run on into the next one (type 5's table has one
   entry, and its first handler advances the state by 3, into the handlers
   of types `$19` and `$1A`), so the types are better seen as entry points
   into a few shared state machines than as separate enemies.
4. A hit (`enemy_hit`, from `check_object_hits`) makes it type
   `ENEMY_TYPE_HURT` (3, `tbl_enemy_hurt`: the hit sound `$36`, a knockback
   by the attack) or, when `enemy_hp` runs out, `ENEMY_TYPE_DEFEATED` (4,
   `tbl_enemy_defeated`); the killing attack is kept in `enemy_resume_state` for
   `award_enemy_points`.

Bosses are different: the boss is enemy slot 7, its `enemy_type` is the
`boss_number` (1-12), and bit 5 of `enemy_flags_3` sends it to `update_boss`
(bank 4) instead of `dispatch_enemy`; `boss_intro_timer` counts down first
and plays the boss's sound. Their health comes from per-boss tables that
depend on the number of players and `difficulty`.

## Bosses

`dispatch_boss` runs the boss's handler: `ptrs_boss_states` holds one table
per `boss_number` (`tbl_boss_01_states` … `tbl_boss_12_states`, in banks 4
and 5), indexed by `enemy_state`. During the intro, `boss_intro_timer`
counts down and the boss's sound (`boss_intro_sounds`) plays when it reaches
the boss's value in `boss_intro_sound_times`.

Seen in the emulator by starting the area (as the plays do), then setting
`spawn_index` to the boss's entry and `camera_x` / `stage_pos_x` to its
position (the background is the area's start, not the boss's place). The
names are the ones the ending's cast roll (`run_ending`, game_mode 7) gives
to the same sprites, each shown in its stage; the cast follows the game's
order (Rocksteady, Groundchuck, Slash, Bebop, Dirtbag, Mother Mouser,
Leatherhead, Rahzer, Shredder, Tokka, Krang, Super Shredder):

| boss | area | handlers | who (cast roll) and what it looks like | screen |
|---|---|---|---|---|
| 1 | 0 | `tbl_boss_01_states` | Rocksteady: a grey rhinoceros mutant (cast roll: on the pier) | ![1](img/bosses/boss01.png) |
| 2 | 2 | `tbl_boss_02_states` | Groundchuck: a pink bull mutant on the battleship | ![2](img/bosses/boss02.png) |
| 3 | 3 | `tbl_boss_03_states` | Slash: a cyan turtle with a spiked shell that rolls; rides in on a truck (enemy type `$D3`, `slash_start`) | ![3](img/bosses/boss03.png) |
| 4 | 3 | `tbl_boss_04_states` | probably Bebop (after Slash in the cast roll, with the truck, on the same bridge); not seen with this method (it stays in state 1, off screen) | |
| 5 | 5 | `tbl_boss_05_states` | Dirtbag: a green mole mutant with a pickaxe, riding a mine cart | ![5](img/bosses/boss05.png) |
| 6 | 6, 12 | `tbl_boss_06_states` | Mother Mouser: a white robot | ![6](img/bosses/boss06.png) |
| 7 | 7 | `tbl_boss_07_states` | Leatherhead: an alligator mutant in purple (sewer) | ![7](img/bosses/boss07.png) |
| 8 | 8 | `tbl_boss_08_states` | Rahzer: a brown wolf mutant (and a blue whirlwind) | ![8](img/bosses/boss08.png) |
| 9 | 9 | `tbl_boss_09_states` | Shredder | ![9](img/bosses/boss09.png) |
| 10 | 11 | `tbl_boss_10_states` | Tokka: a large green snapping-turtle mutant | ![10](img/bosses/boss10.png) |
| 11 | 13 | `tbl_boss_11_states` | Krang in his android body | ![11](img/bosses/boss11.png) |
| 12 | 14 | `tbl_boss_12_states` | Super Shredder, in front of a large machine (the last area) | ![12](img/bosses/boss12.png) |

Most tables end with the same three states: `boss_state_hurt` (back to
`enemy_resume_type` when its animation ends), `boss_state_thrown_back`
and `boss_state_defeated` (when its animation ends, `play_state` + 1: the
area is clear; `award_boss_points`, `remove_boss`).

![The cast roll of the ending](img/flow/cast.png)

## Behaviours

The handler tables are named after the types that point at them
(`tbl_enemy_05_states`, `tbl_enemy_C1_C4_states` …; `tbl_enemy_hurt`,
`tbl_enemy_defeated`), but tables run on into each other, so the routines
are named after what they do. Read so far:

| machine | types | what it does |
|---|---|---|
| `brawler_*` | 5, `$19`, `$1A` | walks to its place beside the target player (`approach_target_player`), attacks close up, leaps, grabs the player its attack hits and holds the turtle (hit kind 1) |
| `burrower_*` | 6 | starts hidden in the sand of the beach, pops out of a hole (aux type `$18`) with a jump attack, then throws (aux type 1) |
| `star_thrower_*` | 7 | lines up with the player and throws three stars (aux type 2); also attacks and grabs like a brawler |
| `boomerang_thrower_*` | 8 | throws aux type 3 and catches it when it comes back (`catch_returning_aux`) |
| `double_thrower_*` | `$11`, `$12` | throws twice per throw (aux types 6 and `$22`) |
| `gunner_*` | `$13`, `$14` | a pair: the soldier with a gun (`$13`) fires a beam (aux type 8) while its partner (`$14`, put four slots below) stays |
| `gold_soldier_*` | `$40` | the gold soldier: fires shots (aux type `$21`), jumps back from a jump kick, dashes |
| `surfer_*` | `$70` | the Foot soldier on a surfboard: jumps in at the right edge near the player's row, rides left with the water (`set_x_vel_by_row`: faster lower on screen); its contact is hit kind `$0A` (`hit_kind_shocked`) |
| `water_creature_*` | `$71` | the white creature in the sewer water (area 6): hidden, leaps out, hops toward the player; one that lands on a player being hit holds on (hit kind 2, `hit_kind_swarmed`) until it is shaken off |
| `pod_*` | `$72` | the green pod (area 8): bounces in, lies (a hit only knocks it away), splits in two, opens, walks and shoots (aux `$0B`) |
| `type_73_*` | `$73` | bounces in (hit kind `$0F`), lies until hit, shakes and lets out six type `$71` creatures |
| `hopper_*` | `$74` | hops about, wrapping round the screen's edges; when a player on its row presses A or B, its next hop is a dodge, and it shoots (aux `$0F`) |
| `flyer_*` | `$75` | the white flying creature (area 6): hovers along a path, swoops at the player in front of it |
| `steering_flyer_*` | `$76` | flies in one of 16 directions, turning a step at a time toward the player (`get_direction_to_player`), and shoots (aux `$10`) |
| `rolling_ball_*` | `$77` | bounces in, then rolls across the screen; its contact flattens (hit kind `$0F`) |
| `cart_*` | `$79` | the cart of area 5: rolls across the screen, knocking down (hit kind 6) |
| `hover_*` | `$7A`, `$7C` | rise to a height and bob; `$7C` (a Foot soldier on a flying board, area 8) dashes at the player's row, `$7A` drops on a player below it (hit kind `$0F`); both leave after three attacks, spawning type `$37` |
| `falling_object_*` | `$7B` | appears in the air, falls on the player (hit kind 7, `hit_kind_pinned`), shakes and blinks out |
| `big_surfer_*` | `$7D` | the large enemy of the surfing stage: hovers, dives with an attack box spraying aux `$20`, rises; defeated, explodes in sparks |
| `check_type_70_hit`, `type_70_*` | `$70`-`$7E` | the hit check and hurt, fall and defeat states the types `$70`-`$7E` share (tables of hurt and defeat states by type after `check_type_70_hit`) |
| `enemy_hurt_start`, `enemy_hurt_wait` | 3 | the hit: sound, knockback (stronger from a jump kick), blinking |
| `enemy_defeated_start` | 4 | the death, chosen by the killing attack: the throw (Down and B) lifts the enemy over the turtle's head and throws it into the others |
| `rocksteady_*` | boss 1 | intro with an enemy of type `$95`, jumps in, then punches, fires (aux `$11`/`$12`) and charges |
| `groundchuck_*` | boss 2 | charges across the deck three times; at half health walks to the centre and smashes the deck (two map blocks redrawn), then fights differently |
| `slash_*` | boss 3 | rides in on a truck (type `$D3`), attacks, leaps, and rolls in his spiked shell from the screen's edge |
| `bebop_*` | boss 4 | walks in, contact attack, close attack, calls an enemy of type `$89` |
| `dirtbag_*` | boss 5 | rolls in on a mine cart (its attack box), waits at the left edge, rides right and jumps out; throws (aux `$17`), swings the pickaxe three times, leaps to the player's ground |
| `mouser_*` | boss 6 | breaks out of the wall (map blocks redrawn), attacks, shoots (aux `$19`), jumps; destroyed it explodes in sparks (aux `$1D`): in area 6 the scroll goes on, in area 12 the area ends |
| `leatherhead_*` | boss 7 | rises from the sewer water (an IRQ split moves), swims in and jumps out; bites close up, spits four shots (aux `$1B`), and below `$40` health lunges and holds the turtle (hit kind 4, 2 damage every 16 frames) |
| `rahzer_*` | boss 8 | comes in as a whirlwind (attack box `$1F`); attacks, dashes, runs to the edge and shoots (aux `$1C`), a fan of six shots |
| `shredder_*` | boss 9 | draws part of the background and fades it in, comes down, then attacks (two kinds), dashes and puts the player it catches in front of it, jumps to the wall and dives off it, leaps |
| `tokka_*` | boss 10 | jumps in; attacks, charges and bites, hops, rests, pounces and holds the player under it |
| `krang_*` | boss 11 | draws part of the background; first walks (punches, jumps, a flashing attack, calls enemies of types `$92` and `$93`), joins with the object in slot 5 in the centre, then hovers (dives, calls type `$94`); destroyed: sparks, then moves the IRQ split before the area ends |
| `super_shredder_*` | boss 12 | changes (two animations alternating faster, palette flashes), then attacks, jumps leaving enemies of type `$8D`, shoots type `$8E`, sprays type `$8F`, and vanishes and reappears at random while type `$90` lasts |

The bosses share `check_boss_hit` (or their own), `boss_state_hurt`,
`boss_state_thrown_back` and `boss_state_defeated`. Their `enemy_state`
counts from 0 (`dispatch_boss`), the other enemies' from 1 (state 0 is the
entrance).

## Stage objects

Types `$C0`-`$FF` are run by `dispatch_stage_object` (bank `$0A`;
`tbl_stage_object_types`, by type & `$3F`; state 1 is the table's first
entry). Most draw nothing themselves: they change the background (map
blocks) or spawn enemies. Read so far, with the area each was seen in (an
emulator census of the plays) and screenshots of it at work:

| machine | type | area | what it does |
|---|---|---|---|
| `falling_sign_*` | `$C0` | 0 | a "Beach" sign: its blocks are cleared, it tips over as a sprite (hit kind `$0F`, flattening) and the area's screen data changes to the fallen sign; spawns type `$88` |
| `cannon_*` | `$C1`, `$C4` | 2 | the battleship's cannons: come up out of the deck (map blocks), fire three shots in a spread (aux 7) |
| `deck_gun_*` | `$C2` | 2 | waits for a player to its left, comes out of the deck, shoots (aux `$15`) |
| `type_84_spawner_*` | `$C3` | 0 | five enemies of type `$84`, while there are fewer than four others |
| `board_holes_*` | `$C6` | 0 | holes opening in the boardwalk (map blocks); spawns type `$86` |
| `hole_trap*` | `$C7` | 0, 4 | invisible; its touch is hit kind `$10` (`hit_kind_dizzy`) and holds the player at it; opens the scroll lock when only these are left |
| `surfer_spawner_*` | `$C8` | 1 | four rounds of surfers (type `$70`) |
| `creature_spawner_*` | `$C9` | 6 | eight water creatures (type `$71`) |
| `pod_spawner_*` | `$CA` | 8 | four pods (type `$72`) near a player |
| `jumper_spawner_*` | `$CC` | 1 | Foot soldiers jumping out of the water (type `$15`) by one of four patterns (`jumper_patterns`) |
| `hatch_*` | `$D1` | 2 | a hatch in the deck opens, a type `$87` enemy comes out, it closes; three times |
| `ship_door_*` | `$D6` | 2 | a door of the ship opens and closes (map blocks) |
| `squad_spawner_*` | `$DD` | 4, 6 | a group of three enemies by its variant (`squad_groups`) |
| `hopper_spawner_*` | `$DE` | | six hoppers (type `$74`) out of an opening |
| `hover_spawner_*` | `$E4`-`$E6` | | seven hovering enemies (type `$7A` or `$7C`) |
| `split_off_trigger` | `$E9` | 0 | invisible, from the start of the area: turns the IRQ split off when the camera reaches `$0390` |
| `shutter_*` | `$EB` | 4 | a doorway's shutter opens row by row, three type `$31` enemies come out, it closes |
| `camera_trigger` | `$F1` | 5 | invisible: when it is the last of the wave, sets `camera_x` |
| `dropper_*` | `$F6` | 7 | every `$80` frames an aux object of type `$23` from above |
| `opening_*` | `$C5` | 0 | draws a set of blocks, then two type `$85` enemies |
| `scroll_unlock` | `$CB` | | clears bit 7 of `scroll_mode,x`: indexed by its slot, so it clears a bit of the wrong byte (see Curiosities) |
| `flyer_spawner_*` | `$CD` | 6 | from the round pipes, eight pairs of flyers (type `$75`) |
| `type_CE_*` | `$CE` | 2 | counts `ram_078F` up, waits for `sprite_wave_y` 1 |
| `split_scroller_*` | `$CF` | 2 | moves the three IRQ-split scroll values in four steps |
| `d0_spawner_*` | `$D0` | | opens (map blocks), four steering flyers (type `$76`), closes when the wave is gone |
| `scroll_seq_*` | `$D2` | | redraws the screen row by row while scrolling it vertically, then ends the area |
| `truck_*` | `$D3` | 3 | the truck Slash rides in on: drawn as background through IRQ split mode 2, driving in moves |
| `split_rush_*` | `$D4` | | an IRQ split (mode 8) speeds up, type `$78` enemies come in from the right, it slows down |
| `shock_floor`, `shock_zone` | `$D5`, `$E2` | | a zone that shocks a player in it (8 damage, hit kind `$0A`) |
| `area_clear_trigger` | `$D7` | | ends the area |
| `carrier_*` | `$D8` | | a large thing drawn as background (IRQ split mode 6) moving in legs, dropping type `$8C` enemies |
| `formation_spawner_*` | `$D9`, `$DA` | 3 | enemies of type `$8A` / `$8B` in formations |
| `arch_spawner_*` | `$DB` | 6 | three enemies from an arch (type by variant); variant 3 then removes the arch's bars |
| `type_28_spawner_*` | `$DC` | 6 | three enemies of type `$28` |
| `wall_bomb_*` | `$DF` | 6 | a bomb on a pipe: armed when a player comes near, explodes three times |
| `swinger_*` | `$E0` | | swings an enemy of type `$30` side to side, then lets it go; or spawns an enemy pair |
| `shutter_b_*` | `$E1` | | a shutter opens, three type `$31` enemies come out |
| `train_*` | `$E3`, `$E7` | 5 | the subway train: background through IRQ split mode `$0D`, it brakes into the station, opens its doors, the riders get off, it leaves; `$E7` is a sprite of it |
| `e5_spawner_*` | `$E5` | | enemies of types `$1C` / `$38` at the edges |
| `faller_spawner_*` | `$E8` | | rounds of falling objects (type `$7B`) |
| `opening_b_*` | `$EA` | | an opening (map blocks), three type `$85` enemies |
| `ec_spawner_*` | `$EC` | 4 | an enemy of type `$3C` / `$3F`, then blocks and an aux object |
| `manhole_cover_*` | `$ED` | 4 | a manhole cover flies up and leaves an open manhole (a `$C7` hole) |
| `tech_door_*` | `$EE` | 8 | a door opens in five frames, three type `$31` enemies come out, it closes |
| `gate_*`, `gate_maker_*` | `$EF`, `$F2` | | a gate opens, an enemy of type `$41`, three times |
| `hatch_b_*` | `$F0` | | a hatch opens, three type `$87` enemies, it closes |
| `type_42_spawner_*` | `$F3` | | enemies of type `$42` on a player's row |
| `ball_spawner_*` | `$F5` | | rolling balls (type `$77`) by a table |
| `sound_trigger` | `$F7` | | plays sound `$50` |
| `pizza_*` | `$FC`, `$FD` | 3, 7 | a pizza: the player who touches it gets full health |

They share `check_stage_object_hit`, `stage_object_explode`,
`stage_object_defeated`, `remove_stage_object`, `set_stage_object_velocity`
and `set_stage_object_attack_box`; the spawners count down `spawn_count`.

## Aux objects

Aux slots (object slots 10-15) hold what enemies throw, shoot or leave
behind. `aux_type` picks a handler table from `ptrs_aux_types`
(`tbl_aux_01_states` …, 35 types; types 5-6 and `$0E`-`$0F` share one)
and `aux_state` the handler; `move_aux` then moves the object by its
movement routine (bits 0-4 of `aux_move_flags`, `tbl_aux_movements`), and
`spawn_aux_from_enemy` makes one at an enemy's position, keeping the enemy
in `aux_owner`.

Census of the eight plays, as for the enemies (play N starts at area
N − 1): the frames each type was in a slot, the `enemy_type` of its
`aux_owner` slot (an owner that is hurt or defeated meanwhile shows as `$03`
or `$04`; a boss's type is its `boss_number`), and a crop around it the
first time it was drawn. Descriptions only where the picture is clear:

| type | plays | handlers | frames | owner types | what | crop |
|---|---|---|---|---|---|---|
| `$01` | 1 | `tbl_aux_01_states` | 576 | `$06`, `$03`, `$04` |  | ![01](img/aux/a01.png) |
| `$02` | 1, 4, 7, 8 | `tbl_aux_02_states` | 8877 | `$07`, `$04`, `$03` | a star (shuriken) thrown by the red Foot soldiers (`$07`) | ![02](img/aux/a02.png) |
| `$03` | 4, 5, 7 | `tbl_aux_03_states` | 1878 | `$08`, `$04`, `$03` |  | ![03](img/aux/a03.png) |
| `$04` | 4, 5 | `tbl_aux_04_states` | 1218 | `$09`, `$04`, `$03` |  | ![04](img/aux/a04.png) |
| `$06` | 3, 5, 7 | `tbl_aux_05_06_states` | 1823 | `$12`, `$04` |  | ![06](img/aux/a06.png) |
| `$07` | 3 | `tbl_aux_07_states` | 16963 | `$C1`, `$00` | the ship's cannon shots (the cannons are type `$C1`, area 2) | ![07](img/aux/a07.png) |
| `$08` | 6, 7 | `tbl_aux_08_states` | 218 | `$13` | a dashed red beam fired by the cyan soldier with a gun (`$13`) | ![08](img/aux/a08.png) |
| `$09` | 2 | `tbl_aux_09_states` | 3217 | `$15`, `$00`, `$70` | a splash in the water (surfing stage) | ![09](img/aux/a09.png) |
| `$0A` | 4 | `tbl_aux_0A_states` | 3226 | `$50`, `$04`, `$03` |  | ![0A](img/aux/a0A.png) |
| `$0B` | 8 | `tbl_aux_0B_states` | 4426 | `$72` |  | ![0B](img/aux/a0B.png) |
| `$11` | 1 | `tbl_aux_11_states` | 379 | `$01` |  | ![11](img/aux/a11.png) |
| `$12` | 1 | `tbl_aux_12_states` | 510 | `$01` |  | ![12](img/aux/a12.png) |
| `$13` | 1 | `tbl_aux_13_states` | 24 | `$01` | dust under boss 1 when it lands | ![13](img/aux/a13.png) |
| `$14` | 4 | `tbl_aux_14_states` | 1673 | `$D3`, `$00` |  | ![14](img/aux/a14.png) |
| `$15` | 3 | `tbl_aux_15_states` | 3054 | `$C2` |  | ![15](img/aux/a15.png) |
| `$17` | 6 | `tbl_aux_17_states` | 32349 | `$05` |  | ![17](img/aux/a17.png) |
| `$18` | 1 | `tbl_aux_18_states` | 168 | `$06` | the hole the burrower (type 6) jumps out of | ![18](img/aux/a18.png) |
| `$1A` | 8 | `tbl_aux_1A_states` | 18 | `$07` | a splash in the water (area 7, boss 7) | ![1A](img/aux/a1A.png) |
| `$1B` | 8 | `tbl_aux_1B_states` | 10792 | `$07` |  | ![1B](img/aux/a1B.png) |
| `$1D` | 2 | `tbl_aux_1D_states` | 96 | `$7D` |  | ![1D](img/aux/a1D.png) |
| `$1E` | 5 | `tbl_aux_1E_states` | 64 | `$00` | electric sparks (area 4) | ![1E](img/aux/a1E.png) |
| `$20` | 2 | `tbl_aux_20_states` | 2188 | `$7D` |  | ![20](img/aux/a20.png) |
| `$21` | 8 | `tbl_aux_21_states` | 14290 | `$40`, `$04` |  | ![21](img/aux/a21.png) |
| `$22` | 3, 5, 7 | `tbl_aux_22_states` | 2618 | `$12`, `$04`, `$03` |  | ![22](img/aux/a22.png) |
| `$23` | 8 | `tbl_aux_23_states` | 308 | `$F6` |  | ![23](img/aux/a23.png) |

## Fields

Named so far (the rest are `ram_` placeholders in `$0529-$0690`, eight
bytes each):

| field | meaning |
|---|---|
| `enemy_type`, `enemy_state` | handler selection |
| `enemy_x_hi` … `enemy_z_vel_frac` | position high bytes, fractions, 8.8 velocities |
| `enemy_timer`, `enemy_timer2` | counted down every frame |
| `enemy_hp` | health |
| `enemy_hit` | damage taken this frame and the player who dealt it (bit 7) |
| `enemy_invuln_timer` | cannot be hit while non-zero; counted down by `update_enemies` |
| `enemy_body_box`, `enemy_body_z` | the body for `check_object_hits` |
| `enemy_attack_box`, `enemy_attack_x`, `enemy_attack_depth`, `enemy_attack_z` | its attack |
| `enemy_hit_kind` | the `player_hit_kind` its attack causes |
| `enemy_target` | its place around the target player: side (bits 0-1), target player (bit 2, `get_target_player`), distance class (bits 3-5); `approach_target_player` heads there, `target_counts` / `player_side_counts` count the enemies per player and side |
| `enemy_anim`, `enemy_anim_frame`, `enemy_anim_timer` | animation (`set_enemy_anim`, `step_enemy_anim`) |
| `enemy_resume_type`, `enemy_resume_state`, `enemy_resume_anim` | what it goes back to after a hurt reaction (`resume_enemy`); the killing attack is kept in `enemy_resume_state` for `award_enemy_points` |

Bit fields, named generically because each holds several flags (their
bits are listed in `src/ram.inc`): `enemy_flags` (flying after a throw,
landed, animation ended, hit, holding a player, facing locked),
`enemy_flags_2` (a mode in bits 4-5, shadow shown), `enemy_flags_3` (speed
class, boss, which player its attack hit), `enemy_flags_4` (counted for the
spawn list's lock, came from the spawn list). `enemy_var_1` - `enemy_var_3`
are per-enemy variables whose meaning depends on the handler (most use the
first two as gravity). `enemy_delay` is the delay before a spawned enemy acts
(and, for a boss, its blink after a hit).

## Census

From the eight scripted plays (40000 game frames each, 60000 for stage 8;
`aim` plays where the stage waits for its enemies): every `enemy_type`
seen during play, the plays it was seen in (a play starts at the area of
its stage, 1-8 → area 0-7, and goes on into the next areas), the
frames it was in a slot, whether the spawn lists or the waves name it
(types missing there are made by other enemies' code, or are the
hurt/defeated types and bosses), and a crop of the screen around it the
first time it was drawn. The crops show whatever was near the enemy, so
read them with the description; descriptions are only given where the
picture is clear, by appearance (identifying the characters is left for
later).

| type | plays | table | frames | spawned by | what it looks like | crop |
|---|---|---|---|---|---|---|
| `$01` | 1 | `update_boss` | 4089 | — | boss 1 (`boss_number` 1, end of area 0): Rocksteady (see Bosses) | ![01](img/enemies/e01.png) |
| `$02` | 1, 3, 4, 6, 7 | `tbl_enemy_types` | 7272 | — | purple Foot soldier leaping (not in the lists: other code turns enemies into it) | ![02](img/enemies/e02.png) |
| `$03` | 1, 2, 3, 4, 5, 6, 7, 8 | `tbl_enemy_types` | 7127 | — | `ENEMY_TYPE_HURT`: any enemy while hurt | ![03](img/enemies/e03.png) |
| `$04` | 1, 2, 3, 4, 5, 6, 7, 8 | `tbl_enemy_types` | 22405 | — | `ENEMY_TYPE_DEFEATED`: any enemy knocked out | ![04](img/enemies/e04.png) |
| `$05` | 1, 2, 3, 4, 5, 6, 7, 8 | `tbl_enemy_types` | 84166 | wave | purple Foot soldier, the commonest enemy (every stage) | ![05](img/enemies/e05.png) |
| `$06` | 1 | `tbl_enemy_types` | 2854 | wave | orange Foot soldier with a staff | ![06](img/enemies/e06.png) |
| `$07` | 1, 4, 7, 8 | `tbl_enemy_types` | 33675 | wave | dark red Foot soldier | ![07](img/enemies/e07.png) |
| `$08` | 4, 5, 7 | `tbl_enemy_types` | 8270 | wave | olive Foot soldier | ![08](img/enemies/e08.png) |
| `$09` | 4, 5 | `tbl_enemy_types` | 6728 | wave | pink Foot soldier | ![09](img/enemies/e09.png) |
| `$0A` | 4 | `tbl_enemy_types` | 304 | wave | blue Foot soldier | ![0A](img/enemies/e0A.png) |
| `$0B` | 5, 8 | `tbl_enemy_types` | 763 | wave |  | ![0B](img/enemies/e0B.png) |
| `$0D` | 5 | `tbl_enemy_types` | 562 | list, wave |  | ![0D](img/enemies/e0D.png) |
| `$0E` | 3, 4, 7 | `tbl_enemy_types` | 6075 | wave | white Foot soldier | ![0E](img/enemies/e0E.png) |
| `$0F` | 7 | `tbl_enemy_types` | 3213 | wave | white Foot soldier | ![0F](img/enemies/e0F.png) |
| `$10` | 4, 7, 8 | `tbl_enemy_types` | 5593 | wave | pink-and-white Foot soldier with a long spear | ![10](img/enemies/e10.png) |
| `$12` | 3, 5, 7 | `tbl_enemy_types` | 6238 | wave | cyan Foot soldier | ![12](img/enemies/e12.png) |
| `$13` | 6, 7 | `tbl_enemy_types` | 287 | wave | cyan Foot soldier firing a gun | ![13](img/enemies/e13.png) |
| `$14` | 6, 7 | `tbl_enemy_types` | 285 | — | cyan Foot soldier firing a gun | ![14](img/enemies/e14.png) |
| `$15` | 2 | `tbl_enemy_types` | 4055 | — | purple Foot soldier jumping out of the water (surfing stage) | ![15](img/enemies/e15.png) |
| `$16` | 7 | `tbl_enemy_types` | 277 | wave |  | ![16](img/enemies/e16.png) |
| `$17` | 2 | `tbl_enemy_types` | 10455 | wave |  | ![17](img/enemies/e17.png) |
| `$18` | 1 | `tbl_enemy_types` | 126 | wave |  | ![18](img/enemies/e18.png) |
| `$19` | 7 | `tbl_enemy_types` | 73 | — |  | ![19](img/enemies/e19.png) |
| `$1A` | 1, 3, 7 | `tbl_enemy_types` | 2437 | wave |  | ![1A](img/enemies/e1A.png) |
| `$1D` | 2 | `tbl_enemy_types` | 441 | wave |  |  |
| `$1F` | 2 | `tbl_enemy_types` | 13423 | wave | red Foot soldier on a surfboard | ![1F](img/enemies/e1F.png) |
| `$20` | 4, 5 | `tbl_enemy_types` | 1294 | list, wave | black ball | ![20](img/enemies/e20.png) |
| `$21` | 3 | `tbl_enemy_types` | 2693 | wave |  | ![21](img/enemies/e21.png) |
| `$22` | 6 | `tbl_enemy_types` | 6723 | wave |  | ![22](img/enemies/e22.png) |
| `$23` | 4, 7 | `tbl_enemy_types` | 6 | — |  |  |
| `$24` | 4, 7 | `tbl_enemy_types` | 6 | — |  |  |
| `$25` | 4 | `tbl_enemy_types` | 3 | — |  |  |
| `$26` | 7 | `tbl_enemy_types` | 2 | — |  |  |
| `$27` | 7 | `tbl_enemy_types` | 72 | — |  | ![27](img/enemies/e27.png) |
| `$28` | 7 | `tbl_enemy_types` | 1107 | — |  | ![28](img/enemies/e28.png) |
| `$29` | 7 | `tbl_enemy_types` | 590 | wave |  | ![29](img/enemies/e29.png) |
| `$2A` | 5, 7 | `tbl_enemy_types` | 228 | — |  | ![2A](img/enemies/e2A.png) |
| `$2B` | 7 | `tbl_enemy_types` | 32 | — |  | ![2B](img/enemies/e2B.png) |
| `$2C` | 7 | `tbl_enemy_types` | 84 | — |  | ![2C](img/enemies/e2C.png) |
| `$2D` | 7 | `tbl_enemy_types` | 162 | — |  | ![2D](img/enemies/e2D.png) |
| `$2E` | 5 | `tbl_enemy_types` | 158 | wave |  |  |
| `$2F` | 7 | `tbl_enemy_types` | 282 | — |  | ![2F](img/enemies/e2F.png) |
| `$31` | 5, 8 | `tbl_enemy_types` | 618 | — |  | ![31](img/enemies/e31.png) |
| `$34` | 6 | `tbl_enemy_types` | 729 | — |  | ![34](img/enemies/e34.png) |
| `$37` | 8 | `tbl_enemy_types` | 19 | — |  |  |
| `$38` | 8 | `tbl_enemy_types` | 2 | — |  |  |
| `$39` | 5 | `tbl_enemy_types` | 147 | list |  | ![39](img/enemies/e39.png) |
| `$3A` | 5 | `tbl_enemy_types` | 246 | wave |  | ![3A](img/enemies/e3A.png) |
| `$3B` | 5 | `tbl_enemy_types` | 664 | wave |  | ![3B](img/enemies/e3B.png) |
| `$3C` | 5 | `tbl_enemy_types` | 140 | — |  | ![3C](img/enemies/e3C.png) |
| `$3F` | 5 | `tbl_enemy_types` | 70 | — |  | ![3F](img/enemies/e3F.png) |
| `$40` | 8 | `tbl_enemy_types` | 23448 | wave | gold armoured soldier (last stages) | ![40](img/enemies/e40.png) |
| `$43` | 4 | `tbl_enemy_types` | 522 | list, wave | Foot soldier balancing on a black ball | ![43](img/enemies/e43.png) |
| `$44` | 4 | `tbl_enemy_types` | 499 | — | Foot soldier balancing on a black ball | ![44](img/enemies/e44.png) |
| `$46` | 5 | `tbl_enemy_types` | 158 | wave |  |  |
| `$50` | 4 | `tbl_enemy_types_50` | 7215 | wave |  | ![50](img/enemies/e50.png) |
| `$54` | 4 | `tbl_enemy_types_50` | 4588 | wave |  | ![54](img/enemies/e54.png) |
| `$70` | 2 | `ptrs_enemy_types_70` | 7105 | — | purple Foot soldiers on surfboards (surfing stage, handlers in banks $0C/$0D) | ![70](img/enemies/e70.png) |
| `$71` | 7 | `ptrs_enemy_types_70` | 1663 | — |  | ![71](img/enemies/e71.png) |
| `$72` | 8 | `ptrs_enemy_types_70` | 15034 | — |  | ![72](img/enemies/e72.png) |
| `$75` | 7 | `ptrs_enemy_types_70` | 4743 | — |  | ![75](img/enemies/e75.png) |
| `$79` | 6 | `ptrs_enemy_types_70` | 43 | — |  | ![79](img/enemies/e79.png) |
| `$7C` | 8 | `ptrs_enemy_types_70` | 988 | wave |  | ![7C](img/enemies/e7C.png) |
| `$7D` | 2 | `ptrs_enemy_types_70` | 4813 | wave | large enemy of the surfing stage (handlers in banks $0C/$0D) | ![7D](img/enemies/e7D.png) |
| `$80` | 5 | `tbl_enemy_types_80` | 137 | — |  | ![80](img/enemies/e80.png) |
| `$81` | 4 | `tbl_enemy_types_80` | 171 | — |  | ![81](img/enemies/e81.png) |
| `$83` | 5, 8 | `tbl_enemy_types_80` | 200 | — |  | ![83](img/enemies/e83.png) |
| `$84` | 1 | `tbl_enemy_types_80` | 320 | — |  | ![84](img/enemies/e84.png) |
| `$85` | 1, 3 | `tbl_enemy_types_80` | 344 | — |  | ![85](img/enemies/e85.png) |
| `$86` | 1 | `tbl_enemy_types_80` | 147 | — |  | ![86](img/enemies/e86.png) |
| `$87` | 3 | `tbl_enemy_types_80` | 706 | — |  | ![87](img/enemies/e87.png) |
| `$88` | 1 | `tbl_enemy_types_80` | 296 | — |  | ![88](img/enemies/e88.png) |
| `$8B` | 4 | `tbl_enemy_types_80` | 615 | — |  | ![8B](img/enemies/e8B.png) |
| `$95` | 1 | `tbl_enemy_types_80` | 64 | — |  | ![95](img/enemies/e95.png) |
| `$C0` | 1 | `tbl_enemy_types_80` | 258 | wave |  | ![C0](img/enemies/eC0.png) |
| `$C1` | 3 | `tbl_enemy_types_80` | 22263 | list | stage object, partly visible (metasprites $E3-$E5) | ![C1](img/enemies/eC1.png) |
| `$C2` | 3 | `tbl_enemy_types_80` | 16213 | list, wave |  |  |
| `$C3` | 1 | `tbl_enemy_types_80` | 782 | wave |  |  |
| `$C5` | 1 | `tbl_enemy_types_80` | 27 | wave |  |  |
| `$C6` | 1 | `tbl_enemy_types_80` | 375 | list, wave |  |  |
| `$C7` | 1, 5 | `tbl_enemy_types_80` | 25175 | — |  |  |
| `$C8` | 2 | `tbl_enemy_types_80` | 4896 | list, wave |  |  |
| `$C9` | 7 | `tbl_enemy_types_80` | 485 | wave |  |  |
| `$CA` | 8 | `tbl_enemy_types_80` | 2139 | list, wave |  |  |
| `$CC` | 2 | `tbl_enemy_types_80` | 1139 | list |  |  |
| `$CD` | 7 | `tbl_enemy_types_80` | 1740 | wave |  |  |
| `$CE` | 3 | `tbl_enemy_types_80` | 49 | wave |  |  |
| `$CF` | 3 | `tbl_enemy_types_80` | 197 | wave |  |  |
| `$D1` | 3 | `tbl_enemy_types_80` | 1291 | list, wave |  |  |
| `$D3` | 4 | `tbl_enemy_types_80` | 896 | list, wave | the truck Slash rides in on (`slash_start`) | ![D3](img/enemies/eD3.png) |
| `$D6` | 3 | `tbl_enemy_types_80` | 126 | list |  |  |
| `$DA` | 4 | `tbl_enemy_types_80` | 102 | wave |  |  |
| `$DB` | 7 | `tbl_enemy_types_80` | 339 | list, wave |  |  |
| `$DC` | 7 | `tbl_enemy_types_80` | 9 | list |  |  |
| `$DD` | 5, 7 | `tbl_enemy_types_80` | 64 | list, wave |  |  |
| `$DF` | 7 | `tbl_enemy_types_80` | 3417 | list |  | ![DF](img/enemies/eDF.png) |
| `$E3` | 6 | `tbl_enemy_types_80` | 541 | wave |  |  |
| `$E7` | 6 | `tbl_enemy_types_80` | 76 | — |  | ![E7](img/enemies/eE7.png) |
| `$E9` | 1 | `tbl_enemy_types_80` | 11052 | list | invisible stage object, in a slot all through area 0 (the first entry of its spawn list) |  |
| `$EB` | 5 | `tbl_enemy_types_80` | 248 | list |  |  |
| `$EC` | 5 | `tbl_enemy_types_80` | 58 | list, wave |  |  |
| `$ED` | 5 | `tbl_enemy_types_80` | 55 | wave |  | ![ED](img/enemies/eED.png) |
| `$EE` | 8 | `tbl_enemy_types_80` | 146 | list |  |  |
| `$F1` | 6 | `tbl_enemy_types_80` | 1451 | wave |  |  |
| `$F6` | 8 | `tbl_enemy_types_80` | 886 | list |  |  |
| `$FC` | 4, 8 | `tbl_enemy_types_80` | 628 | list, wave | stage object drawn as metasprite $9D (areas 3 and 7) | ![FC](img/enemies/eFC.png) |

How it was made: `python3 -m tools.census --images book/src/img/enemies`
(every play of `tools/emu/plays.py`, the slots read every frame with the
addresses of `src/ram.inc`; deterministic); the spawn sources come from the
decoded lists in `src/bank_00.asm`.
