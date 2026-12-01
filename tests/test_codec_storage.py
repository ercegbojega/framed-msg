"""Testovi za codec.py — dekodiranje ISO-8859-2 i usporedba sa sample izlazom."""

from pathlib import Path

import pytest

from framed_msg.codec import decode_payload
from framed_msg.framing import iter_frames

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def test_decode_uppercase_croatian():
    assert decode_payload(bytes([0xC8, 0xC6, 0xAE, 0xA9, 0xD0])) == "ČĆŽŠĐ"


def test_decode_is_not_cp1250():
    # U cp1250 ti bajtovi bi dali "©®ąľ".
    assert decode_payload(bytes([0xA9, 0xAE, 0xB9, 0xBE])) == "ŠŽšž"


@pytest.mark.parametrize("payload", [b"AB\nCD", b"AB\rCD", b"AB\r\n"])
def test_line_break_rejected(payload):
    with pytest.raises(ValueError, match="line break"):
        decode_payload(payload)


def test_sample_hr_matches_expected():
    with (SAMPLES / "sample-input-hr.bin").open("rb") as f:
        lines = [decode_payload(p) for p in iter_frames(f)]
    # read_text() pretvara CRLF u LF, pa test ne ovisi o core.autocrlf na Windowsu.
    expected = (SAMPLES / "expected-hr.txt").read_text(encoding="utf-8")
    assert "\n".join(lines) + "\n" == expected
