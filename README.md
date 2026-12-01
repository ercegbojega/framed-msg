# framed-msg

A TCP client and server for length-prefixed messages. The client reads frames
(2-byte big-endian length + ISO-8859-2 payload) from a file and sends them to
the server. The server decodes each payload to UTF-8, appends it as one line
to an output file and stores it in PostgreSQL.

> Work in progress: the protocol module, the client and the server are not
> implemented yet.

## Requirements

- Python 3.11+
- Docker (for PostgreSQL)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
docker compose up -d          # starts PostgreSQL and creates the table from db/schema.sql
python tools/gen_samples.py   # writes samples/*.bin and samples/expected-*.txt
```

## Run

_TODO: server and client commands and parameters._

## Tests

```bash
pytest
```

## Design notes

See [DESIGN.md](DESIGN.md).
