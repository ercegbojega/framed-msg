"""Wire protocol: 2-byte unsigned big-endian length + payload (1..4096 bytes).

This module is the only place that knows the frame format. Both the client
(reading a file) and the server (reading a socket) use it.

TODO (Patrik): implement the functions below. Keep them free of any
file/socket specifics: they only need an object with a `.read(n)` method
(an open binary file, io.BytesIO, or socket.makefile("rb")).
"""

import struct
from collections.abc import Iterator
from typing import BinaryIO

_HEADER = struct.Struct(">H")  # unsigned 16-bit, big-endian

HEADER_SIZE = 2
MIN_PAYLOAD = 1
MAX_PAYLOAD = 4096


class FrameError(Exception):
    """Raised for a malformed or truncated frame.

    `offset` is the byte offset in the stream where the bad frame starts,
    so error messages can point at the exact spot.
    """

    def __init__(self, message: str, offset: int) -> None:
        super().__init__(f"{message} (frame starts at byte {offset})")
        self.offset = offset


def read_exact(stream: BinaryIO, n: int) -> bytes:
    """Read up to n bytes, looping until n bytes arrive or the stream ends.

    Returns fewer than n bytes only at end of stream.
    """
    chunks: list[bytes] = []
    remaining = n
    while remaining > 0:
        # read() may legally return fewer bytes than asked (sockets, pipes),
        # so keep asking; an empty result means the stream has ended.
        chunk = stream.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_frame(stream: BinaryIO, offset: int = 0) -> bytes | None:
    """Read one frame and return its payload.

    Returns None on a clean end of stream (no bytes before the header).
    Raises FrameError for: truncated header, length 0, length > MAX_PAYLOAD,
    truncated payload.
    """
    header = read_exact(stream, HEADER_SIZE)
    if not header:
        return None
    if len(header) < HEADER_SIZE:
        raise FrameError(
            f"truncated header: got {len(header)} of {HEADER_SIZE} bytes", offset
        )

    (length,) = _HEADER.unpack(header)
    # Validate before reading the payload: a bad length means the stream is
    # out of sync, and we must not trust it to decide how much to consume.
    if length < MIN_PAYLOAD:
        raise FrameError(f"invalid length {length}: payload must not be empty", offset)
    if length > MAX_PAYLOAD:
        raise FrameError(
            f"invalid length {length}: exceeds maximum of {MAX_PAYLOAD}", offset
        )

    payload = read_exact(stream, length)
    if len(payload) < length:
        raise FrameError(
            f"truncated payload: got {len(payload)} of {length} bytes", offset
        )
    return payload


def iter_frames(stream: BinaryIO) -> Iterator[bytes]:
    """Yield payloads until a clean end of stream; FrameError propagates."""
    offset = 0
    while (payload := read_frame(stream, offset)) is not None:
        yield payload
        offset += HEADER_SIZE + len(payload)


def encode_frame(payload: bytes) -> bytes:
    """Return header + payload. Raises ValueError if the length is out of range."""
    length = len(payload)
    if not MIN_PAYLOAD <= length <= MAX_PAYLOAD:
        raise ValueError(
            f"payload length {length} out of range {MIN_PAYLOAD}..{MAX_PAYLOAD}"
        )
    return _HEADER.pack(length) + payload
