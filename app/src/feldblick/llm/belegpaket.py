"""Belegpaket im festen Prompt-Format.

Ein Sprachmodell erhält Belege als nummerierte Zeilen in einem Block:

    <belege>
    [B1] Bellis perennis wurde auf 3 von 5 Probeflächen bestimmt.
    [B2] Laut BfN liegt die Fläche im FFH-Gebiet Auenwald.
    </belege>

Jede Aussage der Antwort nennt die Marken der Belege, auf die sie sich stützt. Der
Simulator in `tools/llm-simulator` liest dasselbe Format.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

OPEN = "<belege>"
CLOSE = "</belege>"
LINE = re.compile(r"^\[(B\d+)\] (.+)$")


@dataclass(frozen=True)
class Item:
    marker: str
    text: str


def render(texts: list[str]) -> tuple[str, list[Item]]:
    """Block mit fortlaufenden Marken. Zeilenumbrüche in Belegen werden zu Leerzeichen."""
    items = [Item(f"B{i}", " ".join(t.split())) for i, t in enumerate(texts, start=1)]
    lines = [OPEN, *(f"[{item.marker}] {item.text}" for item in items), CLOSE]
    return "\n".join(lines), items


def parse(text: str) -> list[Item]:
    """Belege aus einem Block, für Prüfungen und den Simulator."""
    start = text.find(OPEN)
    end = text.find(CLOSE, start)
    if start < 0 or end < 0:
        return []
    items = []
    for line in text[start + len(OPEN) : end].splitlines():
        match = LINE.match(line.strip())
        if match:
            items.append(Item(match[1], match[2]))
    return items
