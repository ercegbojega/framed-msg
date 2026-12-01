# framed-msg

[English](README.md) | **Hrvatski**

TCP klijent i server za poruke s prefiksom duljine. Klijent čita datoteku s
frameovima (2-bajtna unsigned big-endian duljina + ISO-8859-2 payload od
1–4096 bajtova), validira cijelu datoteku i šalje frameove serveru. Server
dekodira svaki payload iz ISO-8859-2, dodaje ga kao jedan UTF-8 redak (krajevi
redova `\n`) u izlaznu datoteku i, ako je baza konfigurirana, sprema ga i kao
redak u PostgreSQL, razvrstan kao transakcija, kontrolna poruka ili neparsirana
poruka.

## Preduvjeti

- Python 3.11+
- Docker (za PostgreSQL)

## Instalacija

Windows (CMD):

```bat
python -m venv .venv
.venv\Scripts\activate.bat
pip install -e ".[dev]"
```

Linux / macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Ovo instalira dvije naredbe, `framed-server` i `framed-client` (ekvivalentne
`python -m framed_msg.server` i `python -m framed_msg.client`).

Datoteke `samples/*.bin` službeni su primjeri ulaza iz zadatka.
`python tools/gen_samples.py` reproducira ih bajt po bajt, zajedno s
`samples/expected-*.txt` (s `--out DIR` piše na drugo mjesto).

## Pokretanje

### 1. Baza

```bash
docker compose up -d
```

Ovo pokreće PostgreSQL 16 i pri prvom pokretanju stvara tablicu
`received_message` iz `db/schema.sql`. Pristupni podaci: korisnik `app`,
lozinka `app`, baza `messages`.

Baza je na portu hosta **55432**, ne 5432. Portove 5432–5434 često zauzimaju
lokalno instalirani PostgreSQL serveri (po jedan za svaku verziju), pa bi
konekcija na `localhost:5432` tiho završila na lokalnom serveru umjesto u
kontejneru i pala s "password authentication failed".

### 2. Varijable okruženja

Kod **ne** čita `.env`. Konfiguracija dolazi iz opcija naredbenog retka ili iz
stvarnih varijabli okruženja; `.env.example` samo navodi primjere vrijednosti.

PowerShell:

```powershell
$env:DB_DSN = "postgresql://app:app@localhost:55432/messages"
```

CMD:

```bat
set DB_DSN=postgresql://app:app@localhost:55432/messages
```

bash / zsh:

```bash
export DB_DSN=postgresql://app:app@localhost:55432/messages
```

Bez `DB_DSN` (i bez `--db-dsn`) server piše samo u izlaznu datoteku.

### 3. Server

```bash
framed-server --output output.txt
```

Server radi do Ctrl+C. Logovi idu na stderr.

| Opcija           | Varijabla okruženja | Default      | Opis |
|------------------|---------------------|--------------|------|
| `--host`         | –                   | `0.0.0.0`    | Adresa na kojoj server sluša (po defaultu sva sučelja). |
| `--port`         | `SERVER_PORT`       | `9000`       | TCP port, 0–65535; `0` znači da OS odabere slobodan port (logira se pri startu). |
| `--output`       | –                   | `output.txt` | Izlazna datoteka. Otvara se za dodavanje: postojeći sadržaj ostaje. |
| `--db-dsn`       | `DB_DSN`            | nije zadan   | Connection string za PostgreSQL. Ako je zadan, svaka poruka se upisuje i u `received_message`. |
| `--idle-timeout` | `IDLE_TIMEOUT`      | `30`         | Sekunde bez ikakvih podataka nakon kojih se konekcija zatvara; mora biti > 0. |

Izlazni kodovi:

| Kod | Značenje |
|-----|----------|
| 0   | Zaustavljen s Ctrl+C. |
| 2   | Ne može slušati na adresi/portu, ne može se spojiti na bazu pri startu (server se ne pokreće) ili su argumenti naredbenog retka neispravni. |

### 4. Klijent

```bash
framed-client --input samples/sample-input-hr.bin
```

| Opcija      | Varijabla okruženja | Default     | Opis |
|-------------|---------------------|-------------|------|
| `--host`    | –                   | `127.0.0.1` | Adresa servera. |
| `--port`    | `SERVER_PORT`       | `9000`      | Port servera, 1–65535. |
| `--input`   | –                   | (obavezno)  | Datoteka s frameovima za slanje. |
| `--timeout` | –                   | `5.0`       | Timeout socketa u sekundama za spajanje i za svako slanje. |

Klijent čita i validira cijelu datoteku prije spajanja: svaki frame mora biti
ispravan i nijedna poruka ne smije sadržavati CR ili LF. Ako išta nije
ispravno, ništa se ne šalje.

Izlazni kodovi:

| Kod | Značenje |
|-----|----------|
| 0   | Svi frameovi poslani. Prazna datoteka također završava s 0 (logira se upozorenje, nema spajanja). |
| 1   | Neispravan frame ili poruka s CR/LF u ulaznoj datoteci, ili se ulazna datoteka ne može pročitati. |
| 2   | Ne može se spojiti na server ili mu slati, ili su argumenti naredbenog retka neispravni. |

## Primjer

Dok server radi kao gore:

```bash
framed-client --input samples/sample-input-hr.bin
```

Log klijenta:

```
... INFO client: sent 3 messages to 127.0.0.1:9000
```

`output.txt` (UTF-8), identičan `samples/expected-hr.txt`:

```
UPLATA|ČĆŽŠĐ|100.50|HRK
STORNO|žćčšđ|42.00|EUR
KRAJ
```

Uz postavljen `DB_DSN` iste tri poruke spremaju se u bazu:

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

## Testovi

Bez baze (PostgreSQL testovi se preskaču):

```bash
pytest
```

S bazom iz `docker compose up -d` postavi `DB_DSN` kao gore, zatim:

```bash
pytest -v
```

Testovi baze upisuju retke pod novim session id-jem ili u privremenu shemu
`test_<uuid>` i nakon toga ih brišu. Integracijski testovi pokreću vlastiti
server na slobodnom portu, pa nijedan server ne mora biti pokrenut.

Lint:

```bash
ruff check .
```

## Struktura projekta

```
src/framed_msg/
  framing.py   format framea: čitanje, validacija, kodiranje (dijele ga klijent i server)
  codec.py     dekodiranje iz ISO-8859-2, odbija CR/LF u payloadu
  storage.py   razvrstavanje poruka, FileSink, PostgresSink
  server.py    višenitni TCP server (framed-server)
  client.py    TCP klijent (framed-client)
db/schema.sql  tablica received_message
tools/gen_samples.py  ponovno generira samples/
tests/         unit i integracijski testovi
```

## Bilješke o dizajnu

Vidi [DESIGN.md](DESIGN.md) (na engleskom).
