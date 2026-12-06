"""Abschnitte aus dem Text der Seiten.

Ein Abschnitt endet spätestens am Ende seiner Seite, damit jede Fundstelle genau eine Seite
nennt. Innerhalb einer Seite werden Sätze zu Abschnitten von rund `TARGET` Zeichen
zusammengefasst, höchstens `LIMIT` Zeichen. Trennstriche am Zeilenende vor einem
Kleinbuchstaben werden entfernt, Zeilen eines Absatzes zu einer Zeile verbunden. Eine kurze
Zeile ohne Satzzeichen am Ende nach einem abgeschlossenen Satz gilt als Überschrift und bleibt
eine eigene Zeile, damit sie nicht mit dem folgenden Satz verschmilzt.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

TARGET = 700
LIMIT = 1400
HEADING = 80
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
HYPHEN = re.compile(r"(\w)-[ \t]*\n\s*(?=[a-zäöüß])")
SENTENCE = re.compile(r"\n|(?<=[.!?])\s+(?=[A-ZÄÖÜ0-9„\"(])")
CLOSED = (".", "!", "?", ":")


@dataclass(frozen=True)
class Section:
    page: int
    content: str


def _heading(line: str, block: list[str]) -> bool:
    return (
        len(line) <= HEADING
        and not line.endswith((*CLOSED, ",", ";", "-"))
        and line[:1].isupper()
        and (not block or block[-1].endswith(CLOSED))
    )


def blocks(text: str) -> list[str]:
    """Überschriften und Absätze einer Seite, je als eine Zeile ohne Steuerzeichen."""
    found: list[str] = []
    block: list[str] = []
    for raw in HYPHEN.sub(r"\1", CONTROL.sub(" ", text)).splitlines():
        line = " ".join(raw.split())
        if not line or _heading(line, block):
            if block:
                found.append(" ".join(block))
            block = []
            if line:
                found.append(line)
            continue
        block.append(line)
    if block:
        found.append(" ".join(block))
    return found


def _pieces(text: str) -> Iterator[tuple[str, bool]]:
    """Sätze eines Blocks, der erste mit der Angabe, dass ein neuer Block beginnt."""
    first = True
    for sentence in SENTENCE.split(text):
        rest = sentence.strip()
        while len(rest) > LIMIT:
            cut = rest.rfind(" ", 0, LIMIT)
            cut = cut if cut > 0 else LIMIT
            yield rest[:cut].strip(), first
            first = False
            rest = rest[cut:].strip()
        if rest:
            yield rest, first
            first = False


def split_pages(pages: list[str]) -> list[Section]:
    """Abschnitte in der Reihenfolge der Seiten. Seiten zählen ab 1."""
    sections: list[Section] = []
    for number, raw in enumerate(pages, start=1):
        current = ""
        for block in blocks(raw):
            for piece, new_block in _pieces(block):
                if current and len(current) + 1 + len(piece) > LIMIT:
                    sections.append(Section(number, current))
                    current = ""
                if current:
                    current += ("\n" if new_block else " ") + piece
                else:
                    current = piece
                if len(current) >= TARGET:
                    sections.append(Section(number, current))
                    current = ""
        if current:
            sections.append(Section(number, current))
    return sections
