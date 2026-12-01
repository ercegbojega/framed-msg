# Design notes

## Assumptions

- **Length counts ISO-8859-2 bytes**, 1–4096. Payloads are decoded strictly as
  ISO-8859-2, not cp1250 (they differ exactly on Š, Ž, š, ž, e.g. byte `0xA9`).
- **One message per output line.** A payload containing `\r` or `\n` would break
  that rule, so it is rejected: the client refuses such a file before sending
  (exit 1), and the server, which cannot trust its clients, logs it and closes
  that connection.
- **END / KRAJ are CONTROL messages**, stored like any other message. They do not
  end the connection; the client closes it after the last frame.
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

## Possible improvements

- **ACK per message plus idempotency by `tx_id`** (unique constraint, insert on
  conflict do nothing), so the client can safely resend after a failure.
- **Outbox or a single source of truth:** write to the database in one
  transaction and generate the file from it, or store a pending outbox and retry,
  instead of two independent writes.
- **Reconnect** to the database with backoff, or a connection pool.
- **Limits:** maximum number of connections (a thread pool instead of a thread
  per connection) and a maximum total duration per connection.
- **`fsync()`** (optionally batched) where durability matters more than speed.
