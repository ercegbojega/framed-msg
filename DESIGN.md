# Design notes

## Assumptions

- **Length counts ISO-8859-2 bytes**, 1–4096. Payloads are decoded strictly as
  ISO-8859-2, not cp1250 (they differ exactly on Š, Ž, š, ž, e.g. byte `0xA9`).
- **Only printable characters.** A payload with any control character (C0
  `0x00–0x1F`, DEL `0x7F`, C1 `0x80–0x9F`) is rejected, not only `\r` and `\n`:
  they break "one message per line" (e.g. `0x85` NEL is a line break for
  `str.splitlines`), and PostgreSQL rejects NUL. The client refuses such a file
  before sending (exit 1); the server, which cannot trust its clients, logs it and
  closes that connection.
- **Only END and KRAJ are CONTROL messages** (exact match), stored like any other
  message; any other text without `|` is UNPARSED, so a malformed transaction is
  never stored as a control message. They do not end the connection; the client
  closes it after the last frame.
- **Money is `Decimal` / `NUMERIC(18, 2)`**, never float. The currency is checked
  only by format (`[A-Z0-9]{3}`), not against ISO 4217: the sample uses HRK,
  which is no longer a valid currency since Croatia adopted the euro.
- **`tx_type` and `tx_id` allow Croatian letters** (`ČĆŽŠĐ`), because the
  official sample contains them. Messages that do not match the record layout are
  still stored as UNPARSED.

## Trade-offs

- **A bad frame closes only its connection.** After an invalid length the stream
  cannot be resynchronised (there is no frame delimiter), so the server drops
  that connection, keeps the messages already received and keeps serving others.
- **The client is all-or-nothing:** it validates the whole file before
  connecting, so an invalid file sends nothing. An empty file sends 0 messages
  and exits with 0. The cost is that the whole file is held in memory.
- **File first, then database, not atomic.** If the insert fails, the message is
  in the file but not in the database; the error is logged with session and seq,
  and the client connection stays open. The reverse order would lose the file
  write instead, or make a database outage break every connection.
- **No ACK in the protocol**, so the client cannot know whether the server wrote
  a message; exit code 0 means "sent", not "stored".
- **One thread per connection.** Order is guaranteed within a connection
  (`seq_no`), not between clients: lines from different connections interleave.
- **The idle timeout measures inactivity, not total duration.** It protects
  against clients that connect and go silent, but a slowloris client that sends
  one byte just before each timeout can hold a connection (and a thread) open.
- **`flush()` is not `fsync()`.** Each line reaches the OS after every message,
  so it survives a process crash, but not necessarily a power loss.
- **Port binding is exclusive on Windows** (`SO_EXCLUSIVEADDRUSE`), because there
  `SO_REUSEADDR` lets a second server bind a port already in use. Elsewhere
  `SO_REUSEADDR` stays, for a fast restart.
- **Database connect timeout is 4 s per address**, because on Windows libpq does
  not notice a refused connection and waits for the whole timeout (without one,
  forever), so with `localhost` (`::1`, then `127.0.0.1`) a server whose database
  is unreachable exits with code 2 after at most about 8 s.
- **The database connection is not re-established.** If PostgreSQL restarts,
  every insert fails and is logged until the server is restarted.
- **Graceful shutdown waits at most the idle timeout.** On Ctrl+C the server
  stops accepting connections, waits for active ones to finish and only then
  closes the sinks. A client that keeps sending longer than that is cut off.

## Possible improvements

- **Client half-close:** after the last frame, `shutdown(SHUT_WR)` and wait until
  the server closes the connection, so the client notices when the server dropped
  it mid-stream (today it can exit 0 in that case).
- **ACK per message plus idempotency by `tx_id`** (unique constraint, insert on
  conflict do nothing), so the client knows what was stored and can safely resend
  after a failure.
- **Outbox or a single source of truth:** write to the database in one
  transaction and generate the file from it, or store a pending outbox and retry,
  instead of two independent writes.
- **Reconnect** to the database with backoff (or a connection pool), and a
  **dead-letter** store for inserts that still fail, so they can be replayed
  instead of existing only as a log line.
- **Limits:** maximum number of connections (a thread pool instead of a thread
  per connection) and a maximum total duration per connection.
- **`fsync()`** (optionally batched) where durability matters more than speed.
