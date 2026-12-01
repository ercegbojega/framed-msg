"""Klijent: pročita datoteku s frameovima, validira je i pošalje serveru preko TCP-a."""

import argparse
import logging
import os
import socket
from pathlib import Path

from framed_msg.framing import FrameError, encode_frame, iter_frames

log = logging.getLogger(__name__)

LOG_FORMAT = "%(asctime)s %(levelname)s client: %(message)s"


class SendError(Exception):
    """Greška pri spajanju ili slanju; odvaja mrežne OSError-e od grešaka datoteke."""


def send_file(host: str, port: int, path: Path, timeout: float = 5.0) -> int:
    """Validira cijelu datoteku, zatim šalje sve frameove; vraća broj poslanih poruka.

    FrameError i greške čitanja datoteke (OSError) propagiraju prije spajanja.
    Greške mreže se bacaju kao SendError.
    """
    # Sve ili ništa: cijela datoteka mora biti ispravna prije nego išta pošaljemo.
    with path.open("rb") as f:
        payloads = list(iter_frames(f))

    if not payloads:
        log.warning("%s contains no frames, nothing to send", path)
        return 0

    try:
        with socket.create_connection((host, port), timeout) as sock:
            for payload in payloads:
                sock.sendall(encode_frame(payload))
    except OSError as exc:
        raise SendError(f"cannot send to {host}:{port}: {exc}") from exc
    return len(payloads)


def _port(value: str) -> int:
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"port {port} out of range 1..65535")
    return port


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send a framed message file to the server.")
    parser.add_argument("--host", default="127.0.0.1")
    # Default je string: argparse ga provlači kroz type=_port, pa se i neispravan
    # SERVER_PORT prijavi kao uredna greška argumenta.
    parser.add_argument("--port", type=_port, default=os.environ.get("SERVER_PORT", "9000"))
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)

    try:
        count = send_file(args.host, args.port, args.input, args.timeout)
    except FrameError as exc:
        log.error("invalid frame in %s: %s", args.input, exc)
        return 1
    except FileNotFoundError:
        log.error("input file not found: %s", args.input)
        return 1
    except OSError as exc:
        log.error("cannot read input file %s: %s", args.input, exc)
        return 1
    except SendError as exc:
        log.error("%s", exc)
        return 2

    if count:  # prazna datoteka je već logirana kao WARNING, spajanja nije bilo
        log.info("sent %d messages to %s:%d", count, args.host, args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
