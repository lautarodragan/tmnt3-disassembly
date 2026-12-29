# Game flow

`game_mode` 6 is a game in progress; inside it `play_state` picks the
routine of the frame (`tbl_play_states`, in the fixed bank, maps the bank
pair and jumps to it), and most of those routines step through
`play_substate`. Seen in the emulator by logging `play_state` every frame
from the title (with and without skipping the story with Start), through the
end of area 0 (the stage 1 play) and a game over (the stage 3 play without
the health cheat):

| `play_state` | routine | what |
|---|---|---|
| 0 | `init_play` | start of a game (also after a continue) |
| 1 | `update_turtle_select` | SELECT YOUR TURTLE; after a game over this is the continue |
| 2 | `update_option_menu` | the OPTION menu, only after the title code (below); otherwise it goes on at once |
| 3 | `update_intro_story` | the intro story (the turtles on vacation in Florida, April's report, Shredder takes Manhattan island); Start skips it; not after a continue |
| 4 | `apply_game_options` | starting area, difficulty and lives from `game_options` |
| 5 | `init_area_state` | per-area settings; each new area starts here |
| 6 | `update_scene_title` | the scene's title card (SCENE 1, LET'S GO TURTLES! …: 300 frames at the start; 60 frames, blank in the screenshots, between areas 0 and 1) |
| 7 | `sub_1FFA3C` | area 8 only: its cutscene (`play_area_cutscene`) |
| 8 | `sub_1FFA4B` | the area's camera, CHR, palettes (`setup_area`) and map (`load_area_map`) |
| 9, 10 | `loc_08AE52`, `loc_08AE71` | a few frames each (13 and 17 in area 1) |
| 11 | `start_area_music` | the area's sound (`area_music`) |
| 12 | `loc_08AEE0` | the IRQ split mode of the area, the HUD's turtles |
| 13 | `sub_1FFA72` | `check_tamper_prg` (a checksum of the KONAMI texts and some code); areas 4, 11 and 14 run their cutscene first |
| 14 | `update_stage` | playing |
| 15 | `update_area_clear` | the area's end: input off |
| 16 | `update_area_exit` | the turtles leave (at the end of area 0, onto a surfboard) |
| 17 | `update_scene_clear` | SCENE n CLEAR and the TIME; then `play_state` 5 for the next area |
| 18 | `update_game_over` | GAME OVER and the HIGH-SCORE; then `play_state` 1 |

After the last area (`area` reaches `$0F`) the game goes to `game_mode` 7,
`update_ending`: CAST and the eighteen characters, each in its stage with
its name (the turtles, Foot Soldier, Stone Warrior and the bosses; see
[Enemies](enemies.md#bosses)), then the staff credits (`ptrs_staff_texts`),
THANK YOU FOR YOUR PLAYING and PRESENTED BY KONAMI, then the title's intro
(`game_mode` 1). Seen by setting `game_mode` to 7 during a stage.

## Scenes and areas

The game calls its stages SCENEs (the title card, SCENE n CLEAR); the code
works with 15 areas (`area`). `scene_number_tiles` (the digit of the SCENE
CLEAR screen per area, 0 where the scene goes on) and `area_time_limits`
(0 for an area that keeps the scene's `area_time`) group them:

| scene | areas | bosses (`boss_number`) |
|---|---|---|
| 1 | 0 | 1 |
| 2 | 1, 2 | 2 |
| 3 | 3 | 3, 4 |
| 4 | 4, 5 | 5 |
| 5 | 6, 7 | 6, 7 |
| 6 | 8, 9 | 8, 9 |
| 7 | 10, 11 | 10 |
| 8 | 12, 13, 14 | 6, 11, 12 |

(The scripted plays' "stage N" is area N − 1.) The OPTION menu's SCENE
names the first areas: BEACH (0), OCEAN (1), BATTLESHIP (2) …

## The OPTION menu

On the title screen, `check_title_codes` follows four button sequences
(`ptrs_title_codes`). In this ROM only the first one works (the others need
the byte `data_1FFFEF`, `$00` here, to be 1): **Up Up Down Down Left Right
Left Right A B**, then Start. After the turtle select the game shows the
OPTION menu instead of skipping it: SCENE (the starting area, BEACH, OCEAN,
BATTLESHIP …), DIFFICULTY (NORMAL or EASY), PLAYERS (lives: 3, 5, 7 …) and
SOUND (a sound test). The choices are the bits of `game_options`; EASY sets
`difficulty`, which halves the enemies' health.

The menu's tables give the areas their own names (`ptrs_area_names`): BEACH,
OCEAN, BATTLESHIP, BRIDGE, N.Y., PLATFORM, SEWER, SEWER2, TECHNOD.,
TECHNOD.2, BUILDING, ROOF, SPACESHIP, SPACESHIP2, SPACESHIP3 (areas 0-14),
and the sound test plays thirteen songs, with their titles
(`ptrs_sound_test`): LET'S GO TURTLES (sound `$95`), MOVE OUT (`$96`),
BRIDGE OF DANGER (`$97`), CITY OF HALF SHELL (`$98`), DOUBLE TROUBLE
(`$9B`), MECHANICAL WALKIN' (`$9C`), TURTLE POWER (`$9D`), BREAK DOWN
(`$9E`), THEME OF HALF SHELL (`$9F`), CRAZY ATTACK (`$99`), BAD SOLDIER
(`$9A`), TATSUJIN (`$A2`) and THEME OF KRANG (`$A3`). The area songs of
`area_music` are among them ($95 for area 0, $96 for areas 1-2 …).

![The OPTION menu](img/flow/option.png)

## The debug pause menu

The pause (`game_paused`, `check_pause`) runs `tbl_pause_steps` by
`pause_step`. Step 0, `debug_pause_menu`, is a debug menu that this ROM
switches off: it returns at once when `data_1FFFF4` (the text `911008`,
probably a build date) starts with `9`. With that byte changed in a copy of
the ROM, the pause shows a letter at the left of the HUD that Up and Down
cycle (blank, F, P, S, `debug_menu_choice`); A starts the tool:

| letter | step | tool |
|---|---|---|
| F | 1, then 4 | `start_chr_viewer`, `debug_chr_viewer`: Up/Down step the CHR banks, the bank number in hex on the HUD; A shows a screen of all tiles; the banks come back when the pause ends (`end_chr_viewer`) |
| P | 2 | `debug_sprite_viewer`: Up/Down change player 1's metasprite (by `$10` with A held) |
| S | 3 | `debug_free_scroll`: the pad scrolls the stage freely |

![The debug menu's F](img/flow/debug_menu.png) ![The CHR viewer](img/flow/debug_chr.png)
