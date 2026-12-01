"""Generate the sample input files and their expected UTF-8 output.

Usage:
    python tools/gen_samples.py [--out samples]

Builds frames by hand (independent of src/framed_msg/framing.py) so the
samples can be used to test the parser rather than being produced by it.
"""

import argparse
import struct
from pathlib import Path

SAMPLES = {
    "ascii": [
        "PAYMENT|12345|100.50|HRK",
        "REFUND|98765|42.00|EUR",
        "END",
    ],
    "hr": [
        "UPLATA|ČĆŽŠĐ|100.50|HRK",
        "STORNO|žćčšđ|42.00|EUR",
        "KRAJ",
    ],
}


def build_frames(messages: list[str]) -> bytes:
    out = bytearray()
    for text in messages:
        payload = text.encode("iso-8859-2")
        out += struct.pack(">H", len(payload)) + payload
    return bytes(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("samples"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    for name, messages in SAMPLES.items():
        bin_path = args.out / f"sample-input-{name}.bin"
        txt_path = args.out / f"expected-{name}.txt"
        bin_path.write_bytes(build_frames(messages))
        txt_path.write_text("".join(m + "\n" for m in messages), encoding="utf-8", newline="\n")
        print(f"wrote {bin_path} and {txt_path}")


if __name__ == "__main__":
    main()
