"""Protokol: 2-bajtna unsigned big-endian duljina + payload (1..4096 bajtova).

Ovaj modul je jedino mjesto koje poznaje format framea. Koriste ga i klijent
(čita datoteku) i server (čita socket).

Funkcije ne ovise o datoteci ni socketu: trebaju samo objekt s metodom
`.read(n)` (otvorena binarna datoteka, io.BytesIO ili socket.makefile("rb")).
"""

import struct
from collections.abc import Iterator
from typing import BinaryIO

_HEADER = struct.Struct(">H")  # unsigned 16-bitni, big-endian

HEADER_SIZE = 2
MIN_PAYLOAD = 1
MAX_PAYLOAD = 4096


class FrameError(Exception):
    """Baca se za neispravan ili odrezan frame.

    `offset` je pozicija (u bajtovima) u streamu na kojoj počinje loš frame,
    tako da poruka greške može pokazati točno mjesto.
    """

    def __init__(self, message: str, offset: int) -> None:
        super().__init__(f"{message} (frame starts at byte {offset})")
        self.offset = offset


def read_exact(stream: BinaryIO, n: int) -> bytes:
    """Čita do n bajtova, u petlji dok ne stigne n bajtova ili stream ne završi.

    Vraća manje od n bajtova samo na kraju streama.
    """
    chunks: list[bytes] = []
    remaining = n
    while remaining > 0:
        # read() smije vratiti manje bajtova od traženog (socketi, pipeovi),
        # pa tražimo ponovno; prazan rezultat znači da je stream završio.
        chunk = stream.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_frame(stream: BinaryIO, offset: int = 0) -> bytes | None:
    """Čita jedan frame i vraća njegov payload.

    Vraća None na čistom kraju streama (nijedan bajt prije zaglavlja).
    Baca FrameError za: odrezano zaglavlje, duljinu 0, duljinu > MAX_PAYLOAD,
    odrezan payload.
    """
    header = read_exact(stream, HEADER_SIZE)
    if not header:
        return None
    if len(header) < HEADER_SIZE:
        raise FrameError(
            f"truncated header: got {len(header)} of {HEADER_SIZE} bytes", offset
        )

    (length,) = _HEADER.unpack(header)
    # Provjera prije čitanja payloada: neispravna duljina znači da stream nije
    # sinkroniziran, pa joj ne smijemo vjerovati koliko bajtova pročitati.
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
    """Vraća payloadove (yield) do čistog kraja streama; FrameError se propagira."""
    offset = 0
    while (payload := read_frame(stream, offset)) is not None:
        yield payload
        offset += HEADER_SIZE + len(payload)


def encode_frame(payload: bytes) -> bytes:
    """Vraća zaglavlje + payload. Baca ValueError ako je duljina izvan raspona."""
    length = len(payload)
    if not MIN_PAYLOAD <= length <= MAX_PAYLOAD:
        raise ValueError(
            f"payload length {length} out of range {MIN_PAYLOAD}..{MAX_PAYLOAD}"
        )
    return _HEADER.pack(length) + payload
