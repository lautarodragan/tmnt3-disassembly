"""The cycle profiler of the patched core (cores/patches/mesen-profile.patch,
Core/NesProf.h there), from Python.

    from tools.emu import prof, retro
    c = retro.Console(rom)
    p = prof.Profiler(c)
    p.enable(); c.run(600); data = p.collect()

Exact, not sampled: every instruction's cycles go to its location (flat)
and to the routine on top of a shadow call stack that follows S (self);
every frame end adds inclusive cycles to its (caller, callee) edge. Cycles
of interrupts nested in a frame are not included in it: they are on their
own edges from the pseudo caller INTR. DMC DMA stalls and OAM DMA are
inside the cycles of the instruction that suffered them.

Bins: 0 = outside an NMI run (the main program), 1 = NMI runs that ended
before the next NMI, 2 = lagged runs (the next NMI came first). A run is a
top-level NMI frame from its first cycle to its RTI; the game does all its
work there (tools/emu/game.py).

Locations: 0 .. prg-1 PRG ROM offset, prg + address for code outside PRG
ROM, prg + 0x10000 + 0 MAIN (no frame), + 1 INTR (caller of interrupts).
"""
import ctypes

import numpy as np

BINS = ("main", "ok", "lagged")


class Profile:
    """What the profiler collected (numpy arrays indexed by location)."""

    def __init__(self, prg, size):
        self.prg = prg
        self.size = size
        self.MAIN = prg + 0x10000
        self.INTR = self.MAIN + 1
        self.flat = []        # per bin: cycles per location
        self.count = []       # per bin: instructions executed per location
        self.self_ = []       # per bin: self cycles per routine entry
        self.edges = []       # per bin: {(caller, callee): [cycles, calls]}
        self.stats = []       # per bin: {"cycles", "dmc", "runs"}
        self.runs = None      # record array, one per run: frame (core's frame counter),
                              # cycles (wall), lagged, nested (cycles of nested
                              # interrupts), dmc (DMC fetches), nmis, nested_nmi
                              # (cycles of the nested NMIs: the short path)
        self.runlog = None    # structured array: run depth caller callee cycles


class Profiler:
    def __init__(self, console):
        self.c = console
        L = self.L = console.lib
        if not hasattr(L, "retro_prof_enable"):
            raise RuntimeError("%s has no profiler (cores/patches/mesen-profile.patch; make cores)"
                               % console.core_path)
        u64p = ctypes.POINTER(ctypes.c_uint64)
        L.retro_prof_size.restype = ctypes.c_uint32
        L.retro_prof_flat.argtypes = [ctypes.c_int, u64p, u64p]
        L.retro_prof_self.argtypes = [ctypes.c_int, u64p]
        for fn in ("retro_prof_edges",):
            getattr(L, fn).restype = ctypes.c_size_t
            getattr(L, fn).argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
        for fn in ("retro_prof_runs", "retro_prof_runlog"):
            getattr(L, fn).restype = ctypes.c_size_t
            getattr(L, fn).argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        L.retro_prof_stats.argtypes = [u64p]
        # the profiler is process-wide state of the core: a new Profiler
        # starts empty, and off
        L.retro_prof_enable(1)
        L.retro_prof_clear()
        L.retro_prof_enable(0)

    def enable(self, on=True, log_depth=2):
        """On: collect from the next NMI. Off: drops a run in progress."""
        self.L.retro_prof_log_depth(log_depth)
        self.L.retro_prof_enable(1 if on else 0)

    def clear(self):
        self.L.retro_prof_clear()

    def run_count(self):
        return self.L.retro_prof_runs(None, 0)

    def _u32(self, fn, width, *args):
        n = fn(*(args + (None, 0)))
        buf = np.zeros(width * n + 1, dtype=np.uint32)
        fn(*(args + (buf.ctypes.data_as(ctypes.c_void_p), n)))
        return buf[:width * n].reshape(n, width)

    def collect(self):
        L = self.L
        size = L.retro_prof_size()
        sizes = (ctypes.c_uint32 * 2)()
        L.retro_cdl_sizes(sizes)
        prg = size - 0x10000 - 4
        p = Profile(prg, size)
        u64p = ctypes.POINTER(ctypes.c_uint64)
        st = np.zeros(9, dtype=np.uint64)
        L.retro_prof_stats(st.ctypes.data_as(u64p))
        for b in range(3):
            flat = np.zeros(size, dtype=np.uint64)
            cnt = np.zeros(size, dtype=np.uint64)
            slf = np.zeros(size, dtype=np.uint64)
            L.retro_prof_flat(b, flat.ctypes.data_as(u64p), cnt.ctypes.data_as(u64p))
            L.retro_prof_self(b, slf.ctypes.data_as(u64p))
            p.flat.append(flat)
            p.count.append(cnt)
            p.self_.append(slf)
            e = self._u32(L.retro_prof_edges, 6, b).astype(np.uint64)
            p.edges.append({(int(r[0]), int(r[1])): [int(r[2] | r[3] << 32), int(r[4] | r[5] << 32)]
                            for r in e})
            p.stats.append({"cycles": int(st[3 * b]), "dmc": int(st[3 * b + 1]),
                            "runs": int(st[3 * b + 2])})
        runs = self._u32(L.retro_prof_runs, 8)
        p.runs = np.rec.fromarrays(runs.T if len(runs) else np.zeros((8, 0), np.uint32),
                                   names="frame,cycles,lagged,nested,dmc,nmis,nested_nmi,reserved")
        log = self._u32(L.retro_prof_runlog, 5)
        p.runlog = np.rec.fromarrays(log.T if len(log) else np.zeros((5, 0), np.uint32),
                                     names="run,depth,caller,callee,cycles")
        return p
