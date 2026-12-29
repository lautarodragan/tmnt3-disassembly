"""Enemy census: which enemy_type values the scripted plays meet.

    python3 -m tools.census [PLAY ...] [-j N] [--images DIR] [--json OUT]

Runs each play of tools/emu/plays.py (default: stage1 ... stage8) in its own
process and reads the enemy slots every frame while a stage is played
(play_state $0E): for each enemy_type, the frames it held a slot, the frames
it was drawn on screen (a metasprite, obj_flags bit 7 clear, enemy_x_hi 0),
the areas, the states and the metasprites. With --images, the first time a
type has been drawn for 20 frames a crop of the screen around it (80 x 80)
is saved as DIR/eXX.png (the first play that meets it wins). Prints a
markdown table; the book's Enemies page was made with it.
"""
import argparse
import collections
import json
import multiprocessing
import os

from tools.emu import plays, retro
from tools.emu.rom import rom_path

# src/ram.inc
PLAY_STATE, AREA = 0x40, 0x58
OBJ_FLAGS, OBJ_SPRITE, OBJ_X, OBJ_Y, OBJ_Z = 0x400, 0x41E, 0x478, 0x496, 0x4B4
ENEMY_TYPE, ENEMY_STATE, ENEMY_X_HI = 0x529, 0x531, 0x539
SLOT_ENEMIES = 2


def run(args):
    name, images = args
    play = plays.PLAYS[name]
    c = retro.Console(rom_path())
    seen = {}

    def on_frame(c):
        r = c.ram(0, 0x800)
        if r[PLAY_STATE] != 0x0E:
            return
        for i in range(8):
            t = r[ENEMY_TYPE + i]
            if not t:
                continue
            e = seen.setdefault(t, {"frames": 0, "visible": 0, "areas": set(), "states": set(),
                                    "sprites": collections.Counter(), "crop": None})
            e["frames"] += 1
            e["areas"].add(r[AREA])
            e["states"].add(r[ENEMY_STATE + i])
            s = SLOT_ENEMIES + i
            if r[OBJ_SPRITE + s] and not r[OBJ_FLAGS + s] & 0x80 and r[ENEMY_X_HI + i] == 0:
                e["visible"] += 1
                e["sprites"][r[OBJ_SPRITE + s]] += 1
                if images and e["crop"] is None and e["visible"] > 20:
                    x, y = r[OBJ_X + s], (r[OBJ_Y + s] - r[OBJ_Z + s]) & 0xFF
                    box = (max(0, x - 40), max(0, y - 64), min(256, x + 40), min(240, y + 16))
                    e["crop"] = c.image().crop(box)

    for _ in plays.run(c, play, every=10 ** 9, on_frame=on_frame):
        pass
    for e in seen.values():
        if e["crop"] is not None:
            e["crop"] = e["crop"].convert("RGB").quantize(colors=32)
    return name, seen


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("plays", nargs="*", default=["stage%d" % i for i in range(1, 9)])
    ap.add_argument("-j", type=int, default=os.cpu_count())
    ap.add_argument("--images")
    ap.add_argument("--json")
    a = ap.parse_args()
    with multiprocessing.Pool(a.j) as pool:
        results = pool.map(run, [(p, bool(a.images)) for p in a.plays])
    total = {}
    for name, seen in results:
        for t, e in seen.items():
            g = total.setdefault(t, {"plays": [], "frames": 0, "visible": 0, "areas": set(),
                                     "sprites": collections.Counter()})
            g["plays"].append(name)
            g["frames"] += e["frames"]
            g["visible"] += e["visible"]
            g["areas"] |= e["areas"]
            g["sprites"].update(e["sprites"])
            if a.images and e["crop"] is not None and not os.path.exists(os.path.join(a.images, "e%02X.png" % t)):
                os.makedirs(a.images, exist_ok=True)
                e["crop"].save(os.path.join(a.images, "e%02X.png" % t), optimize=True)
    print("| type | plays | areas | frames | drawn | metasprites |")
    print("|---|---|---|---|---|---|")
    for t in sorted(total):
        g = total[t]
        print("| `$%02X` | %s | %s | %d | %d | %s |" % (
            t, ", ".join(p.replace("stage", "") for p in g["plays"]), ", ".join(map(str, sorted(g["areas"]))),
            g["frames"], g["visible"], " ".join("$%02X" % k for k, _ in g["sprites"].most_common(4))))
    if a.json:
        json.dump({"%02X" % t: dict(g, areas=sorted(g["areas"]), sprites=dict(g["sprites"]))
                   for t, g in total.items()}, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
