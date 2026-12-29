"""The harness and the core patch: memory access, save states, CDL, write
watch, frame timing. Facts about the game used here are documented in
tools/emu/game.py."""
import pytest

from tools.emu import game, retro
from tools.emu.cdl import Cdl


@pytest.fixture
def console(rom, core):
    c = retro.Console(rom, core=core)
    yield c
    c.close()


def test_memory_spaces(console):
    c = console
    c.run(60)
    data = c.rom_data
    assert c.prg()[:16] == data[16:32]
    assert len(c.prg()) == 0x40000 and len(c.chr()) == 0x40000
    assert c.chr()[:16] == data[16 + 0x40000:16 + 0x40000 + 16]
    # the fixed banks: $E000-$FFFF is the last 8 KB of PRG (vectors)
    assert c.read(retro.SPACE_CPU, 0xFFFA, 6) == data[16 + 0x3FFFA:16 + 0x40000]
    m = c.mapping()
    assert m["prg"][0] == 0x3C000 and m["prg"][3] == 0x3E000
    assert len(c.ram()) == 0x800 and len(c.oam()) == 0x100 and len(c.palette()) == 0x20
    assert len(c.vram()) >= 0x800


def test_poke_and_state(console):
    c = console
    c.run(game.FRAME_TITLE)
    blob = c.save_state()
    c.write_ram(0x0700, b"\x12\x34")
    assert c.ram(0x0700, 2) == b"\x12\x34"
    c.run(30)
    after = c.image().tobytes()
    c.load_state(blob)
    c.write_ram(0x0700, b"\x12\x34")
    c.run(30)
    assert c.image().tobytes() == after


def test_cdl_basics(console):
    c = console
    c.cdl_enable()
    c.cdl_clear()
    c.run(game.FRAME_TITLE + 200)
    cdl = c.cdl_snapshot()
    reset = 0x3F7A8          # $F7A8, the reset vector's target
    nmi = 0x3F814            # $F814
    assert cdl.prg_a[nmi] & Cdl.A_OPCODE and cdl.prg_a[nmi] & Cdl.A_ENTRY
    assert cdl.prg_a[reset] & Cdl.A_ENTRY
    assert cdl.prg_b[nmi] & Cdl.B_WE000
    # vectors read as pointers
    assert cdl.prg_b[0x3FFFA] & Cdl.B_PTRTAB
    # the jump-table dispatcher $8283 jumps through ($000A)
    kinds = {(k, s) for (k, s, d, p) in cdl.flows}
    assert any(k == 1 and s & 0xFFFFFF == 0x3C295 for k, s in kinds)
    cov = cdl.coverage()
    assert cov["code"] > 1000 and cov["chr_bg"] > 1000 and cov["chr_sprite"] > 100
    # NMIs are logged as flows into the handler
    assert any(k == 3 for k, s in kinds)


def test_watch_nmi_busy(console):
    """The NMI handler sets the busy flag at $F820 (INC $24) and clears it
    at $F860 (STA $24)."""
    c = console
    c.run(100)
    c.watch(game.NMI_BUSY)
    c.run(3)
    log = c.watch_log()
    pcs = {pc for pc, loc, addr, value, frame, dummy in log}
    assert pcs == {0xF820, 0xF860}
    assert all(addr == game.NMI_BUSY for _, _, addr, _, _, _ in log)


def test_timing(console):
    c = console
    c.timing(True, idle=[game.IDLE_LOOP])
    c.run(game.FRAME_TITLE)
    frames = c.frames()
    assert len(frames) == game.FRAME_TITLE
    f = frames[-1]
    assert 29000 < f.cycles < 30500           # NTSC: 29780.5 cycles per frame
    assert f.nmi_count == 1
    lo, hi = game.IDLE_LOOP
    assert lo <= f.nmi_pc <= hi                # the title does not lag
    assert 0 < f.idle_cycles < f.cycles


def test_start_game_2p(console):
    c = console
    game.start_game(c, stage=2, players=2)
    assert c.peek(game.STAGE) == 1
    assert c.peek(game.LIVES_P1) == 3 and c.peek(game.LIVES_P2) == 3
    assert c.peek(game.HP_P1) == game.HP_FULL and c.peek(game.HP_P2) == game.HP_FULL
