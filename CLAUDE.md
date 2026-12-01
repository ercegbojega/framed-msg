# framed-msg — upute za Claudea

Ovo je zadatak za razgovor za posao. Patrik mora razumjeti i znati obraniti svaku liniju koda.

## Podjela posla
- `src/framed_msg/framing.py` i `tests/test_framing.py` piše Patrik. Ne mijenjaj ih
  osim ako izričito ne zatraži. Kad ih pregledavaš, ukaži na problem i objasni ga,
  ne piši gotovo rješenje.
- Boilerplate (CLI argumenti, Docker, README, DESIGN, logiranje) smiješ pisati,
  ali prije izmjene ukratko reci što ćeš promijeniti.
- Nakon svake izmjene pokreni `pytest` i `ruff check .`.

## Pravila koda
- Python 3.11+, samo stdlib + psycopg 3; bez novih ovisnosti bez dogovora.
- Novac uvijek `Decimal` / `NUMERIC`, nikad float.
- Enkodiranje payloada je strogo `iso-8859-2` (ne cp1250); izlaz UTF-8, `\n`.
- Poruke grešaka moraju reći što je krivo i gdje (offset ili session/seq).

## Komunikacija
- Objašnjenja na hrvatskom, kod i komentari na engleskom.
- Commit poruke na engleskom, kratke, u imperativu.
