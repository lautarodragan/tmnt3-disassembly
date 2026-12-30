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
    snes-lagfree  the SNES build in snes9x with its CPU overclocked ("max"):
                  no lagged frame where the NES lag-free machine has none
"""
import os

from . import game, plays, retro, snes
from .rom import rom_path

# Mesen's libretro options (Libretro/libretro_core_options.h): "Medium" is
# 250 extra scanlines, "After NMI" puts them after the vblank NMI.
LAG_FREE = {"mesen_overclock": "Medium", "mesen_overclock_type": "After NMI"}

MACHINES = ("nes", "nes-lagfree", "snes", "snes-bsnes", "snes-lagfree")
SNES_LAG_FREE = {"snes9x_overclock_cycles": "max"}

# VERIFY builds (docs/snes-port.md 5.2, snes/runtime/verify.asm): the RNG
# comes from a mailbox the harness writes before each logic frame. NES
# build: $6000-$6001 (the MMC3's PRG RAM, unused by the game); SNES build:
# the runtime's rt_verify_rng (its address from build/tmnt3-snes.lbl).
NES_RNG_MAILBOX = 0x6000
NES_PAD_MAILBOX = 0x6002   # VERIFY_PAD_MAILBOX (src/nes.inc): pad 1, pad 2
SNES_LABELS = os.path.join(retro.ROOT, "build", "tmnt3-snes.lbl")


def rng_value(i):
    """The RNG fed to logic frame i (counted from power-on) of both machines:
    any fixed sequence works, the same on both is what matters."""
    v = (i * 40503 + 12345) & 0xFFFF
    return v ^ (v >> 7) or 1


def _snes_label(name, labels):
    for line in open(labels):
        t = line.split()
        if len(t) == 3 and t[2].lstrip(".") == name:
            return int(t[1], 16) & 0x1FFFF
    raise RuntimeError("no %s in %s (make snes)" % (name, labels))


def mailbox_address(c, labels=SNES_LABELS):
    """Where `c`'s VERIFY build takes the RNG from: (address, is_snes)."""
    if isinstance(c, snes.Console):
        return _snes_label("rt_verify_rng", labels), True
    return NES_RNG_MAILBOX, False


def pad_mailbox_address(c, labels=SNES_LABELS):
    """Where `c`'s VERIFY build takes the pads from (read_joypad_bits)."""
    if isinstance(c, snes.Console):
        return _snes_label("rt_verify_pads", labels)
    return NES_PAD_MAILBOX


class Feeder:
    """The VERIFY mailboxes of console c, by logic frame: call it after
    every emulated frame. The RNG gets rng_value(i) for the next logic frame
    i to start; the pads get, before each emulated frame (c.pad_source), the
    buttons held when the harness first wrote them for logic frame i, kept
    for that logic frame however many emulated frames it waits (a lagging
    frame: the play may change its buttons meanwhile). on_start(i) is called
    when logic frame i has started."""

    def __init__(self, c, on_start=None):
        self.c = c
        self.rng_address, _ = mailbox_address(c)
        self.started = 0
        self.last = c.peek(game.GAME_FRAME)
        self.pads = {}
        self.on_start = on_start
        c.pad_mailbox = pad_mailbox_address(c)
        c.pad_source = self.pad_source
        self()

    def _advance(self):
        now = self.c.peek(game.GAME_FRAME)
        if now != self.last:
            jump = (now - self.last) & 0xFF > 4
            self.last = now
            if jump and not self.started:
                # (the game clearing the RAM at power-on: the SNES's starts
                # at $55, the NES's at 0; record() counts from its first
                # sample, after it)
                return
            if self.on_start:
                self.on_start(self.started)
            self.started += 1

    def pad_source(self):
        self._advance()
        if self.started not in self.pads:
            self.pads[self.started] = self.c.pad_bytes()
        return self.pads[self.started]

    def __call__(self):
        self._advance()
        rng_mailbox(self.c, rng_value(self.started), self.rng_address)


def rng_mailbox(c, value, address):
    """Writes the next logic frame's RNG (random_hi, random_lo) to the mailbox."""
    c.write_ram(address, bytes([value >> 8 & 0xFF, value & 0xFF]))
MAX_STALL = 600          # emulated frames without a logic frame before giving up


def machine(name, rom=None):
    """A fresh Console for one of MACHINES (rom: the NES or SNES ROM)."""
    if name == "nes":
        return retro.Console(rom or rom_path())
    if name == "nes-lagfree":
        return retro.Console(rom or rom_path(), options=LAG_FREE)
    if name == "snes":
        return snes.Console(rom)
    if name == "snes-lagfree":
        return snes.Console(rom, options=SNES_LAG_FREE)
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
        self.index = []         # each RAM's logic frame (counted from power-on): a
                                # logic frame that ends in the same emulated frame
                                # as the next begins (back-to-back lagging ones)
                                # is not sampled, so the lists can have gaps
        self.rng = []           # VERIFY: the mailbox values fed
        self.emulated = 0

    @property
    def logic(self):
        return len(self.ram)

    @property
    def lagged(self):
        """Emulated frames that ran no logic (lagged, or NMI off)."""
        return self.emulated - self.logic


def record(c, play, frames=None, name="", verify=False):
    """Runs `play` (tools/emu/plays.py) from power-on with logic-frame
    inputs, up to `frames` game frames of play (default the play's own),
    keeping the RAM after every logic frame. verify: the machine runs a
    VERIFY build; the RNG mailbox gets rng_value(i) before logic frame i
    and the pad mailbox the buttons of logic frame i (Feeder)."""
    rec = Record(name)
    last = [None]
    feed = None
    if verify:
        # the RNG and the pads for the next logic frame to start (it copies
        # the mailboxes at its start)
        feed = Feeder(c, on_start=lambda i: rec.rng.append(rng_value(i)))

    seen = [c.peek(game.GAME_FRAME), 0]     # the counter's last value, logic frames since

    def sample(c):
        # a logic frame is complete when its work is done (nmi_busy clear):
        # at the end of the emulated frame it started in, or of a later one
        # if it lagged (the emulated frame ends before the next NMI)
        now = c.peek(game.GAME_FRAME)
        step = (now - seen[0]) & 0xFF
        seen[1] += step if step <= 4 else 1     # (a jump: the RAM cleared, one frame)
        seen[0] = now
        if now != last[0] and not c.peek(game.NMI_BUSY):
            last[0] = now
            rec.ram.append(c.ram(0, 0x800))
            rec.index.append(seen[1])
        if feed:
            feed()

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
