#!/usr/bin/env python3
"""Find the far-call veneers of the fixed banks and name them after their target.

A veneer maps a bank pair, calls one routine there and maps the previous
pair back (book: The cartridge, "The bank stack"):

    sub_1E8422:
        jsr push_bank_pair_00        ; or lda map_bank / jsr push_bank_pair,
        jsr award_enemy_points       ;    lda #$2C / jsr push_bank_a000 ...
        jmp pop_bank_pair            ; or php / jsr pop_bank_pair / plp / rts

(pha/pla, tya/tay around the push keep the caller's A and Y). The
convention for its name is far_ + the target's name. This lists the
veneers whose name is still a placeholder (sub_XXXXXX) and whose target
has a real name, as a rename map:

    python3 tools/veneers.py                 # the map, to stdout
    python3 tools/veneers.py --all           # every veneer found, named or not
    python3 tools/veneers.py > m.txt && python3 tools/rename.py --map m.txt

Run it again after naming targets.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ["src/bank_1E.asm", "src/bank_1F.asm"]
PLACEHOLDER = re.compile(r"^(sub|loc)_[0-9A-F]{6}$")
LABEL = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):")
PUSH = re.compile(r"^jsr (push_bank_pair(_[0-9A-F]{2})?|push_bank_a000)$")
POP = re.compile(r"^(jsr|jmp) (pop_bank_pair|pop_bank_a000)$")
KEEP = {"pha", "pla", "tya", "tay", "txa", "tax", "php", "plp", "rts"}


def routines(path):
    name, body = None, []
    for raw in open(os.path.join(ROOT, path)):
        line = raw.split(";", 1)[0].rstrip()
        m = LABEL.match(line)
        if m:
            if name:
                yield name, body
            name, body = m.group(1), []
            continue
        if line.strip().startswith("@"):     # a cheap local: not a veneer
            body.append("@")
        elif line.strip():
            body.append(" ".join(line.split()))
    if name:
        yield name, body


def veneer_target(body):
    """The routine a veneer calls, or None if body is not a veneer."""
    if not body or len(body) > 12:
        return None
    pushes = [i for i, b in enumerate(body) if PUSH.match(b)]
    pops = [i for i, b in enumerate(body) if POP.match(b)]
    if len(pushes) != 1 or len(pops) != 1 or pops[0] < pushes[0]:
        return None
    calls = []
    for i, b in enumerate(body):
        if i in pushes or i in pops or b in KEEP:
            continue
        if re.match(r"^lda (map_bank|#\$[0-9A-F]{2})$", b) and i + 1 == pushes[0]:
            continue
        if re.match(r"^jsr [A-Za-z_][A-Za-z0-9_]*$", b) and pushes[0] < i < pops[0]:
            calls.append(b.split()[1])
            continue
        return None
    if len(calls) != 1:
        return None
    if body[-1] not in ("rts",) and not body[-1].startswith("jmp pop_"):
        return None
    return calls[0]


def main(argv):
    show_all = "--all" in argv
    found, bodies = [], {}
    for path in FILES:
        for name, body in routines(path):
            bodies[name] = body
            t = veneer_target(body)
            if t:
                found.append((name, t))
    # dispatch_enemy's tails map a pair and call a fixed-bank routine that
    # jumps through a pointer: not veneers
    def dispatches(t):
        b = bodies.get(t, [])
        return any(x.startswith("jmp (") or x.startswith("jmp sub_1E84DB") for x in b)
    found = [(n, t) for n, t in found if not dispatches(t)]
    names = {n for n, _ in found}
    for name, target in found:
        if show_all:
            print("%-28s -> %s" % (name, target))
        elif PLACEHOLDER.match(name) and not PLACEHOLDER.match(target):
            new = "far_" + target
            if new in names:
                continue
            print(name, new)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
