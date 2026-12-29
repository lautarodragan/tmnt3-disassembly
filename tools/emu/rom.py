"""Locating the ROM.

The ROM is never in the repository. Every tool that needs "the ROM" goes
through `rom_path()`:

  1. an explicit path (command line --rom),
  2. $TMNT3_ROM,
  3. build/tmnt3.nes, the byte-identical build of the disassembly (`make`),
     if it exists and matches the original,
  4. rom/tmnt3.nes (gitignored; put or symlink your dump there).

Defaults (3, 4) are checked against the original's SHA-1, so that the
goldens are compared against the right game; explicit paths are not (a
shifted or modified build is a legitimate thing to test).

    python3 -m tools.emu.rom
"""
import hashlib
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CANDIDATES = [os.path.join(ROOT, "build", "tmnt3.nes"), os.path.join(ROOT, "rom", "tmnt3.nes")]
SHA1 = "30b6afb694ab5045b88f723a1ade44575c33fb69"            # the .nes file, iNES header included
SHA1_NO_HEADER = "b3228341c41edd6751af37fd3dc83b07899a6d55"  # PRG + CHR
PRG_SIZE = 0x40000
CHR_SIZE = 0x40000


def sha1(data):
    return hashlib.sha1(data).hexdigest()


def is_original(path):
    with open(path, "rb") as f:
        return sha1(f.read()) == SHA1


def rom_path(explicit=None):
    path = explicit or os.environ.get("TMNT3_ROM")
    if path:
        return os.path.abspath(path)
    for cand in CANDIDATES:
        if os.path.exists(cand):
            if is_original(cand):
                return cand
            if cand.endswith(os.path.join("rom", "tmnt3.nes")):
                raise SystemExit("%s is not the original ROM (SHA-1 %s expected)" % (cand, SHA1))
    raise SystemExit("no ROM: set $TMNT3_ROM, or put the US ROM at rom/tmnt3.nes "
                     "(SHA-1 %s), or `make` the disassembly" % SHA1)


if __name__ == "__main__":
    print(rom_path())
