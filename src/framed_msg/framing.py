"""Wire protocol: 2-byte unsigned big-endian length + payload (1..4096 bytes).

This module is the only place that knows the frame format. Both the client
(reading a file) and the server (reading a socket) use it.

TODO (Patrik): implement the functions below. Keep them free of any
file/socket specifics: they only need an object with a `.read(n)` method
(an open binary file, io.BytesIO, or socket.makefile("rb")).
"""

from collections.abc import Iterator
from typing import BinaryIO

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
    raise NotImplementedError


def read_frame(stream: BinaryIO, offset: int = 0) -> bytes | None:
    """Read one frame and return its payload.

    Returns None on a clean end of stream (no bytes before the header).
    Raises FrameError for: truncated header, length 0, length > MAX_PAYLOAD,
    truncated payload.
    """
    raise NotImplementedError


def iter_frames(stream: BinaryIO) -> Iterator[bytes]:
    """Yield payloads until a clean end of stream; FrameError propagates."""
    raise NotImplementedError


def encode_frame(payload: bytes) -> bytes:
    """Return header + payload. Raises ValueError if the length is out of range."""
    raise NotImplementedError
