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
PROGRESS = 0x0766      # spawn_index in src/ram.inc: the next entry of the area's
                        # spawn list (spawn_stage_objects); only grows while a stage
                        # advances (3, 4, ... 14 through stage 1)
PROGRESS_SUB = 0x006D   # in fact the low byte of player 1's score (p1_score+1 in src/ram.inc,
                        # BCD, in hundreds): it grows as enemies are beaten. The plays
                        # still use it as a progress measure (plays.progress)
RNG = 0x0043            # 2 bytes, stirred by the idle loop

SPAWN_INDEX = PROGRESS
STAGE_POS_X = 0x0761    # 16 bits: how far the stage has scrolled (stage_pos_x in src/ram.inc)
STAGE_POS_Y = 0x0763    # 16 bits, vertically (stage 7 scrolls up and right as you walk up)

# --- object slots (src/ram.inc "Object slots", book: Objects) --------------
# Structure of arrays: each OBJ_ field is an array of OBJ_SLOTS bytes, one per
# slot. Slots 0-1 players, 2-9 enemies (enemy index i = slot i + 2), 10-15 aux
# objects (shots, thrown and rolling hazards; aux index i = slot i + 10),
# 16-29 linked slots (slot i + 16 has the X/Y of slot i).
OBJ_SLOTS = 30
SLOT_ENEMIES, ENEMY_SLOTS = 2, 8
SLOT_AUX, AUX_SLOTS = 10, 6
SLOT_LINKED = 16
OBJ_FLAGS = 0x0400      # bit 7: not drawn
OBJ_SPRITE = 0x041E     # metasprite number, 0 none
OBJ_ATTR = 0x043C       # EORed into the OAM attributes; bit 6 mirrors (facing)
OBJ_SPRITE_SET = 0x045A
OBJ_X = 0x0478          # on screen
OBJ_Y = 0x0496          # ground position on screen (the draw order sorts by it)
OBJ_Z = 0x04B4          # height above the ground (grows when jumping)
PLAYER_HP = 0x04F1      # 2 bytes (= HP_P1, HP_P2)
PLAYER_STATE = 0x0505   # 2 bytes
ENEMY_TYPE = 0x0529     # 8 bytes each from here
ENEMY_STATE = 0x0531
ENEMY_X_HI = 0x0539     # 0 when on screen
ENEMY_Y_HI = 0x0541
AUX_TYPE = 0x0691       # 6 bytes each
AUX_STATE = 0x0697


class Obj:
    """One object slot, read with objects(c)."""
    __slots__ = ("slot", "x", "y", "z", "sprite", "flags", "attr", "type", "state", "x_hi")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))

    @property
    def visible(self):
        return bool(self.sprite) and not self.flags & 0x80

    def __repr__(self):
        return "Obj(slot=%d type=%s state=%s x=%d y=%d z=%d sprite=$%02X flags=$%02X)" % (
            self.slot, self.type, self.state, self.x, self.y, self.z, self.sprite, self.flags)


def objects(c, slots=range(OBJ_SLOTS)):
    """The object slots as Obj records (type/state for enemy and aux slots,
    player_state for the players; x_hi for enemies)."""
    r = c.ram(0, 0x800)
    out = []
    for s in slots:
        o = Obj(slot=s, x=r[OBJ_X + s], y=r[OBJ_Y + s], z=r[OBJ_Z + s], sprite=r[OBJ_SPRITE + s],
                flags=r[OBJ_FLAGS + s], attr=r[OBJ_ATTR + s])
        if s < SLOT_ENEMIES:
            o.state = r[PLAYER_STATE + s]
        elif s < SLOT_AUX:
            i = s - SLOT_ENEMIES
            o.type, o.state, o.x_hi = r[ENEMY_TYPE + i], r[ENEMY_STATE + i], r[ENEMY_X_HI + i]
        elif s < SLOT_LINKED:
            i = s - SLOT_AUX
            o.type, o.state = r[AUX_TYPE + i], r[AUX_STATE + i]
        out.append(o)
    return out


def players(c):
    return objects(c, range(SLOT_ENEMIES))


def enemies(c, on_screen=True):
    """The occupied enemy slots (enemy_type != 0); with on_screen, only those
    drawn and on screen (enemy_x_hi == 0, a sprite, not hidden), which leaves
    out the stage's invisible controller objects."""
    es = [o for o in objects(c, range(SLOT_ENEMIES, SLOT_AUX)) if o.type]
    if on_screen:
        es = [o for o in es if o.visible and o.x_hi == 0]
    return es


def aux_objects(c):
    return [o for o in objects(c, range(SLOT_AUX, SLOT_LINKED)) if o.type]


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
