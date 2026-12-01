"""Dekodiranje payloada iz ISO-8859-2 u Python str (izlaz se piše kao UTF-8)."""

import re

PAYLOAD_ENCODING = "iso-8859-2"  # strogo; cp1250 se razlikuje upravo na Š, Ž, š, ž

# C0 (0x00-0x1F), DEL (0x7F) i C1 (0x80-0x9F). U ISO-8859-2 ti se bajtovi preslikavaju
# 1:1 na iste Unicode kontrolne znakove, pa provjera na bajtovima daje i točnu poziciju.
# Odbijamo sve, ne samo CR/LF: NUL PostgreSQL ne prima u TEXT, a npr. 0x85 (NEL),
# 0x0B ili 0x1C-0x1E alati koji poštuju Unicode (str.splitlines) vide kao prijelom retka.
_CONTROL_RE = re.compile(rb"[\x00-\x1f\x7f-\x9f]")

_CONTROL_NAMES = {
    0x00: "NUL",
    0x09: "TAB",
    0x0A: "LF, line break",
    0x0D: "CR, line break",
    0x7F: "DEL",
    0x85: "NEL, next line",
}


def decode_payload(payload: bytes) -> str:
    """Dekodira payload iz ISO-8859-2.

    Baca ValueError ako payload sadrži kontrolni znak (C0, DEL ili C1), jer bi
    pokvario pravilo "jedna poruka po liniji" u izlazu ili upis u bazu.
    """
    match = _CONTROL_RE.search(payload)
    if match:
        code = payload[match.start()]
        name = _CONTROL_NAMES.get(code)
        desc = f"0x{code:02X} ({name})" if name else f"0x{code:02X}"
        raise ValueError(
            f"payload contains control character {desc} at payload byte {match.start()}; "
            "only printable characters are allowed"
        )
    return payload.decode(PAYLOAD_ENCODING)
