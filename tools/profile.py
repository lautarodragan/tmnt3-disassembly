"""Cycle profile of a play: where the CPU time of the NMI handler goes.

    python3 -m tools.profile                    # stage2_2p and stage2 -> out/profile/
    python3 -m tools.profile stage2_2p --frames 3000
    python3 -m tools.profile --docs             # also docs/profile/<play>.md

The patched core's profiler (tools/emu/prof.py, Core/NesProf.h in
cores/patches/mesen-profile.patch) counts the exact cycles of every
instruction and follows the call stack, so every number here is a cycle
count, not a sample. Only the play's own stage is profiled (game.PLAY_STATE
14, game.STAGE = the play's stage); the profiler is off elsewhere.

A *run* is one execution of the NMI handler's full path (the frame's game
logic), from the NMI to its RTI. A run is *lagged* when the next NMI came
before it ended (that NMI took the short path and the frame repeated). The
budget of a run is one frame: 29781 CPU cycles (NTSC: 341 x 262 / 3).

Names come from the ld65 debug info of the current source (ca65 -g, linked
into out/profile/; the ROM it links must be the matching one), so they
follow the renames in src/. A routine is a JSR target or an interrupt
handler as the profiler saw it; its *self* cycles are those executed with
it on top of the call stack, *inclusive* adds its callees (not the
interrupts that happened meanwhile, which are counted on their own).
"""
import argparse
import bisect
import collections
import hashlib
import json
import os
import re
import subprocess
import sys
import time

import numpy as np

from tools.emu import game, plays, prof, retro
from tools.emu.rom import rom_path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PLAYS = ["stage2_2p", "stage2"]
FRAME_CYCLES = 29781          # NTSC CPU cycles per frame (29780.67)
# What-if scenarios (bank:addr of a routine = percent of its inclusive
# cycles in each run saved, or a number of cycles per run), see
# docs/profile-stage2.md for where the numbers come from.
DEFAULT_WHATIF = [
    "sprite builder -20%:1E:9300=20%",
    "sprite builder -20%, joypads -190, game logic -5%:1E:9300=20%,1F:F8E8=190,1E:8000=5%",
    "sprite builder -35%, joypads -380, game logic -20%, sound -15%:"
    "1E:9300=35%,1F:F8E8=380,1E:8000=20%,1E:9155=15%",
    # a CPU 1.4x / 1.7x as fast (SNES SlowROM / FastROM, roughly), raster
    # splits by HDMA (no IRQ time) and the joypads read by the hardware
    "CPU x1.4, no raster IRQs, no joypad loop:speed=1.4,noirq,1F:F8E8=760",
    "CPU x1.7, no raster IRQs, no joypad loop:speed=1.7,noirq,1F:F8E8=760",
]
TREE_MIN = 150               # cycles per run: smaller subtrees are not shown
TREE_DEPTH = 8
OAM_BASE = 0x0200             # the game's OAM buffer (STA OAMDMA with #$02 at the NMI)


# --- names -------------------------------------------------------------------

class Symbols:
    """ROM offset -> label, from an ld65 debug file."""

    def __init__(self, dbg_path):
        segs, syms = {}, []
        for line in open(dbg_path):
            kind, _, rest = line.rstrip("\n").partition("\t")
            if kind not in ("seg", "sym"):
                continue
            f = dict(re.findall(r'(\w+)=("[^"]*"|[^,]*)', rest))
            if kind == "seg" and "ooffs" in f:
                segs[f["id"]] = (int(f["start"], 16), int(f["size"], 16), int(f["ooffs"]) - 16)
            elif kind == "sym" and f.get("type") == "lab" and "seg" in f:
                syms.append((f["seg"], int(f["val"], 16), f["name"].strip('"')))
        self.by_off = {}
        for seg, val, name in syms:
            if seg not in segs:
                continue
            start, size, ooffs = segs[seg]
            if not (start <= val < start + size) or ooffs < 0:
                continue
            off = ooffs + val - start
            # prefer a routine-looking name over a local branch label
            if off not in self.by_off or self.by_off[off].startswith(("loc_", "@")):
                self.by_off[off] = name
        self.offs = sorted(self.by_off)
        self.home = {}                   # 8 KB bank -> CPU address of its first byte
        for start, size, ooffs in segs.values():
            if size == 0x2000 and ooffs >= 0:
                self.home[ooffs >> 13] = start

    def cpu(self, off):
        base = self.home.get(off >> 13)
        return None if base is None else base + (off & 0x1FFF)

    def name(self, off, exact_only=False):
        if off in self.by_off:
            return self.by_off[off]
        if exact_only:
            return None
        i = bisect.bisect_right(self.offs, off) - 1
        if i >= 0 and self.offs[i] >> 13 == off >> 13:
            return "%s+$%X" % (self.by_off[self.offs[i]], off - self.offs[i])
        return "%02X:%04X" % (off >> 13, self.cpu(off) or 0)


def build_symbols(out_dir):
    """Assembles src/ with debug info into out_dir and returns its Symbols."""
    os.makedirs(out_dir, exist_ok=True)
    obj = os.path.join(out_dir, "main.o")
    dbg = os.path.join(out_dir, "tmnt3.dbg")
    nes = os.path.join(out_dir, "tmnt3.nes")
    ca65 = os.environ.get("CA65", "ca65")
    ld65 = os.environ.get("LD65", "ld65")
    subprocess.check_call([ca65, "-g", "-I", "src", "--bin-include-dir", "assets", "-o", obj,
                           "src/main.asm"], cwd=ROOT)
    subprocess.check_call([ld65, "-C", "src/tmnt3.cfg", "--dbgfile", dbg, "-o", nes, obj], cwd=ROOT)
    want = open(os.path.join(ROOT, "tmnt3.sha1")).readline().split()[0]
    got = hashlib.sha1(open(nes, "rb").read()).hexdigest()
    if got != want:
        print("warning: src/ does not build the original ROM (%s): names may be off" % got,
              file=sys.stderr)
    return Symbols(dbg)


class Namer:
    def __init__(self, syms, prof_data):
        self.s = syms
        self.p = prof_data

    def __call__(self, i):
        p = self.p
        if i == p.MAIN:
            return "(main program)"
        if i == p.INTR:
            return "(interrupt)"
        if i >= p.prg:
            return "RAM $%04X" % (i - p.prg)
        return self.s.name(i)

    def where(self, i):
        p = self.p
        if i >= p.prg:
            return ""
        a = self.s.cpu(i)
        return "%02X:%04X" % (i >> 13, a) if a is not None else ""


# --- collection ----------------------------------------------------------------

class _Done(Exception):
    """Raised from the frame callback after --frames profiled frames."""


def collect(play, rom, frames=None):
    """Plays `play` with the profiler on while its stage is playing. Returns
    (Profile, per-run sprite counts, per-emulated-frame lag flags)."""
    c = retro.Console(rom)
    p = prof.Profiler(c)
    sprites = []
    state = {"on": False, "frames": 0}

    def on_frame(c):
        in_stage = (c.peek(game.GAME_MODE) == 6 and
                    c.peek(game.PLAY_STATE) == game.PLAY_STATE_PLAYING and
                    c.peek(game.STAGE) == play.stage - 1)
        if in_stage != state["on"]:
            p.enable(in_stage)
            state["on"] = in_stage
        if in_stage:
            state["frames"] += 1
        n = p.run_count()
        if n > len(sprites):
            ram = c.ram(OAM_BASE, 0x100)
            cnt = sum(1 for k in range(0, 256, 4) if ram[k] < 0xEF)
            sprites.extend([cnt] * (n - len(sprites)))
        if frames and state["frames"] >= frames:
            raise _Done()

    try:
        for _ in plays.run(c, play, every=10 ** 9, on_frame=on_frame):
            pass
    except _Done:
        pass
    p.enable(False)
    data = p.collect()
    c.close()
    return data, np.array(sprites[:len(data.runs)]), state["frames"]


# --- analysis ------------------------------------------------------------------

def pct(a, b):
    return 100.0 * a / b if b else 0.0


def parse_whatif(spec):
    """'1E:9300=20%,1F:F8E8=380' -> [(bank, addr, fraction or None, cycles or None)];
    also 'speed=1.7' (a CPU that many times faster) and 'noirq' (no raster IRQs:
    their cycles inside each run removed), as (keyword, value)."""
    out = []
    for item in filter(None, (spec or "").split(",")):
        item = item.strip()
        if item == "noirq":
            out.append(("noirq", None))
            continue
        if item.startswith("speed="):
            out.append(("speed", float(item[6:])))
            continue
        where, _, amount = item.partition("=")
        bank, _, addr = where.strip().partition(":")
        amount = amount.strip()
        if amount.endswith("%"):
            out.append((int(bank, 16), int(addr, 16), float(amount[:-1]) / 100.0, None))
        else:
            out.append((int(bank, 16), int(addr, 16), None, float(amount)))
    return out


def analyze(play, data, sprites, frames, syms, whatif=()):
    name = Namer(syms, data)
    runs = data.runs
    lag = runs.lagged.astype(bool)
    n_ok, n_lag = int((~lag).sum()), int(lag.sum())
    res = {"play": play.name, "players": play.players, "stage": play.stage,
           "frames": frames, "runs": len(runs), "runs_ok": n_ok, "runs_lagged": n_lag}
    if not len(runs):
        return res, ["no runs"]
    nmi = collections.Counter(int(x) for x in data.runlog.callee[data.runlog.depth == 0]).most_common(1)[0][0]
    res["nmi"] = name(nmi)
    res["lagged_frames"] = int((runs.nmis.astype(np.int64) - 1).sum())

    def stat(a):
        a = np.asarray(a, dtype=float)
        if not len(a):
            return {"mean": 0, "p50": 0, "p95": 0, "max": 0}
        return {"mean": float(a.mean()), "p50": float(np.percentile(a, 50)),
                "p95": float(np.percentile(a, 95)), "max": float(a.max())}

    work = runs.cycles.astype(np.int64) - runs.nested.astype(np.int64)
    res["run_cycles"] = {"all": stat(runs.cycles), "ok": stat(runs.cycles[~lag]), "lagged": stat(runs.cycles[lag])}
    res["work_cycles"] = {"all": stat(work), "ok": stat(work[~lag]), "lagged": stat(work[lag])}
    res["nested_cycles"] = {"ok": stat(runs.nested[~lag]), "lagged": stat(runs.nested[lag])}
    res["dmc_per_run"] = {"ok": stat(runs.dmc[~lag]), "lagged": stat(runs.dmc[lag])}
    res["sprites"] = {"ok": stat(sprites[~lag]) if len(sprites) == len(runs) else None,
                      "lagged": stat(sprites[lag]) if len(sprites) == len(runs) else None}

    # per-run breakdown of the NMI handler by its direct callees
    log = data.runlog
    d1 = log[(log.depth == 1) & (log.caller == nmi)]
    callees = sorted(set(int(x) for x in d1.callee))
    nr = len(runs)
    per_run = {k: np.zeros(nr) for k in callees}
    for r, cal, cyc in zip(d1.run, d1.callee, d1.cycles):
        per_run[int(cal)][int(r)] += int(cyc)
    nmi_self = work - sum(per_run.values()) if callees else work
    rows = []
    for k in callees:
        v = per_run[k]
        rows.append((name(k), name.where(k), v.mean(), v[~lag].mean() if n_ok else 0,
                     v[lag].mean() if n_lag else 0, np.percentile(v, 95), v.max()))
    rows.sort(key=lambda r: -r[2])
    rows.append(("(handler's own code, incl. OAM DMA)", name.where(nmi), nmi_self.mean(),
                 nmi_self[~lag].mean() if n_ok else 0, nmi_self[lag].mean() if n_lag else 0,
                 np.percentile(nmi_self, 95), nmi_self.max()))
    nest = runs.nested.astype(float)
    rows.append(("(interrupts nested in the run: IRQs, short-path NMIs)", "", nest.mean(),
                 nest[~lag].mean() if n_ok else 0, nest[lag].mean() if n_lag else 0,
                 np.percentile(nest, 95), nest.max()))
    res["nmi_breakdown"] = [dict(zip(("routine", "at", "mean", "ok", "lagged", "p95", "max"), r)) for r in rows]

    # depth 2 under the heaviest callees
    d2 = log[log.depth == 2]
    sub = {}
    for top in [k for k in sorted(callees, key=lambda k: -per_run[k].mean())[:3]]:
        sel = d2[d2.caller == top]
        acc = collections.defaultdict(lambda: np.zeros(nr))
        for r, cal, cyc in zip(sel.run, sel.callee, sel.cycles):
            acc[int(cal)][int(r)] += int(cyc)
        lst = []
        for k, v in acc.items():
            lst.append({"routine": name(k), "at": name.where(k), "mean": v.mean(),
                        "ok": v[~lag].mean() if n_ok else 0, "lagged": v[lag].mean() if n_lag else 0})
        lst.sort(key=lambda r: -r["mean"])
        sub[name(top)] = lst[:12]
    res["depth2"] = sub

    # interrupts (IRQ handlers and NMIs), from the pseudo caller INTR
    intr = []
    for (caller, callee) in set(data.edges[1]) | set(data.edges[2]):
        if caller != data.INTR:
            continue
        ok = data.edges[1].get((caller, callee), [0, 0])
        lg = data.edges[2].get((caller, callee), [0, 0])
        intr.append({"routine": name(callee), "at": name.where(callee),
                     "mean": (ok[0] + lg[0]) / nr, "per_run": (ok[1] + lg[1]) / nr,
                     "ok": ok[0] / max(1, n_ok), "lagged": lg[0] / max(1, n_lag),
                     "per_call": (ok[0] + lg[0]) / max(1, ok[1] + lg[1])})
    intr.sort(key=lambda r: -r["mean"])
    res["interrupts"] = intr

    # call tree from the NMI handler, built from the (caller, callee) edges:
    # a routine called from several places shows its callees once per
    # place, scaled by the share of its time that place accounts for.
    # Columns: all runs, on-time runs, lagged runs.
    E = [collections.defaultdict(lambda: [0, 0]) for _ in range(3)]
    for b in (1, 2):
        for k, (cyc, calls) in data.edges[b].items():
            for t in (0, b):
                E[t][k][0] += cyc
                E[t][k][1] += calls
    S = [data.self_[1] + data.self_[2], data.self_[1], data.self_[2]]
    NR = [nr, max(1, n_ok), max(1, n_lag)]
    children = collections.defaultdict(list)
    total_in = [collections.defaultdict(int) for _ in range(3)]
    for t in range(3):
        for (caller, callee), (cyc, calls) in E[t].items():
            if t == 0:
                children[caller].append((callee, cyc))
            total_in[t][callee] += cyc
    tree = []

    def walk(node, scale, d, seen):
        for callee, cyc in sorted(children[node], key=lambda t: -t[1]):
            if callee in seen or callee == data.INTR:
                continue
            if cyc * scale[0] / nr < TREE_MIN:
                continue
            row = {"depth": d, "routine": name(callee), "at": name.where(callee)}
            nscale = []
            for t, key in enumerate(("", "_ok", "_lagged")):
                c, calls = E[t].get((node, callee), (0, 0))
                frac = c / total_in[t][callee] if total_in[t][callee] else 0
                row["incl" + key] = c * scale[t] / NR[t]
                row["self" + key] = float(S[t][callee]) * frac * scale[t] / NR[t]
                row["calls" + key] = calls * scale[t] / NR[t]
                nscale.append(scale[t] * frac)
            tree.append(row)
            if d < TREE_DEPTH:
                walk(callee, nscale, d + 1, seen | {callee})

    row = {"depth": 0, "routine": name(nmi), "at": name.where(nmi)}
    for t, key in enumerate(("", "_ok", "_lagged")):
        c, calls = E[t].get((data.INTR, nmi), (0, 0))
        row["incl" + key] = c / NR[t]
        row["self" + key] = float(S[t][nmi]) / NR[t]
        row["calls" + key] = calls / NR[t]
    tree.append(row)
    walk(nmi, [1.0, 1.0, 1.0], 1, {nmi})
    res["tree"] = tree

    # routines: self and inclusive, per run
    incl = [collections.defaultdict(lambda: [0, 0]) for _ in range(3)]
    for b in (1, 2):
        for (caller, callee), (cyc, calls) in data.edges[b].items():
            if caller == callee:
                continue
            incl[b][callee][0] += cyc
            incl[b][callee][1] += calls
    slf = data.self_[1] + data.self_[2]
    top = np.argsort(slf)[::-1][:30]
    rr = []
    for i in top:
        i = int(i)
        if slf[i] == 0:
            break
        calls = incl[1][i][1] + incl[2][i][1]
        inc = incl[1][i][0] + incl[2][i][0]
        rr.append({"routine": name(i), "at": name.where(i),
                   "self": float(slf[i]) / nr, "self_ok": float(data.self_[1][i]) / max(1, n_ok),
                   "self_lagged": float(data.self_[2][i]) / max(1, n_lag),
                   "share": pct(float(slf[i]), float(slf.sum())),
                   "incl": inc / nr, "calls": calls / nr,
                   "per_call": inc / calls if calls else 0})
    res["routines"] = rr

    # hot instructions
    flat = data.flat[1] + data.flat[2]
    cnt = data.count[1] + data.count[2]
    hot = np.argsort(flat)[::-1][:30]
    res["hot"] = [{"at": name.where(int(i)), "label": name(int(i)),
                   "cycles": float(flat[i]) / nr, "execs": float(cnt[i]) / nr,
                   "share": pct(float(flat[i]), float(flat.sum()))} for i in hot if flat[i]]

    # run cost against sprites
    if len(sprites) == len(runs):
        buckets = []
        for lo in range(0, 65, 8):
            sel = (sprites >= lo) & (sprites < lo + 8)
            if sel.sum():
                buckets.append({"sprites": "%d-%d" % (lo, lo + 7), "runs": int(sel.sum()),
                                "work_mean": float(work[sel].mean()), "lagged": pct(float(lag[sel].sum()), float(sel.sum()))})
        res["by_sprites"] = buckets

    # lag model: a run lags when its demand (wall cycles without the nested
    # short-path NMI) exceeds a frame
    demand = runs.cycles.astype(np.int64) - runs.nested_nmi.astype(np.int64)
    res["demand"] = {"ok_max": float(demand[~lag].max()) if n_ok else 0,
                     "lagged_min": float(demand[lag].min()) if n_lag else 0,
                     "short_path_mean": float(runs.nested_nmi[lag].mean()) if n_lag else 0,
                     "irq_ok": float((runs.nested - runs.nested_nmi)[~lag].mean()) if n_ok else 0,
                     "irq_lagged": float((runs.nested - runs.nested_nmi)[lag].mean()) if n_lag else 0}
    excess = demand - FRAME_CYCLES
    hist = []
    for lo, hi in ((0, 1000), (1000, 2000), (2000, 3000), (3000, 4000), (4000, 6000), (6000, 8000), (8000, 10 ** 9)):
        sel = (excess > lo) & (excess <= hi)
        hist.append({"over": "%d-%s" % (lo, hi if hi < 10 ** 9 else "..."), "runs": int(sel.sum()),
                     "share": pct(float(sel.sum()), float(n_lag))})
    res["excess"] = hist

    # per-run inclusive cycles of the routines named by --whatif (depth 1 or 2 in the run log)
    def per_run_of(off):
        v = np.zeros(nr)
        sel = log[(log.callee == off) & (log.depth <= 2)]
        # a routine called at depth 1 and again from depth 1 at depth 2: count depth 1 only
        d1sel = sel[sel.depth == 1]
        use = d1sel if len(d1sel) else sel
        np.add.at(v, use.run.astype(np.int64), use.cycles.astype(np.float64))
        return v

    def lag_after(items):
        save = np.zeros(nr)
        speed = 1.0
        for item in items:
            if item[0] == "noirq":
                save += (runs.nested - runs.nested_nmi).astype(np.float64)
                continue
            if item[0] == "speed":
                speed = item[1]
                continue
            bank, addr, frac, cyc = item
            off = bank * 0x2000 + (addr & 0x1FFF)
            if frac is not None:
                save += frac * per_run_of(off)
            else:
                save += cyc
        new = (demand - save) / speed
        # a run of demand d spans ceil(d / frame) frames: all but one repeat
        frames_lagged = np.maximum(0, np.ceil(new / FRAME_CYCLES) - 1)
        return (int(frames_lagged.sum()), float(save[lag].mean()) if n_lag else 0.0,
                float(new[lag].mean()) if n_lag else 0.0, float(np.percentile(new, 99)))

    res["whatif"] = []
    for label, items in [("model, no savings", [])] + list(whatif):
        nl, sv, after, p99 = lag_after(items)
        res["whatif"].append({"scenario": label, "lagged_frames": nl,
                              "lag_pct": pct(nl, nl + nr), "saved_mean_lagged": sv,
                              "demand_lagged_after": after, "demand_p99_after": p99})
    return res


def markdown(res):
    o = []
    w = o.append
    w("# Cycle profile: %s (%dP, stage %d)" % (res["play"], res["players"], res["stage"]))
    w("")
    w("Generated by `make profile` (`tools/profile.py`; method in its docstring). "
      "Cycles are exact CPU cycles (Mesen core), per NMI run (one frame's game logic); "
      "frame budget %d cycles." % FRAME_CYCLES)
    w("")
    if not res.get("runs"):
        w("No runs.")
        return "\n".join(o)
    rc, wc = res["run_cycles"], res["work_cycles"]
    w("| | runs | run cycles mean / p50 / p95 / max | own work (no nested interrupts) mean | nested interrupts mean | DMC fetches | sprites in the OAM buffer |")
    w("|---|---:|---:|---:|---:|---:|---:|")
    for k, label, nruns in (("ok", "on time", res["runs_ok"]), ("lagged", "lagged", res["runs_lagged"])):
        s = res["sprites"][k]
        w("| %s | %d | %.0f / %.0f / %.0f / %.0f | %.0f | %.0f | %.1f | %s |" % (
            label, nruns, rc[k]["mean"], rc[k]["p50"], rc[k]["p95"], rc[k]["max"], wc[k]["mean"],
            res["nested_cycles"][k]["mean"], res["dmc_per_run"][k]["mean"],
            "%.1f" % s["mean"] if s else "-"))
    w("")
    w("%d frames profiled, %d runs (game frames), %d of them lagged (%.1f%%), %d lagged frames (%.1f%% of the frames)." % (
        res["frames"], res["runs"], res["runs_lagged"], pct(res["runs_lagged"], res["runs"]),
        res["lagged_frames"], pct(res["lagged_frames"], res["runs"] + res["lagged_frames"])))
    w("")
    w("## The NMI handler (`%s`) by direct callee" % res["nmi"])
    w("")
    w("Inclusive cycles per run.")
    w("")
    w("| Callee | Bank:addr | mean | on-time runs | lagged runs | p95 | max |")
    w("|---|---|---:|---:|---:|---:|---:|")
    for r in res["nmi_breakdown"]:
        w("| `%s` | %s | %.0f | %.0f | %.0f | %.0f | %.0f |" % (
            r["routine"], r["at"], r["mean"], r["ok"], r["lagged"], r["p95"], r["max"]))
    w("")
    for top, lst in res["depth2"].items():
        w("### Inside `%s`" % top)
        w("")
        w("| Callee | Bank:addr | mean | on-time | lagged |")
        w("|---|---|---:|---:|---:|")
        for r in lst:
            w("| `%s` | %s | %.0f | %.0f | %.0f |" % (r["routine"], r["at"], r["mean"], r["ok"], r["lagged"]))
        w("")
    w("## Interrupts")
    w("")
    w("Per run, from the interrupt sequence (7 cycles) to the RTI, minus interrupts nested in them. "
      "The NMI handler's own line includes the whole run's work; the IRQ handlers are the raster splits.")
    w("")
    w("| Handler | Bank:addr | cycles/run | on-time | lagged | per run | cycles each |")
    w("|---|---|---:|---:|---:|---:|---:|")
    for r in res["interrupts"]:
        w("| `%s` | %s | %.0f | %.0f | %.0f | %.1f | %.0f |" % (
            r["routine"], r["at"], r["mean"], r["ok"], r["lagged"], r["per_run"], r["per_call"]))
    w("")
    w("## Call tree")
    w("")
    w("From the NMI handler, cycles per run: inclusive over all runs, on-time and lagged runs, "
      "then self and calls over all runs (subtrees under %d cycles left out; a routine with several "
      "callers is split by their shares)." % TREE_MIN)
    w("")
    w("```")
    w("%7s %7s %7s %7s %6s  %s" % ("incl", "on-time", "lagged", "self", "calls", "routine"))
    for r in res["tree"]:
        w("%7.0f %7.0f %7.0f %7.0f %6.1f  %s%s %s" % (
            r["incl"], r["incl_ok"], r["incl_lagged"], r["self"], r["calls"], "  " * r["depth"],
            r["routine"], r["at"]))
    w("```")
    w("")
    w("## Routines by self cycles")
    w("")
    w("Per run (all runs); inclusive includes callees, not nested interrupts.")
    w("")
    w("| Routine | Bank:addr | self | share | self on-time | self lagged | inclusive | calls | cycles/call |")
    w("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for r in res["routines"]:
        w("| `%s` | %s | %.0f | %.1f%% | %.0f | %.0f | %.0f | %.1f | %.0f |" % (
            r["routine"], r["at"], r["self"], r["share"], r["self_ok"], r["self_lagged"],
            r["incl"], r["calls"], r["per_call"]))
    w("")
    w("## Hot instructions")
    w("")
    w("| Bank:addr | Label | cycles/run | executions/run | share |")
    w("|---|---|---:|---:|---:|")
    for r in res["hot"]:
        w("| %s | `%s` | %.0f | %.1f | %.1f%% |" % (r["at"], r["label"], r["cycles"], r["execs"], r["share"]))
    w("")
    d = res["demand"]
    w("## Lag model")
    w("")
    w("Demand = a run's wall cycles minus the short-path NMI nested in it (%.0f cycles on average "
      "in a lagged run). On-time runs reach a demand of %.0f at most, lagged runs start at %.0f: "
      "a run lags when its demand passes one frame (%d). Raster IRQs inside the run: %.0f cycles "
      "(on time) / %.0f (lagged) on average." % (d["short_path_mean"], d["ok_max"], d["lagged_min"],
                                                 FRAME_CYCLES, d["irq_ok"], d["irq_lagged"]))
    w("")
    w("| Cycles over the frame | lagged runs | share |")
    w("|---|---:|---:|")
    for h in res["excess"]:
        w("| %s | %d | %.1f%% |" % (h["over"], h["runs"], h["share"]))
    w("")
    if res["whatif"]:
        w("What-if (savings subtracted from each run's demand; percentages of a routine's inclusive "
          "cycles in that run; IRQ time kept as measured unless removed, which is conservative; "
          "a faster CPU divides the rest):")
        w("")
        w("| Scenario | lagged frames | lag % | saved per lagged run | demand of the lagged runs after (mean) | demand p99, all runs |")
        w("|---|---:|---:|---:|---:|---:|")
        lf = res["lagged_frames"]
        w("| as measured | %d | %.1f%% | 0 | | |" % (lf, pct(lf, res["runs"] + lf)))
        for r in res["whatif"]:
            w("| %s | %d | %.1f%% | %.0f | %.0f | %.0f |" % (
                r["scenario"], r["lagged_frames"], r["lag_pct"], r["saved_mean_lagged"],
                r["demand_lagged_after"], r["demand_p99_after"]))
        w("")
    if res.get("by_sprites"):
        w("## Work against sprites")
        w("")
        w("| Sprites in the OAM buffer after the run | runs | own work mean | lagged |")
        w("|---|---:|---:|---:|")
        for b in res["by_sprites"]:
            w("| %s | %d | %.0f | %.1f%% |" % (b["sprites"], b["runs"], b["work_mean"], b["lagged"]))
        w("")
    return "\n".join(o)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plays", nargs="*")
    ap.add_argument("--rom", default=None)
    ap.add_argument("--frames", type=int, default=None, help="stop after N profiled frames")
    ap.add_argument("--docs", action="store_true", help="also write docs/profile/<play>.md")
    ap.add_argument("--whatif", action="append", default=[], metavar="LABEL:SPEC",
                    help="savings scenario, e.g. 'sprites -20%%:1E:9300=20%%' (bank:addr=percent "
                         "of its inclusive cycles, or =cycles per run; comma-separated)")
    args = ap.parse_args(argv)
    names = args.plays or DEFAULT_PLAYS
    for n in names:
        if n not in plays.PLAYS:
            raise SystemExit("unknown play %s (tools/emu/plays.py)" % n)
    rom = rom_path(args.rom)
    out = os.path.join(ROOT, "out", "profile")
    syms = build_symbols(out)
    for n in names:
        play = plays.PLAYS[n]
        t = time.time()
        data, sprites, frames = collect(play, rom, args.frames)
        scen = [(w.split(":", 1)[0], parse_whatif(w.split(":", 1)[1])) for w in (args.whatif or DEFAULT_WHATIF)]
        res = analyze(play, data, sprites, frames, syms, scen)
        md = markdown(res)
        with open(os.path.join(out, n + ".md"), "w") as f:
            f.write(md + "\n")
        with open(os.path.join(out, n + ".json"), "w") as f:
            json.dump(res, f, indent=1, default=float)
        if args.docs:
            d = os.path.join(ROOT, "docs", "profile")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, n + ".md"), "w") as f:
                f.write(md + "\n")
        print("%-10s %d runs, %d lagged, work mean %.0f (ok %.0f, lagged %.0f), %.0fs -> out/profile/%s.md" % (
            n, res["runs"], res["runs_lagged"], res["work_cycles"]["all"]["mean"],
            res["work_cycles"]["ok"]["mean"], res["work_cycles"]["lagged"]["mean"], time.time() - t, n),
            flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
