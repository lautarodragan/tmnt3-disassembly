"""Drives the patched Mesen libretro core from Python through ctypes. No
window, no clock.

Adapted from contra3-disassembly's tools/c3emu/retro.py (same owner). The
essentials:

  * `retro_run()` advances exactly one frame; input is sampled per frame, and
    the framebuffer comes out through the video callback. Tests become "run N
    frames holding Start, look at frame N": deterministic and fast.
  * Call order: environment callback BEFORE `retro_init`, every other callback
    AFTER it (RetroArch's order).
  * Answer GET_VARIABLE with each option's default (first value of
    SET_VARIABLES) plus the forced ones in CORE_OPTIONS.
  * GET_LOG_INTERFACE is answered "no": the callback is variadic and ctypes
    cannot build it.

Additions for this project, all through the API our patch adds to the core
(cores/patches/mesen-cdl.patch, Libretro/nescdl_api.inc there):

  * memory: CPU bus, PPU bus, PRG/CHR ROM, internal RAM, PRG RAM,
    nametables, palette, OAM (`read`, `write_ram`, `vram()`, `palette()`,
    `oam()`), the current MMC3 mapping (`mapping()`), CPU registers;
  * the CDL tracer (`cdl_enable`, `cdl_snapshot` -> tools.emu.cdl.Cdl);
  * a write watch over the CPU address space (`watch`, `watch_log`);
  * frame timing (`timing`, `frames()`): CPU cycles per frame, NMIs, and the
    cycles spent in the game's wait-for-NMI loop, for the lag report.

    from tools.emu import retro
    c = retro.Console("rom/tmnt3.nes")
    c.run(600); c.image().save("x.png")
"""
import ctypes
import hashlib
import os
import shutil
import sys
import tempfile
import weakref

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CORES = os.path.join(ROOT, "build", "cores")
MESEN = os.path.join(CORES, "mesen_libretro.so")


def default_core():
    return os.environ.get("TMNT3_CORE") or MESEN


ENV_GET_OVERSCAN = 2
ENV_GET_CAN_DUPE = 3
ENV_GET_SYSTEM_DIRECTORY = 9
ENV_SET_PIXEL_FORMAT = 10
ENV_GET_VARIABLE = 15
ENV_SET_VARIABLES = 16
ENV_GET_VARIABLE_UPDATE = 17
ENV_GET_SAVE_DIRECTORY = 31
PIXEL_FORMATS = {0: "0RGB1555", 1: "XRGB8888", 2: "RGB565"}

CORE_OPTIONS = {
    # Power-on RAM all zeros (Mesen's default, stated so that it stays so):
    # runs are reproducible. No overscan crop: the image is the full 256x240.
    "Mesen": {"mesen_ramstate": "All 0s (Default)",
              "mesen_overscan_left": "None", "mesen_overscan_right": "None",
              "mesen_overscan_up": "None", "mesen_overscan_down": "None",
              "mesen_audio_sample_rate": "48000"},
}

# RETRO_DEVICE_JOYPAD ids (the NES pad uses b, y=?, select, start, d-pad, a).
# Mesen maps libretro B -> NES B and libretro A -> NES A.
BUTTONS = {"b": 0, "y": 1, "select": 2, "start": 3, "up": 4, "down": 5,
           "left": 6, "right": 7, "a": 8, "x": 9, "l": 10, "r": 11}

# the NES pad's buttons in the byte read_joypad_bits builds (8 serial reads,
# the first ends in bit 7)
NES_PAD_BITS = {"a": 0x80, "b": 0x40, "select": 0x20, "start": 0x10,
                "up": 0x08, "down": 0x04, "left": 0x02, "right": 0x01}

MEMORY_SAVE_RAM = 0
MEMORY_SYSTEM_RAM = 2

# retro_nes_read/retro_nes_write spaces
SPACE_CPU, SPACE_PPU, SPACE_PRG, SPACE_CHR, SPACE_RAM, SPACE_WRAM, \
    SPACE_NAMETABLES, SPACE_PALETTE, SPACE_OAM = range(9)

# 2C02 palette used by Mesen's default video filter is not needed here: the
# image comes out of the core already converted to RGB.


class SystemInfo(ctypes.Structure):
    _fields_ = [("library_name", ctypes.c_char_p),
                ("library_version", ctypes.c_char_p),
                ("valid_extensions", ctypes.c_char_p),
                ("need_fullpath", ctypes.c_bool),
                ("block_extract", ctypes.c_bool)]


class Variable(ctypes.Structure):
    _fields_ = [("key", ctypes.c_char_p), ("value", ctypes.c_char_p)]


class GameInfo(ctypes.Structure):
    _fields_ = [("path", ctypes.c_char_p), ("data", ctypes.c_void_p),
                ("size", ctypes.c_size_t), ("meta", ctypes.c_char_p)]


class AvInfo(ctypes.Structure):
    _fields_ = [("base_width", ctypes.c_uint), ("base_height", ctypes.c_uint),
                ("max_width", ctypes.c_uint), ("max_height", ctypes.c_uint),
                ("aspect_ratio", ctypes.c_float),
                ("fps", ctypes.c_double), ("sample_rate", ctypes.c_double)]


# One live Console per core file: libretro cores are process-wide singletons.
_loaded = {}


class Frame:
    """One frame of the timing log (retro_cdl_frames)."""
    __slots__ = ("frame", "cycles", "idle_cycles", "nmi_count", "nmi_pc",
                 "nmi_cycle", "irq_count", "idle_entry")

    def __init__(self, *values):
        for k, v in zip(self.__slots__, values):
            setattr(self, k, v)

    def __repr__(self):
        return "Frame(%s)" % ", ".join("%s=%s" % (k, getattr(self, k)) for k in self.__slots__)


NONE32 = 0xFFFFFFFF


class Console:
    """One emulated NES. Only one live Console per core file per process:
    libretro cores are singletons. Creating a new one deinitialises the
    previous one on the same core."""

    def __init__(self, rom, core=None, options=None, audio=False):
        core = os.path.abspath(core or default_core())
        if not os.path.exists(core):
            raise FileNotFoundError("no libretro core at %s (run `make cores`)" % core)
        prev = _loaded.get(core)
        if prev is not None:
            lib, console = prev
            if console() is not None:
                console().close()
        else:
            lib = ctypes.CDLL(core)
        self.lib = lib
        _loaded[core] = (lib, weakref.ref(self))
        self.core_path = core
        self._closed = False
        self.keep_audio = audio
        self.pixel_format = 0
        self.options = {}
        self.frame = None
        self.frame_count = 0
        self.held = [set(), set()]
        self.pad_names = [(), ()]
        # VERIFY builds (tools/emu/sync.py): where read_joypad_bits takes the
        # pads from (None: the real pads), and what to write there before
        # each emulated frame (pad_source() -> 2 bytes; default pad_bytes())
        self.pad_mailbox = None
        self.pad_source = None
        self.audio = bytearray()

        L = self.lib
        L.retro_get_memory_data.restype = ctypes.c_void_p
        L.retro_get_memory_size.restype = ctypes.c_size_t
        L.retro_serialize_size.restype = ctypes.c_size_t
        L.retro_serialize.restype = ctypes.c_bool
        L.retro_serialize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        L.retro_unserialize.restype = ctypes.c_bool
        L.retro_unserialize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        self.patched = hasattr(L, "retro_cdl_enable")
        if self.patched:
            self._declare_api()

        info = SystemInfo()
        L.retro_get_system_info(ctypes.byref(info))
        self.library = info.library_name.decode()
        self.name = "%s %s" % (self.library, info.library_version.decode())
        self._forced = dict(CORE_OPTIONS.get(self.library, {}), **(options or {}))

        data = open(rom, "rb").read()
        self.rom_data = data
        self.rom_sha1 = hashlib.sha1(data).hexdigest()
        # A private copy in an empty directory: the core may look next to the
        # ROM for saves, IPS patches, HD packs; nothing should be found.
        own_dir = tempfile.mkdtemp(prefix="retro-")
        weakref.finalize(self, shutil.rmtree, own_dir, True)
        path = os.path.join(own_dir, os.path.basename(rom))
        with open(path, "wb") as handle:
            handle.write(data)
        self._directory = ctypes.c_char_p(own_dir.encode())

        self._env = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_uint,
                                     ctypes.c_void_p)(self._on_env)
        self._video = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint,
                                       ctypes.c_uint, ctypes.c_size_t)(self._on_video)
        self._audio = ctypes.CFUNCTYPE(ctypes.c_size_t, ctypes.c_void_p,
                                       ctypes.c_size_t)(self._on_audio)
        self._audio_one = ctypes.CFUNCTYPE(None, ctypes.c_int16,
                                           ctypes.c_int16)(lambda i, d: None)
        self._poll = ctypes.CFUNCTYPE(None)(lambda: None)
        self._state = ctypes.CFUNCTYPE(ctypes.c_int16, ctypes.c_uint,
                                       ctypes.c_uint, ctypes.c_uint,
                                       ctypes.c_uint)(self._on_state)

        L.retro_set_environment(self._env)
        L.retro_init()
        L.retro_set_video_refresh(self._video)
        L.retro_set_audio_sample(self._audio_one)
        L.retro_set_audio_sample_batch(self._audio)
        L.retro_set_input_poll(self._poll)
        L.retro_set_input_state(self._state)

        self._buf = ctypes.create_string_buffer(data, len(data))
        game = GameInfo(path.encode(),
                        None if info.need_fullpath
                        else ctypes.cast(self._buf, ctypes.c_void_p),
                        len(data), None)
        # Silence the core's printf()s on load: fd 1 (not sys.stdout), and
        # flush libc's buffer before restoring it.
        libc = ctypes.CDLL(None)
        saved = os.dup(1)
        devnull = os.open(os.devnull, os.O_WRONLY)
        sys.stdout.flush()
        os.dup2(devnull, 1)
        try:
            loaded = L.retro_load_game(ctypes.byref(game))
        finally:
            libc.fflush(None)
            os.dup2(saved, 1)
            os.close(devnull)
            os.close(saved)
        if not loaded:
            raise RuntimeError("the core could not load %s" % rom)

    def _declare_api(self):
        L = self.lib
        u32p = ctypes.POINTER(ctypes.c_uint32)
        L.retro_cdl_enable.restype = ctypes.c_uint32
        for fn in ("retro_cdl_prg_a", "retro_cdl_prg_b", "retro_cdl_chr",
                   "retro_cdl_ram", "retro_cdl_wram", "retro_cdl_readers"):
            getattr(L, fn).restype = ctypes.c_void_p
        for fn in ("retro_cdl_flows", "retro_cdl_xdata", "retro_cdl_contexts",
                   "retro_cdl_watch_log", "retro_cdl_frames"):
            getattr(L, fn).restype = ctypes.c_size_t
            getattr(L, fn).argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        L.retro_cdl_stat.restype = ctypes.c_uint64
        L.retro_cdl_watch.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int]
        L.retro_cdl_idle_range.argtypes = [ctypes.c_int, ctypes.c_uint32, ctypes.c_uint32]
        L.retro_nes_read.restype = ctypes.c_size_t
        L.retro_nes_read.argtypes = [ctypes.c_int, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t]
        L.retro_nes_write.restype = ctypes.c_size_t
        L.retro_nes_write.argtypes = [ctypes.c_int, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
        L.retro_cdl_sizes.argtypes = [u32p]
        L.retro_nes_regs.argtypes = [u32p]
        L.retro_nes_mapping.argtypes = [ctypes.POINTER(ctypes.c_int32)]

    def close(self):
        if not self._closed:
            self._closed = True
            if self.patched:
                # the tracer is process-wide state of the core: leave it off
                self.lib.retro_cdl_enable(0)
                self.lib.retro_cdl_timing(0)
                self.lib.retro_cdl_watch(0, 0x10000, 0)
                self.lib.retro_cdl_watch_clear()
                self.lib.retro_cdl_frames_clear()
                self.lib.retro_cdl_clear()
            self.lib.retro_unload_game()
            self.lib.retro_deinit()

    # -- callbacks ---------------------------------------------------------

    def _on_env(self, cmd, data):
        if cmd == ENV_SET_VARIABLES and data:
            arr = ctypes.cast(data, ctypes.POINTER(Variable))
            i = 0
            while arr[i].key:
                text = arr[i].value.decode()
                default = text.split(";", 1)[-1].strip().split("|")[0].strip()
                self.options[arr[i].key.decode()] = default
                i += 1
            self.options.update(self._forced)
            return True
        if cmd == ENV_GET_VARIABLE and data:
            var = ctypes.cast(data, ctypes.POINTER(Variable))
            key = var[0].key.decode() if var[0].key else ""
            if key not in self.options:
                return False
            self._alive = getattr(self, "_alive", {})
            self._alive[key] = self.options[key].encode()
            var[0].value = self._alive[key]
            return True
        if cmd == ENV_GET_VARIABLE_UPDATE and data:
            ctypes.cast(data, ctypes.POINTER(ctypes.c_bool))[0] = False
            return True
        if cmd == ENV_SET_PIXEL_FORMAT:
            self.pixel_format = ctypes.cast(data, ctypes.POINTER(ctypes.c_int))[0]
            return self.pixel_format in PIXEL_FORMATS
        if cmd in (ENV_GET_OVERSCAN, ENV_GET_CAN_DUPE):
            ctypes.cast(data, ctypes.POINTER(ctypes.c_bool))[0] = True
            return True
        if cmd in (ENV_GET_SYSTEM_DIRECTORY, ENV_GET_SAVE_DIRECTORY) and data:
            ctypes.cast(data, ctypes.POINTER(ctypes.c_char_p))[0] = self._directory
            return True
        return False

    def _on_video(self, data, w, h, pitch):
        if data:
            self.frame = (ctypes.string_at(data, pitch * h), w, h, pitch)
        self.frame_count += 1

    def _on_audio(self, data, frames):
        if data and self.keep_audio:
            self.audio += ctypes.string_at(data, frames * 4)
        return frames

    def _on_state(self, port, device, index, ident):
        if port < 2 and device == 1 and ident in self.held[port]:
            return 1
        return 0

    # -- control -----------------------------------------------------------

    def hold(self, *names, port=0):
        """Buttons held from now on (replaces the previous set)."""
        self.held[port] = {BUTTONS[n] for n in names}
        self.pad_names[port] = tuple(names)

    def pad_bytes(self):
        """The held buttons of both pads as the NES's serial read leaves them
        (A in bit 7 ... Right in bit 0): what a VERIFY build's mailbox gets."""
        return bytes(sum(NES_PAD_BITS.get(n, 0) for n in set(self.pad_names[p])) for p in (0, 1))

    def run(self, frames=1):
        for _ in range(frames):
            if self.pad_mailbox is not None:
                self.write_ram(self.pad_mailbox, self.pad_source() if self.pad_source else self.pad_bytes())
            self.lib.retro_run()

    def press(self, *names, frames=2, after=0, port=0):
        """Hold buttons for `frames` frames, release, then run `after` more."""
        self.hold(*names, port=port)
        self.run(frames)
        self.hold(port=port)
        self.run(after)

    def reset(self):
        self.lib.retro_reset()

    # -- save states ---------------------------------------------------------

    def save_state(self):
        size = self.lib.retro_serialize_size()
        buf = ctypes.create_string_buffer(size)
        if not self.lib.retro_serialize(buf, size):
            raise RuntimeError("retro_serialize failed")
        return buf.raw

    def load_state(self, blob):
        buf = ctypes.create_string_buffer(blob, len(blob))
        if not self.lib.retro_unserialize(buf, len(blob)):
            raise RuntimeError("retro_unserialize failed")

    # -- memory --------------------------------------------------------------

    def _need_patch(self):
        if not self.patched:
            raise RuntimeError("%s is not the patched core (cores/build.sh)" % self.core_path)

    def read(self, space, address=0, length=1):
        """Bytes of a memory space (SPACE_*), without side effects."""
        self._need_patch()
        buf = ctypes.create_string_buffer(length)
        n = self.lib.retro_nes_read(space, address, buf, length)
        return buf.raw[:n]

    def ram(self, address=0, length=None):
        """Internal RAM ($0000-$07FF)."""
        if length is None:
            length = 0x800 - address
        if self.patched:
            return self.read(SPACE_RAM, address, length)
        base = self.lib.retro_get_memory_data(MEMORY_SYSTEM_RAM)
        return ctypes.string_at(base + address, length)

    def peek(self, address):
        """One byte of the CPU bus (no side effects); RAM for < $0800."""
        if address < 0x800:
            return self.ram(address, 1)[0]
        return self.read(SPACE_CPU, address, 1)[0]

    def peek16(self, address):
        lo, hi = self.peek(address), self.peek(address + 1)
        return lo | hi << 8

    def write_ram(self, address, data):
        """Pokes internal RAM ($0000-$07FF, mirrors folded) or PRG RAM
        ($6000-$7FFF)."""
        if isinstance(data, int):
            data = bytes([data])
        data = bytes(data)
        if 0x6000 <= address < 0x8000:
            self._need_patch()
            self.lib.retro_nes_write(SPACE_WRAM, address - 0x6000, data, len(data))
            return
        address &= 0x7FF
        if address + len(data) > 0x800:
            raise ValueError("write past the end of RAM")
        if self.patched:
            self.lib.retro_nes_write(SPACE_RAM, address, data, len(data))
        else:
            base = self.lib.retro_get_memory_data(MEMORY_SYSTEM_RAM)
            ctypes.memmove(base + address, data, len(data))

    def prg(self):
        return self.read(SPACE_PRG, 0, 0x100000)

    def chr(self):
        return self.read(SPACE_CHR, 0, 0x100000)

    def ppu_bus(self, address=0, length=0x4000):
        """The PPU's view: pattern tables as mapped now, nametables, palette."""
        return self.read(SPACE_PPU, address, length)

    def vram(self):
        """Nametable RAM (CIRAM, 2 KB; more with four-screen mappers)."""
        return self.read(SPACE_NAMETABLES, 0, 0x1000)

    def palette(self):
        return self.read(SPACE_PALETTE, 0, 0x20)

    def oam(self):
        return self.read(SPACE_OAM, 0, 0x100)

    def mapping(self):
        """{'prg': [PRG ROM offset at $8000, $A000, $C000, $E000],
            'chr': [CHR ROM offset of the 1 KB windows $0000..$1C00]}
        (-1 where the window is not ROM)."""
        self._need_patch()
        out = (ctypes.c_int32 * 12)()
        self.lib.retro_nes_mapping(out)
        return {"prg": list(out[:4]), "chr": list(out[4:])}

    def regs(self):
        self._need_patch()
        out = (ctypes.c_uint32 * 12)()
        self.lib.retro_nes_regs(out)
        names = ("pc", "a", "x", "y", "sp", "ps")
        r = dict(zip(names, out[:6]))
        r["cycles"] = out[6] | out[7] << 32
        r["scanline"], r["ppu_cycle"], r["ppu_frame"] = out[8], out[9], out[10]
        return r

    # -- video / audio ------------------------------------------------------------

    def image(self):
        """The last frame as a PIL image, RGB (256x240)."""
        data, w, h, pitch = self.frame
        if self.pixel_format == 1:
            img = Image.frombuffer("RGBX", (pitch // 4, h), data, "raw", "BGRX", 0, 1)
            img = img.convert("RGB")
        else:
            mode = "BGR;16" if self.pixel_format == 2 else "BGR;15"
            img = Image.frombuffer("RGB", (pitch // 2, h), data, "raw", mode, 0, 1)
        return img.crop((0, 0, w, h))

    def take_audio(self):
        """Interleaved stereo s16 samples since the last call (needs audio=True)."""
        data = bytes(self.audio)
        self.audio.clear()
        return data

    # -- CDL tracer ---------------------------------------------------------------

    def cdl_enable(self, on=True):
        self._need_patch()
        size = self.lib.retro_cdl_enable(1 if on else 0)
        if on and not size:
            raise RuntimeError("CDL: no ROM loaded")
        return size

    def cdl_clear(self):
        self.lib.retro_cdl_clear()

    def _records(self, fn, width):
        n = fn(None, 0)
        buf = (ctypes.c_uint32 * (width * n + 1))()
        fn(buf, n)
        return [tuple(buf[width * i:width * i + width]) for i in range(n)]

    def cdl_snapshot(self):
        """Copies everything the tracer recorded into a tools.emu.cdl.Cdl."""
        from .cdl import Cdl
        L = self.lib
        sizes = (ctypes.c_uint32 * 2)()
        L.retro_cdl_sizes(sizes)
        prg, chr_ = sizes[0], sizes[1]
        if not prg:
            raise RuntimeError("CDL was never enabled")
        cdl = Cdl(prg, chr_, self.rom_data)
        cdl.prg_a[:] = ctypes.string_at(L.retro_cdl_prg_a(), prg)
        cdl.prg_b[:] = ctypes.string_at(L.retro_cdl_prg_b(), prg)
        if chr_:
            cdl.chr[:] = ctypes.string_at(L.retro_cdl_chr(), chr_)
        cdl.ram[:] = ctypes.string_at(L.retro_cdl_ram(), 0x800)
        cdl.wram[:] = ctypes.string_at(L.retro_cdl_wram(), 0x2000)
        readers = (ctypes.c_uint32 * prg).from_address(L.retro_cdl_readers())
        cdl.readers = list(readers)
        for kind, src, dst, ptr, lo, hi in self._records(L.retro_cdl_flows, 6):
            cdl.add_flow(kind, src, dst, None if ptr == NONE32 else ptr, lo | hi << 32)
        for loc, bank, lo, hi in self._records(L.retro_cdl_xdata, 4):
            cdl.add_xdata(loc, bank, lo | hi << 32)
        for banks, lo, hi in self._records(L.retro_cdl_contexts, 3):
            cdl.add_context(banks, lo | hi << 32)
        if hasattr(L, "retro_cdl_context_use"):     # cores/patches/mesen-windows.patch
            L.retro_cdl_context_use.restype = ctypes.c_size_t
            L.retro_cdl_context_use.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            for banks, use in self._records(L.retro_cdl_context_use, 2):
                cdl.add_context_use(banks, use)
        cdl.stats = {"rom_instructions": L.retro_cdl_stat(0),
                     "ram_instructions": L.retro_cdl_stat(1),
                     "wram_instructions": L.retro_cdl_stat(2),
                     "other_instructions": L.retro_cdl_stat(3)}
        return cdl

    # -- write watch ----------------------------------------------------------------

    def watch(self, address, length=1, on=True):
        """Log every CPU write to [address, address+length) of the CPU
        address space (RAM, PRG RAM, PPU/APU registers, mapper registers)."""
        self._need_patch()
        self.lib.retro_cdl_watch(address, length, 1 if on else 0)

    def watch_reads(self, address, length=1, on=True):
        """Log CPU data reads of [address, address+length) too (PPUSTATUS,
        PPUDATA ...; cores/patches/mesen-windows.patch). watch_log(reads=True)
        returns them."""
        self._need_patch()
        L = self.lib
        L.retro_cdl_watch_reads.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int]
        L.retro_cdl_watch_reads(address, length, 1 if on else 0)

    def watch_irqs(self, on=True):
        """Log interrupts in the watch too (cores/patches/mesen-windows.patch):
        records with address $FFFA (NMI) or $FFFE (IRQ); see watch_events."""
        self._need_patch()
        L = self.lib
        L.retro_cdl_watch_irqs.argtypes = [ctypes.c_int]
        L.retro_cdl_watch_irqs(1 if on else 0)

    def watch_log(self, clear=True, reads=False):
        """[(pc, pc_loc, address, value, frame, dummy)] of the writes since
        the last call. pc_loc is the PRG ROM offset of the writing
        instruction (see docs/cdl-format.md, "locations"). With reads=True,
        the reads (watch_reads) too, in order, and each record has a 7th
        field: True for a read (its value is 0, unknown)."""
        L = self.lib
        recs = self._records(L.retro_cdl_watch_log, 5)
        if clear:
            L.retro_cdl_watch_clear()
        if reads:
            return [(pc, loc, addr & 0xFFFF, value, frame, bool(addr >> 16 & 1), bool(addr >> 17 & 1))
                    for pc, loc, addr, value, frame in recs if not addr >> 18 & 1]
        return [(pc, loc, addr & 0xFFFF, value, frame, bool(addr >> 16 & 1))
                for pc, loc, addr, value, frame in recs if not addr >> 17 & 3]

    def watch_events(self, clear=True):
        """Every record since the last call, in order, as
        (kind, address, value, scanline, cycle, pc): kind "w" write, "r" read
        (watch_reads), "irq" / "nmi" (watch_irqs; address $FFFE / $FFFA);
        scanline -1 is the pre-render line, 0-239 the picture, 240- vblank.
        Dummy writes are left out."""
        L = self.lib
        L.retro_cdl_watch_log_beam.restype = ctypes.c_size_t
        L.retro_cdl_watch_log_beam.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        recs = self._records(L.retro_cdl_watch_log_beam, 6)
        if clear:
            L.retro_cdl_watch_clear()
        out = []
        for pc, loc, addr, value, frame, beam in recs:
            if addr >> 16 & 1:
                continue
            kind = "nmi" if addr >> 18 & 1 and addr & 0xFFFF == 0xFFFA else \
                "irq" if addr >> 18 & 1 else "r" if addr >> 17 & 1 else "w"
            out.append((kind, addr & 0xFFFF, value, (beam >> 16) - 1, beam & 0xFFFF, pc))
        return out

    # -- frame timing -----------------------------------------------------------------

    def timing(self, on=True, idle=()):
        """Per-frame timing on/off. `idle`: up to 4 (lo, hi) CPU address
        ranges of the game's wait-for-NMI loop; cycles spent executing there
        are counted as idle."""
        self._need_patch()
        for i in range(4):
            lo, hi = idle[i] if i < len(idle) else (0, 0)
            self.lib.retro_cdl_idle_range(i, lo, hi)
        self.lib.retro_cdl_timing(1 if on else 0)

    def frames(self, clear=True):
        """[Frame] since the last call, one per retro_run()."""
        L = self.lib
        recs = self._records(L.retro_cdl_frames, 8)
        if clear:
            L.retro_cdl_frames_clear()
        return [Frame(*r) for r in recs]
