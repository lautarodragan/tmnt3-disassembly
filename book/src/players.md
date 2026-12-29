# Players

Object slots 0-1 are the two turtles; their own fields are the `player_`
arrays (two bytes each, indexed by the player, `$04D3-$0528`), and slots
16-17 are their shadows (below). `update_players` (bank 7, from
`far_update_players`) runs `update_player` for player 2 (when
`game_type` says there is one) and then player 1, and `set_player_shadow`
after each.

## Turtles

`p1_turtle` / `p2_turtle`: 0 Leonardo, 1 Raphael, 2 Michelangelo, 3
Donatello (emulator: the HUD shows LEO, RAPH, MIKE, DON for the four
choices of the select screen); `p2_turtle` is negative without a second
player. The turtle picks the animations (below), the special attack and
the damage of the attacks (`player_attack_damage`).

## States

`player_state` 0 is the normal state, handled by `update_player` itself:
walking, attacking, jumping (in the emulator a plain jump and a plain
attack both stay in state 0; `player_action` says which action runs: 1 jump, 2
attack). While `player_invuln_timer` runs, `update_player_invuln` counts
it down and makes the turtle blink. Other states go through
`tbl_player_states`:

| state | routine | what (how we know) |
|---|---|---|
| 1 | `player_state_hurt` → `update_player_hurt` | hit: the reaction of `player_hit_kind` (`tbl_player_hit_kinds`, each a table of steps by `player_substate`); set after `apply_player_damage` |
| 2 | `player_state_dying` → `update_player_dying` | health below 0 (`loc_06A487`, death sound `$93`); then state 11 with lives left, 12 without in a 2-player game, else the game over (`play_state` `$12`) |
| 3 | `player_state_special` → `update_player_special` | the special attack: A and B together, or B within 8 frames after A (`update_player_jump`; B later in a jump is the jump kick, `start_jump_kick`); it costs 8 health (`pay_special_health`) and runs the turtle's own routine (`special_raphael`, `special_michelangelo`, `special_donatello`; Leonardo's is inline) |
| 4 | `player_state_respawn` → `update_player_respawn` | dropping back in after a lost life (`respawn_player`: health `$7F`, a life less, a jump from below); lands with `player_invuln_timer` `$20` |
| 5 | `player_state_hanging` → `update_player_hanging` | hanging from the edge of the floor after stepping off it (`start_player_hanging`; the turtle's hands show at the ship's edge in stage 3); A climbs back up, otherwise after `$80` frames state 8 |
| 6 | `player_state_pit_fall` | falling into a pit: the ground under the player is `bg_collision` `$80` (the point is kept in `player_pit_x` / `player_pit_y`) |
| 7 | `player_state_fallen` → `update_player_fallen` | fallen below the screen (`player_fell_off_screen`: −16 health, fall sound); hidden for `$80` frames, then jumps back in at `player_pit_x` / `player_pit_y` |
| 8 | `player_state_ledge_fall` | letting go of the ledge (`start_player_ledge_fall`), until it is below the screen (state 7) |
| 9 | `player_state_airborne` | in the air without a jump: after the ground under the player changes (`loc_07D350`), until `obj_z` reaches the ground height |
| 10 | `player_state_joining` → `update_player_joining` | player 2 has just joined a 1-player game: A on pad 2 (`check_player2_join`) takes a life from player 1 and puts player 2 at player 1's position; then state 11 |
| 11 | `player_state_select_turtle` → `update_player_select_turtle` | between lives: the HUD shows SELECT and a countdown; a direction picks another turtle (one the other player does not have), A, B or the end of the countdown `respawn_player` (state 4) |
| 12 | `player_state_out_of_lives` → `update_player_out_of_lives` | out of lives in a 2-player game (from `update_player_dying`); A takes a life from the other player |

The plays (`tools/emu/plays.py`, with the cheat that refills health) see
states 0, 1, 3 and 9 in every stage, 5-8 in stages 3 and 8 (states 2, 4, 10-12 need a death or a second pad: checked with save states, player 1's `player_hp` poked to 1), and hit kinds
1, 5, 6, 9, 10, 14, 16, `$11` (`$11` only with `friendly_fire`).

## Hit reactions

`player_hit_kind` (from the enemy's `enemy_hit_kind` or the aux object's
`aux_hit_kind`) picks the reaction of `player_state` 1 in
`tbl_player_hit_kinds`. Seen in the nine plays (every entry into state 1:
the kind, the turtle's animations and the frames until the state ends, the
enemy nearest to the player):

| kind | routine | reaction |
|---|---|---|
| 0, 5 | `hit_kind_flinch` | a short flinch (animation `$01`, 11 frames): 800 times in the plays (5), mostly from Foot soldiers; 0 from the gold soldiers' shots |
| 1 | `hit_kind_grabbed` | held from behind by a Foot soldier (animation `$19`) |
| 4 | `hit_kind_held_by_boss` | held by Leatherhead (boss 7; animation `$17`, ~155 frames) |
| 6 | `hit_kind_knocked_down` | knocked down (animations `$06`, `$02`, `$14`) |
| `$0E` | `hit_kind_burned` | burned by the ship's cannon shot (animations `$15`, `$16`) |
| `$0F` | `hit_kind_flattened` | flattened (animation `$1D`, ~151 frames), the rolling black balls |
| `$10` | `hit_kind_dizzy` | dizzy, stars over the turtle (animation `$07`) |
| `$11` | `hit_kind_by_partner` | hit by the other player (2 TURTLES A) |
| 2 | `hit_kind_swarmed` | white creatures circle the turtle in the sewer water (type `$71`) |
| 7 | `hit_kind_pinned` | pinned under a small grey robot (type `$83`) |
| 9 | `hit_kind_knocked_back` | knocked back by the burrower's throw |
| `$0A` | `hit_kind_shocked` | electrocuted: the turtle flashes as a skeleton (the surfing stage) |

| 3 | `hit_kind_tokka_pounce` | given by Tokka's pounce (boss 10) |
| 8 | `hit_kind_82` | given by enemy type `$82` |
| `$0C` | `hit_kind_shredder_dash` | given by Shredder's dash (boss 9) |
| `$0D` | `hit_kind_super_shredder_shot` | given by Super Shredder's shot (type `$8E`) |
| `$12` | `hit_kind_tokka_attack` | given by Tokka's close attack |

(Kinds 2, 7, 9 and `$0A` from strips of frames after the hit; kinds 3, 8, `$0C`,
`$0D` and `$12` by the code that gives them, not seen in the plays; no code
read so far gives `$0B` or `$13`.)

## Movement

Positions are `obj_x`, `obj_y` (ground plane) and `obj_z` (height), with
fractions (`player_x_frac` …) and 8.8 velocities (`player_x_vel` …); the
movement code (bank 6, `move_player_knocked`) adds them every frame, subtracts
`player_gravity` (`$40`: 0.25 per frame) from `player_z_vel` in the air,
and asks `get_bg_collision` about the point in front of the player
([Collisions](collisions.md#the-background)).

The **shadow** (slot 16 + player) has the player's X and Y and, as
`obj_z`, the height of the ground under the player: a jump ends when
`obj_z` comes down to it (`player_state_airborne`, the jump code), and
stepping onto an obstacle raises it by `bg_height`. Its metasprite is `$44`
(`$54` in some cases: `zp_A3`), set by `set_player_shadow`; not on the
surfing stage.

## Animations

`player_anim` is the animation number: the turtle's own animations are
`$20 + $10 × turtle + n` (Leonardo `$20-$27`, Michelangelo `$40-$47`, seen in
the emulator), the shared ones are below `$20`. Seen for Leonardo: `$20`
attack, `$22` jump kick, `$23` special, `$24` the throw (Down and B: an enemy it defeats is lifted over the head and thrown, and flies into the others; emulator), `$25` standing, `$26` walking, `$27` crouching
before a jump; `$04` in the air. `set_player_anim` takes a number below
`$80` (a shared animation, `shared_anim_ids`) or `$80 + n` (the turtle's own,
`turtle_anim_ids`), and resets `player_anim_timer` and `player_anim_frame`.
`animate_player` steps the animation through `ptrs_player_anims`: each frame
sets `obj_sprite`, its duration and, for attacks, the attack box
(`player_attack_box`, `player_attack_dx`, `player_attack_dz`); a `$FF` frame
ends it (bit 7 of `player_anim`), `$FE` loops. `player_attack` is the
attack number (`player_anim` − `$20` when the low nibble is below 5, else
`$FF`).

## Scores and lives

`p1_score` / `p2_score`: BCD, high byte first, in hundreds (`$00 $40` is
4000 on the HUD; the last two digits are always 0). `add_score` adds to
them. Lives: `p1_lives` / `p2_lives`; bits 6-7 are set when the player's
health runs out (`apply_player_damage`), and bit 7 alone means no player
(the spawn lists test it for their one- and two-player entries).
