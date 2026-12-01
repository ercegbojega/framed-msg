"""Unit tests for framing.py — no network, no database."""

import io
from pathlib import Path

import pytest

from framed_msg.framing import (
    MAX_PAYLOAD,
    FrameError,
    encode_frame,
    iter_frames,
    read_exact,
    read_frame,
)

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


class OneByteStream:
    """Stream whose read() returns at most 1 byte, like a slow socket."""

    def __init__(self, data: bytes) -> None:
        self._buf = io.BytesIO(data)

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(min(n, 1) if n >= 0 else 1)


def frames(data: bytes) -> list[bytes]:
    return list(iter_frames(io.BytesIO(data)))


def test_single_valid_frame():
    assert read_frame(io.BytesIO(b"\x00\x03END")) == b"END"


def test_sample_ascii_file():
    data = (SAMPLES / "sample-input-ascii.bin").read_bytes()
    assert frames(data) == [
        b"PAYMENT|12345|100.50|HRK",
        b"REFUND|98765|42.00|EUR",
        b"END",
    ]


@pytest.mark.parametrize("length", [1, MAX_PAYLOAD])
def test_boundary_lengths_pass(length):
    payload = b"x" * length
    data = length.to_bytes(2, "big") + payload
    assert frames(data) == [payload]


def test_length_zero_rejected():
    with pytest.raises(FrameError, match="invalid length 0"):
        read_frame(io.BytesIO(b"\x00\x00"))


def test_length_over_max_rejected_before_reading_payload():
    stream = io.BytesIO(b"\x10\x01" + b"x" * 4097)
    with pytest.raises(FrameError, match="invalid length 4097"):
        read_frame(stream)
    # Only the header was consumed; the payload was never read.
    assert stream.tell() == 2


def test_truncated_header():
    with pytest.raises(FrameError, match="truncated header"):
        read_frame(io.BytesIO(b"\x00"))


def test_truncated_payload():
    with pytest.raises(FrameError, match="truncated payload: got 2 of 5"):
        read_frame(io.BytesIO(b"\x00\x05AB"))


def test_empty_input_yields_nothing():
    assert read_frame(io.BytesIO(b"")) is None
    assert frames(b"") == []


def test_error_offset_points_at_bad_frame():
    # Two good frames (5 + 4 bytes), then a truncated one starting at byte 9.
    data = b"\x00\x03END" + b"\x00\x02OK" + b"\x00\x05AB"
    with pytest.raises(FrameError) as exc_info:
        frames(data)
    assert exc_info.value.offset == 9
    assert "byte 9" in str(exc_info.value)


@pytest.mark.parametrize("length", [1, 100, MAX_PAYLOAD])
def test_encode_read_round_trip(length):
    payload = bytes(range(256)) * (length // 256) + bytes(range(length % 256))
    assert read_frame(io.BytesIO(encode_frame(payload))) == payload


@pytest.mark.parametrize("length", [0, MAX_PAYLOAD + 1])
def test_encode_rejects_out_of_range(length):
    with pytest.raises(ValueError, match=f"payload length {length}"):
        encode_frame(b"x" * length)


def test_read_exact_one_byte_stream():
    assert read_exact(OneByteStream(b"abcdef"), 4) == b"abcd"


def test_read_exact_short_at_eof():
    assert read_exact(OneByteStream(b"ab"), 4) == b"ab"


def test_read_exact_zero():
    assert read_exact(io.BytesIO(b"abc"), 0) == b""


def test_iter_frames_one_byte_stream():
    data = (SAMPLES / "sample-input-ascii.bin").read_bytes()
    assert list(iter_frames(OneByteStream(data))) == frames(data)
