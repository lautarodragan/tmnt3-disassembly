"""What we know about TMNT III (NES, US) at runtime, and helpers to drive it.

RAM addresses are CPU addresses of the internal RAM ($0000-$07FF). They
were found with the harness (RAM diffs while playing, pokes, the write
watch) and by reading the fixed bank; each entry says how. Frame numbers
are emulated frames from power-on (Mesen core, no input before them) and
are deterministic.

    from tools.emu import game, retro
    c = retro.Console(rom)
    game.start_game(c, stage=2, players=2)    # stage 2 (1-based), 2 TURTLES A
"""
from .retro import Console
from .rom import rom_path

# --- RAM -----------------------------------------------------------------
# The game runs all its logic in the NMI handler ($F814); the reset code
# ends in an endless loop ($F7F1-$F813) that only stirs the random number
# generator ($43-$44). The NMI handler sets NMI_BUSY on entry and clears it
# when the frame's work is done; an NMI that finds it set (the previous
# frame's work still running) takes the short path at $F868 (scroll, sound,
# IRQ setup) and returns: that frame is lagged, the game logic did not
# advance.
NMI_BUSY = 0x0024       # LDY $24 / BNE $F868 at $F81C; INC $24 at $F820, STA $24 at $F860
GAME_FRAME = 0x0023     # INC $23 at $8000: +1 per frame whose game logic ran
GAME_MODE = 0x0020      # top-level mode, dispatched at $8010 (JSR $8283 table):
                        # 2 title, 3 attract demo, 6 game (intro story, stages)
GAME_SUBMODE = 0x0021   # step within GAME_MODE (title: 3 = menu ready)
PLAY_STATE = 0x0040     # step within GAME_MODE 6, dispatched at $F9CD: 1-13 intro
                        # story and stage setup, 14 ($0E) playing ($F9BF)
PLAY_STATE_PLAYING = 0x0E
STAGE = 0x0058          # stage index, 0-7 (stage 1 = 0). Poking it before
                        # PLAY_STATE reaches 14 starts that stage ($FA3C: CMP #$08)
TITLE_CURSOR = 0x0029   # title menu: 0 1 TURTLE, 1 2 TURTLES A, 2 2 TURTLES B (Select moves it, $8074)
PAD_NEW_P1 = 0x00F8     # buttons newly pressed this frame (bit 5 Select, $806C)
PAD_NEW_P2 = 0x00F9
LIVES_P1 = 0x006A       # the "R=" counter (3 at start); decremented when a turtle dies
LIVES_P2 = 0x006B       # ($9F in a 1-player game)
HP_P1 = 0x04F1          # health of player 1's turtle, $7F full, -6 per hit (object slot 1)
HP_P2 = 0x04F2          # player 2 (object slot 2)
HP_FULL = 0x7F
PROGRESS = 0x0766      # stage section counter: only grows while a stage advances
                        # (3, 4, ... 14 through stage 1, RAM samples while playing)
PROGRESS_SUB = 0x006D   # position within the section (grows, back to 0 at a new section)
RNG = 0x0043            # 2 bytes, stirred by the idle loop

# Code addresses (fixed banks) used by the timing tools.
IDLE_LOOP = (0xF7F1, 0xF813)   # the reset handler's endless loop (wait for NMI)
NMI_HANDLER = 0xF814
NMI_LAG_PATH = 0xF868

STAGES = 8
# (stage 1 is the beach, stage 2 the surfing stage: seen in screenshots)

# --- timeline from power-on, no input --------------------------------------
FRAME_TITLE = 1300     # title menu drawn and accepting input (GAME_MODE 2, GAME_SUBMODE 3)
FRAME_DEMO = 1600      # attract demo running (GAME_MODE 3)


def boot(rom=None, core=None):
    return Console(rom or rom_path(), core=core)


def start_game(c, stage=1, players=1, menu=None, max_frames=3000):
    """From power-on: wait for the title, pick 1 TURTLE (players=1) or
    2 TURTLES A (players=2; menu=2 for 2 TURTLES B), choose turtles (player 1
    takes the first, Leonardo; player 2 presses Right once and gets
    Michelangelo, as the screenshots show), then skip the intro story with Start,
    poking STAGE (1-based `stage`) until the stage is playing.
    Returns the number of emulated frames it took."""
    start = c.frame_count
    if menu is None:
        menu = 0 if players == 1 else 1
    if c.frame_count < FRAME_TITLE:
        c.run(FRAME_TITLE - c.frame_count)
    for _ in range(menu):
        c.press("select", frames=3, after=10)
    c.press("start", frames=3, after=200)      # -> SELECT YOUR TURTLE
    c.press("start", frames=3, after=30)       # player 1: Leonardo
    if menu:
        c.press("right", frames=3, after=20, port=1)
        c.press("start", frames=3, after=30, port=1)   # player 2
    c.run(30)
    i = 0
    while c.peek(PLAY_STATE) != PLAY_STATE_PLAYING or c.peek(GAME_MODE) != 6:
        c.write_ram(STAGE, stage - 1)
        if i % 30 == 0:
            c.press("start", frames=3)
            i += 3
        else:
            c.run(1)
            i += 1
        if c.frame_count - start > max_frames:
            raise RuntimeError("start_game: stage %d not reached (mode %d, state %d)" % (
                stage, c.peek(GAME_MODE), c.peek(PLAY_STATE)))
    return c.frame_count - start
