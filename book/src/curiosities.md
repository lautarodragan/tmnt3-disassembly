# Curiosities

Oddities found while naming the code: protections, switches left from
development, code and data nothing uses. Each item says how it was found
(the code, the emulator, the code/data log `cdl/tmnt3.cdl`).

## Two tamper checks

The game checks twice that nobody has changed the copyright notice, and
punishes a change quietly instead of refusing to run.

- **`tamper_vram`**, set by `check_tamper_vram` when Start is pressed on the title
  screen (title step 5, `start_from_title`). It reads back from the PPU the 8 tiles
  at nametable address `$226A` — the "© KONAMI" of the title screen — and the
  8 bytes of CHR at `$0B70`, the first bit plane of the "©" glyph, and
  compares them with `tamper_vram_tiles` and `tamper_vram_chr` (both stored backwards).
  Any difference sets the flag.
- **`tamper_prg`**, set by `check_tamper_prg` at `play_state` 13, before
  each area is played. It adds up the 32 bytes of the two copyright strings
  `text_konami_1992` and `text_konami_1991` ("© KONAMI 1992" and
  "© KONAMI 1991" at `$226A`) and wants `$DF`; then it checks that the code
  of title step 5 is still `jsr map_bank_pair_0C` / `jsr check_tamper_vram`: the
  opcodes (`$20`) and both operands. So patching out the VRAM check is
  caught by the second one.

What a set flag does (either one): the players take double damage and deal
half (`hit_player_by_enemy`, `hit_enemy_by_player`, see
[Collisions and damage](collisions.md)), the title code of the
[OPTION menu](game-flow.md#the-option-menu) is ignored
(`check_title_codes`), and so is the hidden pause menu below. Nothing is
shown.

## A version byte, "MSTR" and a date

The last bytes before the CPU vectors are not padding:

| address | bytes | read by |
|---|---|---|
| `$FFEF` (`data_1FFFEF`) | `$00` | about twenty places in banks 5-21 and the title code |
| `$FFF0` (`data_1FFFEF+1`) | "MSTR" | the title code compares the first letter with `M` |
| `$FFF4` (`data_1FFFF4`) | "911008" | the pause menu compares the first digit with `9` |

The byte at `$FFEF` is a **version switch**: `$00` in this ROM. With another
value the licence screen is compressed screen `$36` instead of `6`
(`run_licence_screen`), the title shows a second sprite (object slot 1, metasprite `$26`), the other
three title codes of `ptrs_title_codes` work instead of the first (each
code has a version byte, `title_code_versions`), and a number of game routines take
other branches. In a copy of the ROM with that byte set to 1 (emulator;
the copy is not part of the project) the title says "© KONAMI 1991", a "2"
is drawn over the "III" of the logo, and the menu is 1 TURTLE, 2 TURTLES,
OPTION: as far as we know, the Japanese release, which is called
*Teenage Mutant Ninja Turtles 2: The Manhattan Project*. Its three codes
open an OPTION menu with only STAGE, one with only CONTINUE, and a screen
with the text "T.M.N.T.2" (compressed screen 28, from `option_menu_3_step_1`) that
comes out garbled here: it sets IRQ split mode `$17`, one past the end of
`irq_first_lines` and `tbl_irq_handlers` in this ROM. The licence screen
(compressed screen 27 instead of 3) is the other version's too. Among the
compressed screens there is also one that only says "NOW CREATING"
(screen 23); no code that draws it was found. The other version's texts are
in this ROM too: its intro story (`story_text_other_1` …, in another set of
tiles, probably kana) and its scene cards, which call the scenes STAGE 1-8
and name them BEACH, OCEAN, BRIDGE, NEW YORK, SEWER, TECHNODROME, BUILDING
and SPACESHIP (`ptrs_scene_cards`, entries 16-31).

![Version byte 1: the title, code 1, code 2](img/curiosities/version1.png)

"MSTR" probably stands for master, a release ROM. Without the `M`, any
button skips the licence screen, which otherwise waits for its timer
(`loc_0CA03B`), the title ignores the codes (`check_title_codes` returns at
once), and holding any direction while pressing Start sets
`option_code_entered` and opens the OPTION menu (the branch at
`loc_1E80B4`): a shortcut for testing.
"911008" reads as a date, 8 October 1991; its first digit switches off a
debug menu (next section).

## A debug menu in the pause screen

`debug_pause_menu` (pause step 0, `tbl_pause_steps`) contains a menu that a
release ROM never shows: it runs only when the byte at `$FFF4` is not the
character `9` and neither tamper flag is set. In a copy of the ROM with that
byte changed (emulator; the copy is not part of the project), pausing a
stage and pressing Up or Down shows a letter at the left of the HUD (`F`,
`P`, `S`, blank; `debug_menu_choice`), and A picks it:

- **F** (`start_chr_viewer`, then pause step 4 `debug_chr_viewer`): a CHR viewer. The
  screen is replaced by a grid of all 256 tiles (`draw_vram_screen` 4 or 5);
  Up/Down step through the CHR ROM 4 KB at a time, B jumps between its two
  halves, A shows the other pattern table; unpausing restores the screen
  (`end_chr_viewer`).
- **P** (`debug_sprite_viewer`): a sprite viewer: Up/Down change player 1's
  metasprite (`obj_sprite`; with A held, by 16) and print its number in the
  HUD; B resets it.
- **S** (`debug_free_scroll`): a free camera: the pad scrolls the map in any
  direction (`scroll_dx`, `scroll_dy`; with B, `scroll_mode` 4), drawing it
  as it goes (`update_map_drawing`) and running the camera events.

![The pause menu's F, the S choice, and the CHR viewer](img/curiosities/debug_menu.png)

## Title codes

In this ROM the first code, **Up Up Down Down Left Right Left Right A B** on
the title screen, then Start, makes the game show the OPTION menu after the
turtle select: SCENE (the starting area), DIFFICULTY (NORMAL or EASY: EASY
halves the enemies' health), PLAYERS (3, 5 or 7 lives) and a SOUND test
([Game flow](game-flow.md#the-option-menu)).

`ptrs_title_codes` holds four codes (`title_code_0` …) but six button
sequences follow it; the last two (Up Right Right Down Down Down Left Left
Left Left B A, and Down Down Down B A Down Down Down B A) are not in the
pointer table, so nothing reads them. Of the four listed, the three for the
other version (`title_code_versions` = 1) are the first code reversed or permuted
(Down Down Up Up Right Left Right Left A B …) and set `option_menu` to 2, 3
and 4.

## Friendly fire and the two-player modes

The title menu has 1 TURTLE, 2 TURTLES A and 2 TURTLES B, but the game
keeps only two values in `game_type` (0 or 1, the number of players − 1):
title step 5 turns `title_cursor` 2 into 1 (emulator: `game_type` is 1 for
both A and B). The only difference is `friendly_fire`, 1 in A: there a
turtle's attack can hit the other player (`check_player_attack_vs_player`,
see [Collisions and damage](collisions.md)). The HUD has a layout for one
player and one for two (`hud_tiles`, by `game_type`).

## Special attacks

A and B together is the turtle's special attack (`player_state_special`,
[Players](players.md)). It costs the turtle 8 health and its damage differs
per turtle (`player_attack_damage`): Leonardo 8, Raphael 7, Michelangelo
11, Donatello 9, against 3 for an ordinary attack. Michelangelo's special is
the strongest and Raphael's the weakest, for the same cost.

## A slip in place_aux_at_owner

`place_aux_at_owner` puts an aux object next to the enemy that made it. When
the owner faces right it takes the high byte of the X position from
`aux_x_hi,y`, with Y the *enemy's* index, instead of `enemy_x_hi,y`: it reads
an aux slot's field with an enemy number. While the owner is on screen both
are usually 0, so nothing shows.

## Unused code and data

In the fixed banks (`src/bank_1E.asm`, `src/bank_1F.asm`), code that
nothing calls (each marked "unreferenced" where it is):

- two far-call veneers after `far_move_enemy_z` and `far_update_players`, to
  `apply_enemy_z_velocity` and `loc_06B86C`;
- `disable_nmi` (clear PPUCTRL's NMI bit) and a three-instruction routine
  after `set_mirroring_horizontal` that writes `mirroring_copy` back to the
  MMC3;
- a second entry into `reset_scroll_requests` that sets only the map draw
  requests;
- `sub_1E9C81` (a search of `enemy_anim`), found by the scan after a
  routine's end.

Code that is called but never ran in the traces (the plays do not reach the
later areas or the ending): `run_ending`, the IRQ handlers 6, 8, `$0B`,
`$0F` and `$13` (`sub_1FEEF1`, `sub_1FEE89`, `sub_1FF181`, `sub_1FF300`,
`sub_1FF4A7`, installed by code for areas the traces did not play), and
`irq_off` (handlers 0 and 7: `tbl_irq_handlers` lists it twice, and
`irq_font_below` twice as handlers `$15` and `$16`).

Data:

- `sfx_unreferenced`, a complete sound effect for the square channel in
  bank 27 that no effect header points to ([Sound driver](sound.md)).
- Two songs save a byte each: the triangle of song `$A0` and the drums of
  song `$A8` are the single `$FF` that ends the previous channel's loop
  command (`$FE $FF` address), so those channels are empty.
- The areas' screens overlap: a screen's block grid is 64 bytes, but in
  areas 2, 8, 11, 12 and 13 some screens start 16 to 56 bytes after the
  previous one, the last rows of one being the first rows of the next
  (`map_screens_area8` …); and the screen tables have more entries than
  the areas have screens (the extra ones repeat a screen).
- Area 14's camera events (`camera_events_area14`) have no end marker: the
  table that follows would be read as events if the camera ever moved
  there, which it does not (the area is one screen wide).
- Free space: 32 to 81 bytes at the end of each sound bank; the 4 KB DPCM
  sample in bank 15 ([The cartridge](cartridge.md)) is the one the title
  plays when a game starts.

## A slip in scroll_unlock

Stage object type `$CB` (`scroll_unlock`, not placed in any area the plays
reach) is meant to open the scroll lock, bit 7 of `scroll_mode`, like the
other objects that do (`hole_trap`, the end of a wave). It reads and writes
`scroll_mode,x`, though, and X holds the object's enemy slot (0-7): it
clears bit 7 of one of the bytes after `scroll_mode` instead (`scroll_dx`, `scroll_dy` …), except in slot 0.

## AUTO MODE

At the turtle select, pressing Down five times (ten with two players: the
count starts at 4, or 9) shows "AUTO MODE" (`select_check_auto_mode`, text
`$14`, sound `$3C`) and sets `auto_mode` (emulator: with one player, the text
appears at the fifth press and `auto_mode` becomes 1). With it, each lost
life comes back as a turtle picked at random (`pick_random_turtle`) instead
of asking (emulator: losing lives on purpose, Leonardo came back as Raphael,
with no turtle choice), and the wait before coming back is much shorter
(emulator, one player, the same lost life: 1,268 frames in player_state 11
without AUTO MODE, 121 with it).

![AUTO MODE at the turtle select](img/curiosities/auto_mode.png)
