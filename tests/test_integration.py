"""Integracijski testovi: pravi TCP server u threadu, izlaz u datoteku i bazu."""

import os
import socket
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from framed_msg.client import main as client_main
from framed_msg.client import send_file
from framed_msg.framing import FrameError, encode_frame
from framed_msg.server import create_server
from framed_msg.server import main as server_main
from framed_msg.storage import CONNECT_TIMEOUT, FileSink, MessageSink, PostgresSink

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
SCHEMA_SQL = ROOT / "db" / "schema.sql"

SOCKET_TIMEOUT = 5.0


@contextmanager
def _serve(sinks: list[MessageSink]) -> Iterator[tuple[str, int]]:
    """Pokreće server na slobodnom portu u daemon threadu; na izlazu ga gasi i zatvara sinkove."""
    server = create_server("127.0.0.1", 0, sinks)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        yield host, port
    finally:
        server.shutdown()  # čeka da serve_forever izađe
        server.server_close()
        thread.join(timeout=SOCKET_TIMEOUT)
        for sink in sinks:
            sink.close()


@pytest.fixture
def running_server(tmp_path):
    out = tmp_path / "out.txt"
    with _serve([FileSink(out)]) as (host, port):
        yield host, port, out


def wait_for_lines(path: Path, n: int, timeout: float = 5) -> bytes:
    """Čeka (polling svakih 50 ms) da datoteka ima barem n linija; vraća njen sadržaj."""
    deadline = time.monotonic() + timeout
    while True:
        data = path.read_bytes() if path.exists() else b""
        if data.count(b"\n") >= n:
            return data
        if time.monotonic() >= deadline:
            pytest.fail(f"{path}: expected {n} lines within {timeout}s, got {data!r}")
        time.sleep(0.05)


def _connect(host: str, port: int) -> socket.socket:
    return socket.create_connection((host, port), timeout=SOCKET_TIMEOUT)


def _expected(name: str) -> bytes:
    return (SAMPLES / f"expected-{name}.txt").read_bytes()


@pytest.mark.parametrize("name", ["ascii", "hr"])
def test_client_to_server(running_server, name):
    host, port, out = running_server
    expected = _expected(name)

    sent = send_file(host, port, SAMPLES / f"sample-input-{name}.bin")

    assert sent == expected.count(b"\n")
    assert wait_for_lines(out, sent) == expected


class RecordingSink:
    """Pamti (session_id, seq_no, text) za svaku poruku; seq_no nije vidljiv u datoteci."""

    def __init__(self) -> None:
        self.records: list[tuple[uuid.UUID, int, str]] = []
        self._lock = threading.Lock()

    def write(self, session_id: uuid.UUID, seq_no: int, text: str) -> None:
        with self._lock:
            self.records.append((session_id, seq_no, text))

    def close(self) -> None:
        pass


def test_two_concurrent_clients(tmp_path):
    n = 300
    clients = ("A", "B")
    out = tmp_path / "out.txt"
    recorder = RecordingSink()
    frames = {
        c: [encode_frame(f"{c}|{i:04d}|ČŽ".encode("iso-8859-2")) for i in range(n)]
        for c in clients
    }

    with _serve([FileSink(out), recorder]) as (host, port):
        socks = {c: _connect(host, port) for c in clients}
        try:
            # Obje sesije su sigurno istodobno otvorene i aktivne prije ostatka slanja.
            for c in clients:
                socks[c].sendall(frames[c][0])
            deadline = time.monotonic() + 5
            while len(recorder.records) < 2:
                assert time.monotonic() < deadline, "both sessions should be active"
                time.sleep(0.01)

            barrier = threading.Barrier(len(clients))
            errors: list[BaseException] = []

            def run(c: str) -> None:
                try:
                    barrier.wait(timeout=5)
                    for frame in frames[c][1:]:  # frame po frame: više prilika za ispreplitanje
                        socks[c].sendall(frame)
                except BaseException as exc:  # greška iz threada mora oboriti test
                    errors.append(exc)

            threads = [threading.Thread(target=run, args=(c,)) for c in clients]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)
            assert not errors
        finally:
            for sock in socks.values():
                sock.close()
        data = wait_for_lines(out, 2 * n)

    # Svaka linija je cijela poruka (nema ispreplitanja unutar linije), svaka točno jednom.
    lines = data.decode("utf-8").splitlines()
    expected = {f"{c}|{i:04d}|ČŽ" for c in clients for i in range(n)}
    assert len(lines) == 2 * n
    assert set(lines) == expected

    # Po sesiji: jedan klijent, seq_no 1..n bez rupa, poruke redom kako su poslane.
    sessions: dict[uuid.UUID, list[tuple[int, str]]] = {}
    for session_id, seq_no, text in recorder.records:
        sessions.setdefault(session_id, []).append((seq_no, text))
    assert len(sessions) == 2
    for records in sessions.values():
        client = records[0][1][0]
        assert records == [(i + 1, f"{client}|{i:04d}|ČŽ") for i in range(n)]


def test_idle_timeout_closes_connection(tmp_path):
    out = tmp_path / "out.txt"
    server, port = _start([FileSink(out)], idle_timeout=0.3)
    try:
        with _connect("127.0.0.1", port) as sock:
            sock.sendall(encode_frame(b"BEFORE-IDLE"))
            start = time.monotonic()
            # Klijent šuti; server nakon 0.3 s neaktivnosti zatvara konekciju (EOF).
            assert sock.recv(1) == b""
            assert time.monotonic() - start < 3
        assert wait_for_lines(out, 1) == b"BEFORE-IDLE\n"  # poruka prije timeouta je sačuvana
        _wait_active(server, 0)
    finally:
        server.shutdown()
        server.close_gracefully(1)
        for sink in server.sinks:
            sink.close()


def test_fragmented_stream(running_server):
    """Frameovi stižu bajt po bajt: server mora sastaviti zaglavlje i payload iz više recv()."""
    host, port, out = running_server
    data = (SAMPLES / "sample-input-hr.bin").read_bytes()
    expected = _expected("hr")

    with _connect(host, port) as sock:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # bez Nagleovog spajanja
        for i in range(len(data)):
            sock.sendall(data[i : i + 1])
            if i % 3 == 2:
                time.sleep(0.002)

    assert wait_for_lines(out, expected.count(b"\n")) == expected


def test_bad_frame_keeps_server_alive(running_server):
    host, port, out = running_server

    with _connect(host, port) as bad:
        bad.sendall(b"\x00\x00")  # duljina 0 nije dopuštena
        # Server nakon lošeg framea zatvara konekciju: recv vraća EOF.
        assert bad.recv(1) == b""

    with _connect(host, port) as good:
        good.sendall(encode_frame(b"HELLO"))

    assert wait_for_lines(out, 1) == b"HELLO\n"


def test_truncated_frame_at_disconnect(running_server):
    host, port, out = running_server

    with _connect(host, port) as sock:
        sock.sendall(b"\x00\x05AB")  # najavljeno 5 bajtova, poslana 2, pa zatvaranje

    # Sljedeća konekcija mora proći; kad se njena poruka pojavi, okrnjeni frame nije
    # ništa zapisao (FileSink piše redom, pa bi bio prije nje).
    with _connect(host, port) as sock:
        sock.sendall(encode_frame(b"NEXT"))

    assert wait_for_lines(out, 1) == b"NEXT\n"


def test_port_in_use_is_rejected(running_server, tmp_path, monkeypatch):
    """Drugi server na zauzetom portu mora pasti (na Windowsu je SO_REUSEADDR to dopuštao)."""
    host, port, out = running_server

    with pytest.raises(OSError):
        create_server(host, port, [])

    monkeypatch.delenv("DB_DSN", raising=False)  # bez baze: provjeravamo samo bind
    second_out = tmp_path / "second.txt"
    assert server_main(["--host", host, "--port", str(port), "--output", str(second_out)]) == 2

    # Prvi server i dalje prima poruke.
    with _connect(host, port) as sock:
        sock.sendall(encode_frame(b"STILL-HERE"))
    assert wait_for_lines(out, 1) == b"STILL-HERE\n"


@pytest.mark.parametrize("bad", [b"A\nB", b"A\rB"])
def test_client_rejects_line_break_before_sending(tmp_path, bad):
    first = encode_frame(b"OK")
    path = tmp_path / "bad.bin"
    path.write_bytes(first + encode_frame(bad))

    # Vlastiti socket koji sluša: da se klijent spojio, konekcija bi čekala u backlogu.
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]

        with pytest.raises(FrameError, match="line break") as info:
            send_file("127.0.0.1", port, path)
        assert info.value.offset == len(first)  # pokazuje na drugi frame

        assert client_main(["--port", str(port), "--input", str(path)]) == 1

        listener.setblocking(False)
        with pytest.raises(BlockingIOError):
            listener.accept()  # nijedna konekcija: ništa nije poslano


@pytest.fixture
def pg_schema_dsn():
    """Privremena shema test_<uuid> sa tablicom iz db/schema.sql; vraća DSN koji je koristi."""
    dsn = os.environ.get("DB_DSN")
    if not dsn:
        pytest.skip("DB_DSN not set, skipping PostgreSQL integration test")

    schema = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(dsn, autocommit=True, connect_timeout=CONNECT_TIMEOUT) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
    try:
        # search_path preko libpq opcije: PostgresSink ne treba znati za shemu.
        yield make_conninfo(dsn, options=f"-c search_path={schema}")
    finally:
        with psycopg.connect(dsn, autocommit=True, connect_timeout=CONNECT_TIMEOUT) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_db_rows(tmp_path, pg_schema_dsn):
    out = tmp_path / "out.txt"
    with _serve([FileSink(out), PostgresSink(pg_schema_dsn)]) as (host, port):
        send_file(host, port, SAMPLES / "sample-input-ascii.bin")
        # PostgresSink piše nakon FileSinka za istu poruku, pa čekamo zadnji redak u bazi.
        deadline = time.monotonic() + 5
        with psycopg.connect(pg_schema_dsn, connect_timeout=CONNECT_TIMEOUT) as conn:
            while True:
                rows = conn.execute(
                    "SELECT seq_no, raw_message, msg_kind, tx_type, tx_id, amount, currency"
                    " FROM received_message ORDER BY seq_no"
                ).fetchall()
                conn.rollback()  # novi snapshot u sljedećoj iteraciji
                if len(rows) >= 3 or time.monotonic() >= deadline:
                    break
                time.sleep(0.05)

    assert out.read_bytes() == _expected("ascii")
    assert rows == [
        (1, "PAYMENT|12345|100.50|HRK", "TRANSACTION", "PAYMENT", "12345",
         Decimal("100.50"), "HRK"),
        (2, "REFUND|98765|42.00|EUR", "TRANSACTION", "REFUND", "98765",
         Decimal("42.00"), "EUR"),
        (3, "END", "CONTROL", None, None, None, None),
    ]
    assert rows[0][5] == Decimal("100.50")


def _closed_port() -> int:
    """Port na kojem (najvjerojatnije) nitko ne sluša: OS ga dodijeli, a mi ga odmah pustimo."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# Najgori slučaj je "localhost" na Windowsu: 2 adrese x CONNECT_TIMEOUT (8 s).
SERVER_START_DEADLINE = 15


@pytest.mark.parametrize("db_host", ["127.0.0.1", "localhost"])
def test_server_exits_when_db_unreachable(tmp_path, db_host):
    """Nedostupna baza: server ne visi, nego brzo završi s kodom 2 i jasnom porukom."""
    port = _closed_port()
    dsn = f"postgresql://app:secret@{db_host}:{port}/messages"
    cmd = [
        sys.executable, "-m", "framed_msg.server",
        "--host", "127.0.0.1", "--port", "0",
        "--output", str(tmp_path / "out.txt"),
        "--db-dsn", dsn,
    ]

    start = time.monotonic()
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=SERVER_START_DEADLINE
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"server still running after {SERVER_START_DEADLINE}s with {db_host}:{port}")
    elapsed = time.monotonic() - start

    assert result.returncode == 2, result.stderr
    assert f"cannot connect to database at {db_host}:{port}/messages" in result.stderr
    assert "server not started" in result.stderr
    assert "secret" not in result.stderr  # lozinka se ne logira
    assert elapsed < 2 * CONNECT_TIMEOUT + 3  # cilj: ~10 s i u najgorem slučaju


@pytest.mark.parametrize("value", ["0", "-1", "nan", "abc"])
def test_client_rejects_invalid_timeout(value, capsys):
    # argparse greška (exit 2) umjesto tracebacka; ništa se ne šalje ni ne čita.
    with pytest.raises(SystemExit) as info:
        client_main(["--input", "unused.bin", "--timeout", value])
    assert info.value.code == 2
    assert "--timeout" in capsys.readouterr().err


def _start(sinks: list[MessageSink], idle_timeout: float = 30.0):
    """Server u daemon threadu bez automatskog gašenja (za testove gašenja)."""
    server = create_server("127.0.0.1", 0, sinks, idle_timeout)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def _wait_active(server, n: int, timeout: float = 5) -> None:
    deadline = time.monotonic() + timeout
    while server.active_connections() != n:
        if time.monotonic() >= deadline:
            pytest.fail(f"expected {n} active connections, got {server.active_connections()}")
        time.sleep(0.02)


def test_graceful_shutdown_finishes_active_connection(tmp_path):
    out = tmp_path / "out.txt"
    sink = FileSink(out)
    server, port = _start([sink])
    frame = encode_frame(b"LAST")
    try:
        with _connect("127.0.0.1", port) as sock:
            sock.sendall(frame[:3])  # pola framea: handler je usred čitanja
            _wait_active(server, 1)

            server.shutdown()  # kao Ctrl+C: serve_forever izlazi
            result: list[int] = []
            closer = threading.Thread(target=lambda: result.append(server.close_gracefully(5)))
            closer.start()

            # Nove konekcije se više ne primaju.
            with pytest.raises(OSError):
                _connect("127.0.0.1", port).close()

            sock.sendall(frame[3:])  # aktivna konekcija smije dovršiti poruku
        closer.join(timeout=10)
        assert result == [0]  # sve konekcije završile prije isteka
    finally:
        sink.close()  # tek nakon close_gracefully, kao u main()
    assert out.read_bytes() == b"LAST\n"


def test_graceful_shutdown_wait_is_bounded():
    server, port = _start([], idle_timeout=30)
    with _connect("127.0.0.1", port):  # klijent koji samo drži konekciju
        _wait_active(server, 1)
        server.shutdown()
        start = time.monotonic()
        assert server.close_gracefully(0.5) == 1  # i dalje aktivna, ali ne čekamo dulje
        assert time.monotonic() - start < 2
