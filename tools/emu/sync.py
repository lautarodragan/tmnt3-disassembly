"""Running two machines in step by the game's own frames (docs/snes-port.md,
5.2): the NES build, the same NES build without lag, and the SNES port.

The game's logic runs once per NMI that is not lagged and counts those
frames in game.GAME_FRAME (frame_counter). Everything here advances by that
counter instead of by emulated frames, so a machine that is faster (no lag)
or slower to boot sees the same inputs at the same logic frames:

    run_logic(c, n)            run until n logic frames have passed
    press_logic(c, *buttons)   hold for some logic frames, release, wait
    start_game(c, ...)         game.start_game, by logic frames
    record(c, play, frames)    a play of tools/emu/plays.py; RAM after every
                               logic frame

Machines (`machine(name)`):

    nes           the NES build in Mesen (tools/emu/retro.py)
    nes-lagfree   the same with Mesen's "overclock after NMI" (LAG_FREE):
                  250 more scanlines of CPU time after each NMI, the picture
                  and the frame rate unchanged, so the frame's work never
                  overruns: the lag-free NES reference
    snes          the SNES port (build/tmnt3-snes.sfc) in snes9x
    snes-bsnes    the same in bsnes
"""
from . import game, plays, retro, snes
from .rom import rom_path

# Mesen's libretro options (Libretro/libretro_core_options.h): "Medium" is
# 250 extra scanlines, "After NMI" puts them after the vblank NMI.
LAG_FREE = {"mesen_overclock": "Medium", "mesen_overclock_type": "After NMI"}

MACHINES = ("nes", "nes-lagfree", "snes", "snes-bsnes")
MAX_STALL = 600          # emulated frames without a logic frame before giving up


def machine(name, rom=None):
    """A fresh Console for one of MACHINES (rom: the NES or SNES ROM)."""
    if name == "nes":
        return retro.Console(rom or rom_path())
    if name == "nes-lagfree":
        return retro.Console(rom or rom_path(), options=LAG_FREE)
    if name == "snes":
        return snes.Console(rom)
    if name == "snes-bsnes":
        return snes.Console(rom, core=snes.BSNES)
    raise ValueError("unknown machine %s (%s)" % (name, ", ".join(MACHINES)))


class Stall(RuntimeError):
    pass


def run_logic(c, n=1, on_frame=None):
    """Runs until the game's frame counter has advanced n times; calls
    on_frame(c) after each emulated frame. Returns the emulated frames run."""
    start = c.frame_count
    last = c.peek(game.GAME_FRAME)
    stall = 0
    while n > 0:
        c.run(1)
        if on_frame:
            on_frame(c)
        now = c.peek(game.GAME_FRAME)
        if now != last:
            last = now
            n -= 1
            stall = 0
        else:
            stall += 1
            if stall > MAX_STALL:
                raise Stall("no logic frame in %d emulated frames (frame %d)" % (MAX_STALL, c.frame_count))
    return c.frame_count - start


def press_logic(c, *names, frames=2, after=0, port=0, on_frame=None):
    """Holds buttons for `frames` logic frames, releases, runs `after` more."""
    c.hold(*names, port=port)
    run_logic(c, frames, on_frame)
    c.hold(port=port)
    run_logic(c, after, on_frame)


def start_game(c, stage=1, players=1, menu=None, max_logic=3000, on_frame=None):
    """game.start_game counted in logic frames: waits for the title menu
    (GAME_MODE 2, GAME_SUBMODE 3) instead of a fixed emulated frame, then
    the same presses, each `frames`/`after` in logic frames."""
    if menu is None:
        menu = 0 if players == 1 else 1
    n = 0
    while not (c.peek(game.GAME_MODE) == 2 and c.peek(game.GAME_SUBMODE) == 3):
        run_logic(c, 1, on_frame)
        n += 1
        if n > max_logic:
            raise Stall("start_game: no title menu in %d logic frames" % max_logic)
    for _ in range(menu):
        press_logic(c, "select", frames=3, after=10, on_frame=on_frame)
    press_logic(c, "start", frames=3, after=200, on_frame=on_frame)
    press_logic(c, "start", frames=3, after=30, on_frame=on_frame)
    if menu:
        press_logic(c, "right", frames=3, after=20, port=1, on_frame=on_frame)
        press_logic(c, "start", frames=3, after=30, port=1, on_frame=on_frame)
    run_logic(c, 30, on_frame)
    i = 0
    while c.peek(game.PLAY_STATE) != game.PLAY_STATE_PLAYING or c.peek(game.GAME_MODE) != 6:
        c.write_ram(game.STAGE, stage - 1)
        if i % 30 == 0:
            press_logic(c, "start", frames=3, on_frame=on_frame)
            i += 3
        else:
            run_logic(c, 1, on_frame)
            i += 1
        if i > max_logic:
            raise Stall("start_game: stage %d not reached (mode %d, state %d)" % (
                stage, c.peek(game.GAME_MODE), c.peek(game.PLAY_STATE)))


class Record:
    """What record() saw: RAM ($0000-$07FF) after every logic frame from
    power-on, and the emulated frames it took."""

    def __init__(self, name):
        self.name = name
        self.ram = []
        self.emulated = 0

    @property
    def logic(self):
        return len(self.ram)

    @property
    def lagged(self):
        """Emulated frames that ran no logic (lagged, or NMI off)."""
        return self.emulated - self.logic


def record(c, play, frames=None, name=""):
    """Runs `play` (tools/emu/plays.py) from power-on with logic-frame
    inputs, up to `frames` game frames of play (default the play's own),
    keeping the RAM after every logic frame."""
    rec = Record(name)
    last = [None]

    def sample(c):
        # a logic frame is complete when its work is done (nmi_busy clear):
        # at the end of the emulated frame it started in, or of a later one
        # if it lagged (the emulated frame ends before the next NMI)
        now = c.peek(game.GAME_FRAME)
        if now != last[0] and not c.peek(game.NMI_BUSY):
            last[0] = now
            rec.ram.append(c.ram(0, 0x800))

    def start(c, stage, players, menu):
        sample(c)
        start_game(c, stage=stage, players=players, menu=menu, on_frame=sample)

    p = play
    if frames is not None:
        p = plays.Play(play.name, play.stage, frames, play.seed, players=play.players,
                       menu=play.menu, stop_at_stage=play.stop_at_stage, aim=play.aim,
                       scroll=play.scroll)
    for _ in plays.run(c, p, every=1 << 30, on_frame=sample, start=start):
        pass
    rec.emulated = c.frame_count
    return rec
