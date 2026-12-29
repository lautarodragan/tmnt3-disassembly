"""pytest configuration: which ROM and which core the suite runs.

    python3 -m pytest tests                       # the original ROM (tools/emu/rom.py)
    python3 -m pytest tests --rom build/other.nes # another ROM
    TMNT3_ROM=... TMNT3_CORE=... python3 -m pytest tests
    python3 -m pytest tests --update-goldens      # rewrite tests/goldens/*.png

Without a ROM or without the core (`make cores`) the emulator tests are
skipped, not failed: CI has no ROM (it is never committed).
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.emu import retro              # noqa: E402
from tools.emu import rom as rommod      # noqa: E402


def pytest_addoption(parser):
    parser.addoption("--rom", default=None,
                     help="ROM to test (default: $TMNT3_ROM, else build/tmnt3.nes or rom/tmnt3.nes, checked by SHA-1)")
    parser.addoption("--core", default=None,
                     help="libretro core (default: $TMNT3_CORE, else build/cores/mesen_libretro.so)")
    parser.addoption("--update-goldens", action="store_true",
                     help="write the screenshots as the new goldens instead of comparing")


@pytest.fixture(scope="session")
def rom(request):
    try:
        return rommod.rom_path(request.config.getoption("--rom"))
    except SystemExit as e:
        pytest.skip(str(e))


@pytest.fixture(scope="session")
def core(request):
    path = request.config.getoption("--core") or retro.default_core()
    if not os.path.exists(path):
        pytest.skip("no libretro core at %s (run `make cores`)" % path)
    return path


@pytest.fixture(scope="session")
def update_goldens(request):
    return request.config.getoption("--update-goldens")
