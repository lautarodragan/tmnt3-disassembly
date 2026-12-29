"""The committed CDL (cdl/tmnt3.cdl): it loads, it is for this ROM, and it
covers what every play goes through."""
import hashlib
import os

import pytest

from tools.emu import rom as rommod
from tools.emu.cdl import Cdl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "cdl", "tmnt3.cdl")


@pytest.fixture(scope="module")
def cdl():
    if not os.path.exists(PATH):
        pytest.skip("no committed CDL")
    return Cdl.load(PATH)


def test_header(cdl):
    assert cdl.sha1 == rommod.SHA1
    assert cdl.sha1_noheader == rommod.SHA1_NO_HEADER
    assert cdl.prg_size == rommod.PRG_SIZE and cdl.chr_size == rommod.CHR_SIZE


def test_roundtrip(cdl, tmp_path):
    out = tmp_path / "x.cdl"
    cdl.save(str(out))
    again = Cdl.load(str(out))
    assert again.prg_a == cdl.prg_a and again.prg_b == cdl.prg_b and again.chr == cdl.chr
    assert again.readers == cdl.readers and again.flows == cdl.flows
    assert again.xdata == cdl.xdata and again.contexts == cdl.contexts


def test_fixed_banks(cdl):
    """Code in bank 30 is only ever seen at $8000, bank 31 at $E000."""
    bw = cdl.bank_windows()
    assert bw[30] == {0x8000}
    assert bw[31] == {0xE000}


def test_coverage(cdl):
    cov = cdl.coverage()
    assert cov["code"] > 20000
    assert cov["chr_used"] > 50000
