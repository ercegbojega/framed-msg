# framed-msg

**English** | [Hrvatski](README.hr.md)

> Tip: in VS Code, open the formatted preview of this file with Ctrl+Shift+V
> (macOS: Cmd+Shift+V).

A TCP client and server for length-prefixed messages. The client reads a file of
frames (2-byte unsigned big-endian length + ISO-8859-2 payload of 1–4096 bytes),
validates the whole file and sends the frames to the server. The server decodes
each payload from ISO-8859-2, appends it as one UTF-8 line (`\n` line endings) to
an output file and, if a database is configured, also stores it as a row in
PostgreSQL, classified as a transaction, a control message (`END` or `KRAJ`) or
an unparsed message.

## Requirements

- Python 3.11+
- Docker Desktop (or Docker Engine on Linux), for PostgreSQL. Docker Desktop
  must be **running** before `docker compose up -d`.

Not needed:

- A local PostgreSQL installation or the `psql` client: the database and `psql`
  both run inside the Docker container.
- VS Code: any terminal works.

Using your own PostgreSQL instead of Docker: run `db/schema.sql` in your
database and set `DB_DSN` to point to it (see
[Environment variables](#2-environment-variables)).

Without any database the server still works and writes only the output file,
and the database tests are skipped.

## Terminals

Every command block below says which terminal it is for:

- **PowerShell (Windows)**: the prompt starts with `PS`, e.g.
  `PS C:\framed-msg>`. This is the default terminal in VS Code on Windows.
- **CMD (Windows)**: the prompt has no `PS`, e.g. `C:\framed-msg>`.
- **bash (Linux/macOS)**: also zsh, the default on macOS.

Where a command is the same in every terminal, the block says so.

## Setup

PowerShell (Windows):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

If PowerShell says that running scripts is disabled on this system, allow
scripts for your user once with
`Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`
(as recommended in the Python `venv` documentation), then activate again.

CMD (Windows):

```bat
python -m venv .venv
.venv\Scripts\activate.bat
pip install -e ".[dev]"
```

`activate.bat` works only in CMD. Run in PowerShell, it does nothing and reports
no error, so the venv silently stays inactive; use `Activate.ps1` there.

bash (Linux/macOS):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

When the venv is active, the prompt starts with `(.venv)`. Activation applies
only to the current terminal: activate it again in every new terminal.

This installs two commands, `framed-server` and `framed-client` (equivalent to
`python -m framed_msg.server` and `python -m framed_msg.client`).

The files in `samples/*.bin` are the official sample inputs from the assignment.
`python tools/gen_samples.py` reproduces them byte for byte, together with
`samples/expected-*.txt` (use `--out DIR` to write somewhere else).

## Run

### 1. Database

Any terminal (same command in PowerShell, CMD and bash), with Docker Desktop
running:

```bash
docker compose up -d
```

This starts PostgreSQL 16 and creates the `received_message` table from
`db/schema.sql` on first start. Credentials: user `app`, password `app`, database
`messages`.

The database is exposed on host port **55432**, not 5432. Ports 5432–5434 are
often taken by locally installed PostgreSQL servers (one per version), and a
connection to `localhost:5432` would silently reach the local server instead of
the container and fail with "password authentication failed".

### 2. Environment variables

The code does **not** read `.env`. Configuration comes from command-line options
or from real environment variables; `.env.example` only lists example values.

Set `DB_DSN` in the terminal where you start the **server** or run **pytest**.
It applies only to that terminal, until it is closed. The client does not need
it.

PowerShell (Windows):

```powershell
$env:DB_DSN="postgresql://app:app@localhost:55432/messages"
```

CMD (Windows):

```bat
set DB_DSN=postgresql://app:app@localhost:55432/messages
```

bash (Linux/macOS):

```bash
export DB_DSN=postgresql://app:app@localhost:55432/messages
```

Without `DB_DSN` (and without `--db-dsn`) the server only writes the output file.

### 3. Server

The server and the client run in **two separate terminals**, each with the venv
activated. The server keeps running until you stop it with Ctrl+C. On Ctrl+C it
stops accepting new connections, waits for active ones to finish (at most the
idle timeout) and only then closes the output file and the database connection.

Terminal 1, any terminal (same command in PowerShell, CMD and bash), after
setting `DB_DSN` there if you want the database:

```bash
framed-server --output output.txt
```

Logs go to stderr.

| Option           | Env variable   | Default      | Description |
|------------------|----------------|--------------|-------------|
| `--host`         | –              | `0.0.0.0`    | Address to listen on (all interfaces by default). |
| `--port`         | `SERVER_PORT`  | `9000`       | TCP port, 0–65535; `0` lets the OS pick a free port (logged at start). |
| `--output`       | –              | `output.txt` | Output file. Opened in append mode: existing content is kept. |
| `--db-dsn`       | `DB_DSN`       | not set      | PostgreSQL connection string. If set, every message is also inserted into `received_message`. |
| `--idle-timeout` | `IDLE_TIMEOUT` | `30`         | Seconds without any data after which a connection is closed; also the longest wait for active connections on Ctrl+C. Must be > 0. |

Exit codes:

| Code | Meaning |
|------|---------|
| 0    | Stopped with Ctrl+C. |
| 2    | Cannot listen on the address/port, cannot connect to the database at start (the server does not start), or invalid command-line arguments. |

### 4. Client

Terminal 2, any terminal (same command in PowerShell, CMD and bash), while the
server is running in terminal 1:

```bash
framed-client --input samples/sample-input-hr.bin
```

| Option      | Env variable  | Default     | Description |
|-------------|---------------|-------------|-------------|
| `--host`    | –             | `127.0.0.1` | Server address. |
| `--port`    | `SERVER_PORT` | `9000`      | Server port, 1–65535. |
| `--input`   | –             | (required)  | File with frames to send. |
| `--timeout` | –             | `5.0`       | Socket timeout in seconds for connecting and for each send; must be > 0. |

The client reads and validates the whole file before connecting: every frame must
be well-formed and no message may contain a control character (`0x00–0x1F`,
`0x7F`, `0x80–0x9F`, including CR and LF). If anything is invalid, nothing is
sent.

Exit codes:

| Code | Meaning |
|------|---------|
| 0    | All frames sent. An empty file also exits with 0 (warning logged, no connection made). |
| 1    | Invalid frame or a message with a control character (e.g. CR/LF, NUL) in the input file, or the input file cannot be read. |
| 2    | Cannot connect to or send to the server, or invalid command-line arguments. |

## Example

With the server running in terminal 1 as above, in terminal 2 (any terminal):

```bash
framed-client --input samples/sample-input-hr.bin
```

Client log:

```
... INFO client: sent 3 messages to 127.0.0.1:9000
```

`output.txt` (UTF-8), identical to `samples/expected-hr.txt`:

```
UPLATA|ČĆŽŠĐ|100.50|HRK
STORNO|žćčšđ|42.00|EUR
KRAJ
```

With `DB_DSN` set in the server's terminal, the same three messages are stored in
the database. To see them, in any terminal (same command in PowerShell, CMD and
bash; `psql` runs inside the container):

```bash
docker compose exec db psql -U app -d messages -c "SELECT seq_no, msg_kind, tx_type, tx_id, amount, currency FROM received_message ORDER BY id"
```

```
 seq_no |  msg_kind   | tx_type | tx_id | amount | currency
--------+-------------+---------+-------+--------+----------
      1 | TRANSACTION | UPLATA  | ČĆŽŠĐ | 100.50 | HRK
      2 | TRANSACTION | STORNO  | žćčšđ |  42.00 | EUR
      3 | CONTROL     |         |       |        |
```

## Tests

Without a database (PostgreSQL tests are skipped), any terminal with the venv
activated (same command in PowerShell, CMD and bash):

```bash
pytest
```

With the database from `docker compose up -d`: set `DB_DSN` in the same terminal
as shown in [Environment variables](#2-environment-variables), then (same
command in PowerShell, CMD and bash):

```bash
pytest -v
```

The database tests insert rows under a fresh session id or into a temporary
`test_<uuid>` schema and remove them afterwards. Integration tests start their
own server on a free port, so no server needs to be running.

Lint (same command in PowerShell, CMD and bash):

```bash
ruff check .
```

## Project structure

```
src/framed_msg/
  framing.py   frame format: read, validate, encode (shared by client and server)
  codec.py     ISO-8859-2 decoding, rejects control characters in payload
  storage.py   message classification, FileSink, PostgresSink
  server.py    threaded TCP server (framed-server)
  client.py    TCP client (framed-client)
db/schema.sql  received_message table
tools/gen_samples.py  regenerates samples/
tests/         unit and integration tests
```

## Design notes

See [DESIGN.md](DESIGN.md).
