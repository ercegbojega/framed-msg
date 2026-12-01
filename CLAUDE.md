# framed-msg — upute za Claudea

Ovo je zadatak za razgovor za posao. Patrik mora razumjeti i znati obraniti svaku liniju koda.

## Podjela posla
- Claude smije pisati sve datoteke, uključujući `src/framed_msg/framing.py` i testove.
- Nakon svake implementacije ukratko na hrvatskom objasni ključne odluke i rubne
  slučajeve, tako da ih Patrik može obraniti na razgovoru.
- Prije izmjene datoteke koja već ima implementiran kod, ukratko reci što ćeš promijeniti.
- Nakon svake izmjene pokreni `pytest` i `ruff check .`.

## Pravila koda
- Python 3.11+, samo stdlib + psycopg 3; bez novih ovisnosti bez dogovora.
- Novac uvijek `Decimal` / `NUMERIC`, nikad float.
- Enkodiranje payloada je strogo `iso-8859-2` (ne cp1250); izlaz UTF-8, `\n`.
- Poruke grešaka moraju reći što je krivo i gdje (offset ili session/seq).

## Komunikacija
- Objašnjenja na hrvatskom.
- Komentari i docstringovi u kodu na hrvatskom.
- Imena varijabli, funkcija, klasa i poruke u logovima ostaju na engleskom.
- Commit poruke na hrvatskom, kratke, u prošlom vremenu (npr. 'Dodano ...').
