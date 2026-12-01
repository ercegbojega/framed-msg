"""TCP server: prima frameove, dekodira ih i prosljeđuje svim sinkovima redom."""

import argparse
import logging
import os
import socket
import socketserver
import uuid

import psycopg

from framed_msg.codec import decode_payload
from framed_msg.framing import FrameError, iter_frames
from framed_msg.storage import (
    CONNECT_TIMEOUT,
    FileSink,
    MessageSink,
    PostgresSink,
    describe_dsn,
)

log = logging.getLogger(__name__)

LOG_FORMAT = "%(asctime)s %(levelname)s server: %(message)s"


# Postoji samo na Windowsu.
_SO_EXCLUSIVEADDRUSE: int | None = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)


class _Server(socketserver.ThreadingTCPServer):
    # SO_REUSEADDR na Linuxu/macOS-u: brzi restart bez čekanja da port izađe iz
    # TIME_WAIT, a bind na port koji netko već sluša i dalje ne uspije. Na Windowsu
    # SO_REUSEADDR dopušta da se drugi proces veže na već zauzet port, pa ga tamo
    # ne koristimo, nego SO_EXCLUSIVEADDRUSE (vidi server_bind).
    allow_reuse_address = _SO_EXCLUSIVEADDRUSE is None
    daemon_threads = True  # visi li klijent, ne blokira gašenje procesa

    def __init__(
        self, address: tuple[str, int], sinks: list[MessageSink], idle_timeout: float
    ) -> None:
        self.sinks = sinks
        self.idle_timeout = idle_timeout
        super().__init__(address, _Handler)

    def server_bind(self) -> None:
        if _SO_EXCLUSIVEADDRUSE is not None:
            # Mora biti postavljeno prije bind(); drugi bind na isti port tada baca OSError.
            self.socket.setsockopt(socket.SOL_SOCKET, _SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class _Handler(socketserver.StreamRequestHandler):
    """Jedna instanca po konekciji, u svom threadu."""

    server: _Server

    def setup(self) -> None:
        # StreamRequestHandler.setup() postavlja self.timeout na socket; vrijedi za
        # svako čekanje na podatke, pa mjeri neaktivnost, a ne ukupno trajanje veze.
        self.timeout = self.server.idle_timeout
        super().setup()

    def handle(self) -> None:
        session_id = uuid.uuid4()
        host, port = self.client_address[:2]
        log.info("session %s: connection from %s:%s", session_id, host, port)
        received = 0
        try:
            for payload in iter_frames(self.rfile):
                seq_no = received + 1
                try:
                    text = decode_payload(payload)
                except ValueError as exc:
                    log.error("session %s seq %d: invalid payload: %s", session_id, seq_no, exc)
                    return  # zatvara samo ovu konekciju
                # Svi sinkovi dobiju poruku prije nego što pročitamo sljedeći frame.
                try:
                    for sink in self.server.sinks:
                        sink.write(session_id, seq_no, text)
                except Exception:
                    log.exception("session %s seq %d: sink write failed", session_id, seq_no)
                    return  # zatvara samo ovu konekciju
                received = seq_no
        except FrameError as exc:
            # Nakon lošeg framea stream više nije sinkroniziran: prekidamo konekciju.
            log.error("session %s seq %d: invalid frame: %s", session_id, received + 1, exc)
        except TimeoutError:
            log.warning(
                "session %s: idle for %ss, closing after %d messages received",
                session_id,
                self.server.idle_timeout,
                received,
            )
        except ConnectionError as exc:
            log.warning("session %s: connection lost: %s", session_id, exc)
        finally:
            log.info("session %s: connection closed, %d messages received", session_id, received)


def create_server(
    host: str, port: int, sinks: list[MessageSink], idle_timeout: float = 30.0
) -> socketserver.ThreadingTCPServer:
    """Stvara (bind + listen) server; port 0 znači da OS dodijeli slobodan port.

    idle_timeout: sekunde bez podataka nakon kojih se konekcija zatvara.
    """
    return _Server((host, port), sinks, idle_timeout)


def _port(value: str) -> int:
    port = int(value)
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"port {port} out of range 0..65535")
    return port


def _positive_seconds(value: str) -> float:
    seconds = float(value)
    # "not >" umjesto "<=" da bi se odbio i NaN.
    if not seconds > 0:
        raise argparse.ArgumentTypeError(f"timeout must be > 0 seconds, got {value}")
    return seconds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Receive framed messages and store them.")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=_port, default=os.environ.get("SERVER_PORT", "9000"))
    parser.add_argument("--output", default="output.txt")
    parser.add_argument("--db-dsn", default=os.environ.get("DB_DSN"))
    parser.add_argument(
        "--idle-timeout",
        type=_positive_seconds,
        default=os.environ.get("IDLE_TIMEOUT", "30"),
        help="seconds without data before a connection is closed",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)

    # Redoslijed je bitan: datoteka prva, pa baza (vidi PostgresSink.write).
    sinks: list[MessageSink] = [FileSink(args.output)]
    if args.db_dsn:
        try:
            sinks.append(PostgresSink(args.db_dsn))
        except psycopg.Error as exc:
            # Cijeli DSN se ne logira jer sadrži lozinku; describe_dsn je bez nje.
            log.error(
                "cannot connect to database at %s (timeout %ds per address), "
                "server not started: %s",
                describe_dsn(args.db_dsn),
                CONNECT_TIMEOUT,
                exc,
            )
            for sink in sinks:
                sink.close()
            return 2
        log.info("database sink enabled")
    else:
        log.info("no --db-dsn / DB_DSN given, database sink disabled")

    try:
        server = create_server(args.host, args.port, sinks, args.idle_timeout)
    except OSError as exc:
        log.error("cannot listen on %s:%d: %s", args.host, args.port, exc)
        for sink in sinks:
            sink.close()
        return 2

    host, port = server.server_address[:2]
    log.info("listening on %s:%d, writing to %s", host, port, args.output)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("shutting down")
    finally:
        # serve_forever je već izašao, pa shutdown() ne blokira; server_close() zatvara socket.
        server.shutdown()
        server.server_close()
        for sink in sinks:
            sink.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
