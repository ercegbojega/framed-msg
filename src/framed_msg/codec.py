"""Dekodiranje payloada iz ISO-8859-2 u Python str (izlaz se piše kao UTF-8)."""

PAYLOAD_ENCODING = "iso-8859-2"  # strogo; cp1250 se razlikuje upravo na Š, Ž, š, ž


def decode_payload(payload: bytes) -> str:
    """Dekodira payload iz ISO-8859-2.

    Baca ValueError ako tekst sadrži '\\r' ili '\\n', jer bi takva poruka
    pokvarila pravilo "jedna poruka po liniji" u izlazu.
    """
    text = payload.decode(PAYLOAD_ENCODING)
    for char, name in (("\r", "CR"), ("\n", "LF")):
        pos = text.find(char)
        if pos != -1:
            raise ValueError(
                f"payload contains line break ({name}) at payload byte {pos}; "
                "output requires one message per line"
            )
    return text
