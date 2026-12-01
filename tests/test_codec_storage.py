"""Testovi za codec.py i storage.py — dekodiranje, parsiranje zapisa, FileSink i PostgresSink."""

import logging
import os
import uuid
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from framed_msg.codec import decode_payload
from framed_msg.framing import iter_frames
from framed_msg.storage import (
    CONNECT_TIMEOUT,
    FileSink,
    ParsedRecord,
    PostgresSink,
    parse_record,
)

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


def test_parse_transaction():
    rec = parse_record("PAYMENT|12345|100.50|HRK")
    assert rec == ParsedRecord("TRANSACTION", "PAYMENT", "12345", Decimal("100.50"), "HRK")
    assert isinstance(rec.amount, Decimal)


def test_parse_transaction_with_croatian_letters():
    rec = parse_record("UPLATA|ČĆŽŠĐ|100.50|HRK")
    assert rec.kind == "TRANSACTION"
    assert rec.tx_id == "ČĆŽŠĐ"


@pytest.mark.parametrize("text", ["END", "KRAJ"])
def test_parse_control(text):
    assert parse_record(text).kind == "CONTROL"


@pytest.mark.parametrize(
    "text",
    [
        "a|b",
        "PAYMENT|1|1,50|HRK",  # decimalni zarez
        "",
        "PAYMENT|1|1.505|HRK",  # tri decimale
        "PAYMENT|1|100|hrk",  # mala slova valute
        "PAYMENT||100|HRK",  # prazan tx_id
        "PAYMENT|1|١٠٠|HRK",  # ne-ASCII znamenke
        "PAYMENT|1|12345678901234567|HRK",  # više od 16 znamenki
        "HELLO",  # bez "|", ali nije poznata kontrolna poruka
        "PAYMENT 12345 100.50 HRK",  # transakcija bez separatora
        "end",  # kontrolne poruke su osjetljive na velika/mala slova
        " END",
    ],
)
def test_parse_unparsed(text):
    assert parse_record(text) == ParsedRecord("UNPARSED")


def test_file_sink_writes_utf8_lines(tmp_path):
    path = tmp_path / "out.txt"
    sid = uuid.uuid4()
    with FileSink(path) as sink:
        sink.write(sid, 1, "UPLATA|ČĆŽŠĐ|100.50|HRK")
        sink.write(sid, 2, "STORNO|žćčšđ|42.00|EUR")

    data = path.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf")  # bez BOM-a
    assert b"\r" not in data
    assert data.endswith(b"\n")
    assert data.decode("utf-8") == "UPLATA|ČĆŽŠĐ|100.50|HRK\nSTORNO|žćčšđ|42.00|EUR\n"


def test_file_sink_rejects_line_break(tmp_path):
    sid = uuid.uuid4()
    with FileSink(tmp_path / "out.txt") as sink:
        with pytest.raises(ValueError, match=f"session {sid}, seq 7"):
            sink.write(sid, 7, "A\nB")


@pytest.fixture
def pg_dsn():
    dsn = os.environ.get("DB_DSN")
    if not dsn:
        pytest.skip("DB_DSN not set, skipping PostgreSQL test")
    return dsn


def test_postgres_sink_inserts_rows(pg_dsn, caplog):
    session_id = uuid.uuid4()  # svježi session da test ne ovisi o postojećim redovima
    try:
        with PostgresSink(pg_dsn) as sink:
            sink.write(session_id, 1, "PLAĆANJE|Ž1|-12.50|EUR")
            sink.write(session_id, 2, "KRAJ")
            sink.write(session_id, 3, "a|b")
            # Duplikat (session_id, seq_no) krši UNIQUE: mora se samo logirati, ne baciti.
            with caplog.at_level(logging.ERROR, logger="framed_msg.storage"):
                sink.write(session_id, 3, "ponovno")
            # Konekcija je i nakon greške upotrebljiva (autocommit, nema prekinute transakcije).
            sink.write(session_id, 4, "END")

        assert any(
            f"session {session_id} seq 3" in r.getMessage() and "UniqueViolation" in r.getMessage()
            for r in caplog.records
        )

        with psycopg.connect(pg_dsn, connect_timeout=CONNECT_TIMEOUT) as conn:
            rows = conn.execute(
                "SELECT seq_no, raw_message, msg_kind, tx_type, tx_id, amount, currency"
                " FROM received_message WHERE session_id = %s ORDER BY seq_no",
                (session_id,),
            ).fetchall()
        assert rows == [
            (1, "PLAĆANJE|Ž1|-12.50|EUR", "TRANSACTION", "PLAĆANJE", "Ž1",
             Decimal("-12.50"), "EUR"),
            (2, "KRAJ", "CONTROL", None, None, None, None),
            (3, "a|b", "UNPARSED", None, None, None, None),
            (4, "END", "CONTROL", None, None, None, None),
        ]
        assert isinstance(rows[0][5], Decimal)  # NUMERIC se vraća kao Decimal, ne float
    finally:
        with psycopg.connect(pg_dsn, autocommit=True, connect_timeout=CONNECT_TIMEOUT) as conn:
            conn.execute("DELETE FROM received_message WHERE session_id = %s", (session_id,))
