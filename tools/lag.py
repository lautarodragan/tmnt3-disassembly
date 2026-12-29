"""Lag report: per stage and mode (1P/2P), how many frames lag, where, how bad.

    python3 -m tools.lag                         # every play of LAG_PLAYS, docs/lag-report.md
    python3 -m tools.lag stage2 stage2_2p        # some plays (any of tools/emu/plays.py)
    python3 -m tools.lag --no-shots -j 4

How TMNT III lags: the game does all its work in the NMI handler ($F814);
the main program is an endless loop ($F7F1-$F813, game.IDLE_LOOP) that only
stirs the random number generator. When a frame's work takes longer than
a frame, the next NMI arrives while the handler is still running: it finds
the busy flag (game.NMI_BUSY, $24) set, takes the short path at $F868 (sets
the scroll, plays sound, sets up the status-bar IRQ) and returns into the
unfinished work. That frame shows the previous picture again and the game
logic does not advance (game.GAME_FRAME is not incremented): a lagged frame.

The patched core logs, per emulated frame, the CPU cycles, the cycles spent
in the idle loop and where the NMI interrupted the CPU (retro.Console.frames).
A frame is LAGGED when its NMI did not interrupt the idle loop. The report
cross-checks that with GAME_FRAME (both must agree), and counts only frames
in a stage (game.PLAY_STATE 14), not the story screens between stages.

CPU load = 1 - idle cycles / cycles: how much of the frame the game used
(100% on every lagged frame and on the ones before it).

The plays are deterministic, so the worst moments are found in a first pass
and screenshotted in a second one (out/lag/, and docs/lag/ with --docs).
"""
import argparse
import multiprocessing
import os
import sys
import time

from tools.emu import game, plays, retro
from tools.emu.rom import rom_path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAG_PLAYS = ["stage1", "stage1_2p", "stage2", "stage2_2p", "stage3", "stage3_2p",
             "stage4", "stage5", "stage6", "stage7", "stage8"]
WINDOW = 60              # frames: "worst second"
SHOTS = 3                # worst windows screenshotted per play


class _Done(Exception):
    """Raised from the frame callback once the last screenshot is taken."""


class FrameStat:
    __slots__ = ("frame", "in_stage", "lagged", "advanced", "load", "sprites", "stage")


def collect(play, rom, shots_at=None, shot_dir=None):
    """Runs a play with the timing log on. Returns the per-frame stats; with
    `shots_at` (emulated frame numbers), saves screenshots there."""
    c = retro.Console(rom)
    c.timing(True, idle=[game.IDLE_LOOP])
    stats = []
    state = {"counter": None}
    shots_at = set(shots_at or ())
    last = max(shots_at) if shots_at else None

    def on_frame(c):
        # one retro_run per call; older records are from start_game
        recs = c.frames()[-1:]
        mode = c.peek(game.GAME_MODE)
        in_stage = mode == 6 and c.peek(game.PLAY_STATE) == game.PLAY_STATE_PLAYING
        counter = c.peek(game.GAME_FRAME)
        advanced = state["counter"] is not None and counter != state["counter"]
        state["counter"] = counter
        for r in recs:
            s = FrameStat()
            s.frame = c.frame_count
            s.in_stage = in_stage
            lo, hi = game.IDLE_LOOP
            s.lagged = r.nmi_count == 0 or not (lo <= r.nmi_pc <= hi)
            s.advanced = advanced
            s.load = 1.0 - r.idle_cycles / r.cycles if r.cycles else 0.0
            s.stage = c.peek(game.STAGE) + 1
            oam = c.oam()
            s.sprites = sum(1 for i in range(0, 256, 4) if oam[i] < 0xEF)
            stats.append(s)
        if c.frame_count in shots_at:
            c.image().save(os.path.join(shot_dir, "%s_f%06d.png" % (play.name, c.frame_count)))
        if last is not None and c.frame_count >= last:
            raise _Done()

    try:
        for _ in plays.run(c, play, every=10 ** 9, on_frame=on_frame):
            pass
    except _Done:
        pass
    c.close()
    return stats


def summarize(play, stats):
    # frames playing the play's own stage (not the next one it may reach)
    st = [s for s in stats if s.in_stage and s.stage == play.stage]
    n = len(st)
    lag = [s.lagged for s in st]
    mism = sum(1 for s in st[1:] if s.lagged == s.advanced)
    streak = best = 0
    for v in lag:
        streak = streak + 1 if v else 0
        best = max(best, streak)
    # worst non-overlapping 60-frame windows
    sums = []
    acc = sum(lag[:WINDOW])
    for i in range(0, max(0, n - WINDOW) + 1):
        if i:
            acc += lag[i + WINDOW - 1] - lag[i - 1]
        sums.append((acc, i))
    sums.sort(key=lambda t: (-t[0], t[1]))
    windows = []
    for acc, i in sums:
        if acc == 0 or len(windows) >= SHOTS:
            break
        if all(abs(i - j) >= WINDOW for _, j in windows):
            windows.append((acc, i))
    loads = sorted(s.load for s in st)
    lag_spr = [s.sprites for s in st if s.lagged]
    ok_spr = [s.sprites for s in st if not s.lagged]
    stages = sorted(set(s.stage for s in st))
    return {
        "play": play.name, "players": play.players, "stages": stages, "frames": n,
        "lagged": sum(lag), "lag_pct": 100.0 * sum(lag) / n if n else 0.0,
        "longest_streak": best,
        "load_mean": 100.0 * sum(loads) / n if n else 0.0,
        "load_p95": 100.0 * loads[int(0.95 * (n - 1))] if n else 0.0,
        "sprites_lagged": sum(lag_spr) / len(lag_spr) if lag_spr else 0.0,
        "sprites_ok": sum(ok_spr) / len(ok_spr) if ok_spr else 0.0,
        "mismatch": mism,
        "worst": [{"lagged": acc, "start": st[i].frame, "mid": st[i + WINDOW // 2].frame,
                   "stage": st[i].stage} for acc, i in windows],
        # lag per 600-frame (10 s) block, for a sparkline-like overview
        "blocks": [round(100.0 * sum(lag[i:i + 600]) / len(lag[i:i + 600]))
                   for i in range(0, n, 600)],
    }


def _worker(args):
    name, rom, shots, shot_dir = args
    play = plays.PLAYS[name]
    t = time.time()
    stats = collect(play, rom)
    summary = summarize(play, stats)
    if shots and summary["worst"]:
        os.makedirs(shot_dir, exist_ok=True)
        collect(play, rom, shots_at=[w["mid"] for w in summary["worst"]], shot_dir=shot_dir)
        for w in summary["worst"]:
            w["shot"] = "%s_f%06d.png" % (play.name, w["mid"])
    summary["seconds"] = time.time() - t
    return summary


def markdown(results, shot_rel):
    out = ["# Lag report", "",
           "Generated by `make lag` (`tools/lag.py`; method in its docstring): the",
           "scripted plays of `tools/emu/plays.py` (seeded random input, infinite",
           "health) in the Mesen core, counting only frames inside a stage.",
           "A frame is *lagged* when the NMI found the previous frame's work",
           "still running (the game logic did not advance; the picture repeats).",
           "",
           "| Play | Players | Stages | Frames | Lagged | Lag % | Longest streak | CPU load mean / p95 | Sprites (lagged / not) |",
           "|------|---------|--------|-------:|-------:|------:|---------------:|--------------------:|-----------------------:|"]
    for r in results:
        out.append("| %s | %d | %s | %d | %d | %.1f%% | %d | %.0f%% / %.0f%% | %.1f / %.1f |" % (
            r["play"], r["players"], ",".join(map(str, r["stages"])), r["frames"], r["lagged"],
            r["lag_pct"], r["longest_streak"], r["load_mean"], r["load_p95"],
            r["sprites_lagged"], r["sprites_ok"]))
    out.append("")
    out.append("Lag % per 10-second block of each play:")
    out.append("")
    for r in results:
        out.append("* `%s`: %s" % (r["play"], " ".join("%d" % b for b in r["blocks"])))
    out.append("")
    for r in results:
        if not r["worst"]:
            continue
        out.append("## %s: worst seconds" % r["play"])
        out.append("")
        for w in r["worst"]:
            line = "* frame %d (stage %d): %d of %d frames lagged" % (
                w["start"], w["stage"], w["lagged"], WINDOW)
            out.append(line)
            if w.get("shot"):
                out.append("")
                out.append("  ![%s frame %d](%s/%s)" % (r["play"], w["mid"], shot_rel, w["shot"]))
        out.append("")
    if any(r["mismatch"] for r in results):
        out.append("Note: frames where the NMI test and the game-frame counter disagree: " +
                   ", ".join("%s %d" % (r["play"], r["mismatch"]) for r in results if r["mismatch"]))
        out.append("")
    return "\n".join(out)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plays", nargs="*")
    ap.add_argument("--rom", default=None)
    ap.add_argument("--no-shots", action="store_true")
    ap.add_argument("--docs", action="store_true",
                    help="write docs/lag-report.md and the screenshots to docs/lag/")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    args = ap.parse_args(argv)
    names = args.plays or LAG_PLAYS
    for n in names:
        if n not in plays.PLAYS:
            raise SystemExit("unknown play %s (tools/emu/plays.py)" % n)
    rom = rom_path(args.rom)
    shot_dir = os.path.join(ROOT, "docs", "lag") if args.docs else os.path.join(ROOT, "out", "lag")
    results = {}
    with multiprocessing.get_context("spawn").Pool(max(1, args.jobs)) as pool:
        for r in pool.imap_unordered(_worker, [(n, rom, not args.no_shots, shot_dir) for n in names]):
            results[r["play"]] = r
            print("%-12s %dP stages %-8s %6d frames, lagged %5d (%5.1f%%), longest %3d, load %3.0f%% (p95 %3.0f%%), %.0fs" % (
                r["play"], r["players"], ",".join(map(str, r["stages"])), r["frames"], r["lagged"],
                r["lag_pct"], r["longest_streak"], r["load_mean"], r["load_p95"], r["seconds"]), flush=True)
    ordered = [results[n] for n in names]
    md = markdown(ordered, "lag" if args.docs else "../out/lag")
    path = os.path.join(ROOT, "docs", "lag-report.md") if args.docs else os.path.join(ROOT, "out", "lag-report.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(md + "\n")
    print("wrote", path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
