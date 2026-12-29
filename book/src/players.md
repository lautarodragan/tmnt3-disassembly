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
attack both stay in state 0; `ram_04E9` says which action runs: 1 jump, 2
attack). While `player_invuln_timer` runs, `update_player_invuln` counts
it down and makes the turtle blink. Other states go through
`tbl_player_states`:

| state | routine | what (how we know) |
|---|---|---|
| 1 | `player_state_hurt` → `update_player_hurt` | hit: the reaction of `player_hit_kind` (`tbl_player_hit_kinds`, each a table of steps by `player_substate`); set after `apply_player_damage` |
| 2 | `player_state_dying` → `update_player_dying` | health below 0 (`loc_06A487`, death sound `$93`) |
| 3 | `player_state_special` → `update_player_special` | the special attack: A and B together (emulator); it costs 8 health (`loc_07D208`) and runs the turtle's own routine (`special_raphael`, `special_michelangelo`, `special_donatello`; Leonardo's is inline) |
| 4-8, 10-12 | `sub_07CCAB` … | not identified. 5, 6 and 7 appear in stages 3 and 8 when the turtle falls off the bottom of the screen in the plays (5: hanging at the edge, then falling; 6: dropping back in from the top) — probably falling into a pit and coming back, not checked |
| 9 | `player_state_airborne` | in the air without a jump: after the ground under the player changes (`loc_07D350`), until `obj_z` reaches the ground height |

The plays (`tools/emu/plays.py`, with the cheat that refills health) see
states 0, 1, 3 and 9 in every stage, 5-7 in stages 3 and 8, and hit kinds
1, 5, 6, 9, 10, 14, 16, `$11` (`$11` only with `friendly_fire`).

## Movement

Positions are `obj_x`, `obj_y` (ground plane) and `obj_z` (height), with
fractions (`player_x_frac` …) and 8.8 velocities (`player_x_vel` …); the
movement code (bank 6, `sub_06A88D`) adds them every frame, subtracts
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
attack, `$23` special, `$24`, `$25` standing, `$26` walking, `$27` crouching
before a jump; `$04` in the air. `set_player_anim` takes a number below
`$80` (a shared animation, `data_07C5D5`) or `$80 + n` (the turtle's own,
`data_07C5F3`), and resets `player_anim_timer` and `player_anim_frame`.
`animate_player` steps the animation through `data_07C617`: each frame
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
