"""Parsiranje dekodiranih poruka u zapise i spremanje u izlaz (datoteka i PostgreSQL)."""

import logging
import re
import threading
import uuid
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from types import TracebackType
from typing import Literal, Protocol, Self

import psycopg
from psycopg.conninfo import conninfo_to_dict

log = logging.getLogger(__name__)

RecordKind = Literal["TRANSACTION", "CONTROL", "UNPARSED"]

# Granice prate shemu u db/schema.sql: tx_type VARCHAR(32), tx_id VARCHAR(64),
# amount NUMERIC(18, 2) => najviše 16 znamenki prije decimalne točke.
MAX_TX_TYPE = 32
MAX_TX_ID = 64
# [0-9] umjesto \d: \d u Pythonu prihvaća i ne-ASCII znamenke (npr. arapske),
# koje bi Decimal tiho prihvatio.
_AMOUNT_RE = re.compile(r"-?[0-9]{1,16}(\.[0-9]{1,2})?")
_CURRENCY_RE = re.compile(r"[A-Z0-9]{3}")

# Jedine poznate kontrolne poruke (točno, osjetljivo na velika/mala slova). Sve ostalo
# bez "|" je UNPARSED, da se neispravna transakcija ne bi tiho spremila kao kontrolna.
CONTROL_MESSAGES = frozenset({"END", "KRAJ"})


@dataclass(frozen=True)
class ParsedRecord:
    kind: RecordKind
    tx_type: str | None = None
    tx_id: str | None = None
    amount: Decimal | None = None
    currency: str | None = None


_UNPARSED = ParsedRecord("UNPARSED")


def _is_field(value: str, max_len: int) -> bool:
    """Neprazno, najviše max_len znakova, samo slova (i hrvatska) i ASCII znamenke."""
    return 0 < len(value) <= max_len and all(c.isalpha() or c in "0123456789" for c in value)


def parse_record(text: str) -> ParsedRecord:
    """Razvrstava poruku na TRANSACTION, CONTROL ili UNPARSED; nikad ne baca grešku."""
    if text in CONTROL_MESSAGES:
        return ParsedRecord("CONTROL")

    parts = text.split("|")
    if len(parts) != 4:
        return _UNPARSED
    tx_type, tx_id, amount, currency = parts
    if not (
        _is_field(tx_type, MAX_TX_TYPE)
        and _is_field(tx_id, MAX_TX_ID)
        and _AMOUNT_RE.fullmatch(amount)
        and _CURRENCY_RE.fullmatch(currency)
    ):
        return _UNPARSED
    # Decimal iz stringa: točna vrijednost, bez float međukoraka.
    return ParsedRecord("TRANSACTION", tx_type, tx_id, Decimal(amount), currency)


class MessageSink(Protocol):
    def write(self, session_id: uuid.UUID, seq_no: int, text: str) -> None: ...

    def close(self) -> None: ...


class FileSink:
    """Dodaje jednu poruku po liniji u UTF-8 datoteku; siguran za više threadova."""

    def __init__(self, path: str | Path) -> None:
        # newline="\n": bez prevođenja u \r\n na Windowsu; "utf-8" (ne "utf-8-sig"): bez BOM-a.
        self._file = open(path, "a", encoding="utf-8", newline="\n")
        self._lock = threading.Lock()

    def write(self, session_id: uuid.UUID, seq_no: int, text: str) -> None:
        if "\n" in text or "\r" in text:
            raise ValueError(
                f"message contains line break (session {session_id}, seq {seq_no})"
            )
        with self._lock:
            self._file.write(text + "\n")
            self._file.flush()

    def close(self) -> None:
        with self._lock:
            self._file.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


# Parametrizirani upit: vrijednosti idu odvojeno od SQL teksta (%s su placeholderi
# koje popunjava psycopg/server, ne Pythonov string formatting).
_INSERT_SQL = """
    INSERT INTO received_message
        (session_id, seq_no, raw_message, msg_kind, tx_type, tx_id, amount, currency)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
"""


# Sekunde po adresi. Na Windowsu libpq ne primijeti odbijenu konekciju (nitko ne sluša
# na portu), nego čeka cijeli timeout; bez njega bi čekao zauvijek. "localhost" daje
# dvije adrese (::1 i 127.0.0.1), pa je najgori slučaj 2 x 4 s = 8 s.
CONNECT_TIMEOUT = 4


def describe_dsn(dsn: str) -> str:
    """Vraća "host:port/baza" iz DSN-a, bez lozinke; za poruke grešaka i logove."""
    try:
        params = conninfo_to_dict(dsn)
    except psycopg.ProgrammingError:
        return "(invalid DSN)"
    host = params.get("host") or "(default host)"
    port = params.get("port") or "5432"
    return f"{host}:{port}/{params.get('dbname') or '(default db)'}"


class PostgresSink:
    """Sprema svaku poruku kao red u received_message; siguran za više threadova.

    Jedna konekcija s autocommit=True (svaki INSERT je svoja transakcija), a Lock
    osigurava da je u jednom trenutku koristi samo jedan thread.
    """

    def __init__(self, dsn: str, connect_timeout: int = CONNECT_TIMEOUT) -> None:
        # Baca psycopg.OperationalError ako se ne može spojiti; pozivatelj odlučuje što dalje.
        self._conn = psycopg.connect(dsn, autocommit=True, connect_timeout=connect_timeout)
        self._lock = threading.Lock()

    def write(self, session_id: uuid.UUID, seq_no: int, text: str) -> None:
        record = parse_record(text)
        params = (
            session_id,
            seq_no,
            text,
            record.kind,
            record.tx_type,
            record.tx_id,
            record.amount,
            record.currency,
        )
        try:
            with self._lock:
                self._conn.execute(_INSERT_SQL, params)
        except psycopg.Error as exc:
            # Ne bacamo dalje: poruka je već u datoteci, a klijentova konekcija ne smije
            # pasti zbog baze. Red za ovu poruku u bazi nedostaje i to se vidi u logu.
            log.error(
                "session %s seq %d: database insert failed: %s: %s",
                session_id,
                seq_no,
                type(exc).__name__,
                exc,
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
