"""Unit tests for framing.py — no network, no database.

TODO (Patrik): write these against io.BytesIO. Suggested cases:
    - single valid frame (00 03 45 4E 44 -> b"END")
    - samples/sample-input-ascii.bin -> 3 payloads in order
    - boundary lengths 1 and 4096 pass
    - length 0 (00 00) -> FrameError
    - length 4097 (10 01 + 4097 bytes) -> FrameError
    - truncated header (single byte 00) -> FrameError
    - truncated payload (00 05 41 42) -> FrameError
    - empty input -> no frames, no error
    - encode_frame -> read_frame round trip
    - read_exact copes with a stream that returns 1 byte per read()
"""
