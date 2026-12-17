"""Readable names for spots (no dependencies, so it is easy to test)."""
from __future__ import annotations


def format_name(doc: dict | None) -> str | None:
    """'Kootwijkerduinweg, Kootwijk' from a PDOK Locatieserver document."""
    if not doc:
        return None
    street = doc.get("straatnaam")
    place = doc.get("woonplaatsnaam") or doc.get("gemeentenaam")
    if street and place:
        return f"{street}, {place}"
    if street or place:
        return street or place
    return doc.get("weergavenaam")
