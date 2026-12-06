"""Aufteilung in Kalibrier- und Prüfteil und Erkennung von Dubletten.

Die Aufteilung ist je Klasse geschichtet. Jede Klasse erhält einen eigenen Zufallsgenerator
aus Startwert und Klassenname, die Einträge werden vorher nach Kennung sortiert. Damit hängt
die Aufteilung einer Klasse weder von der Reihenfolge der Eingabe noch von anderen Klassen ab.
"""

from __future__ import annotations

import zlib
from collections import defaultdict
from collections.abc import Iterable

import numpy as np

CALIBRATION = "kalibrierung"
TEST = "pruefung"
DEFAULT_FRACTION = 0.4
MAX_HAMMING = 6


def stratified(
    items: Iterable[tuple[str, str]], *, fraction: float = DEFAULT_FRACTION, seed: int
) -> dict[str, str]:
    """Kennung zu Teil. `fraction` ist der Anteil des Kalibrierteils je Klasse."""
    if not 0 <= fraction <= 1:
        raise ValueError("Der Anteil liegt zwischen 0 und 1.")
    by_class: dict[str, list[str]] = defaultdict(list)
    for item_id, label in items:
        by_class[label].append(item_id)
    result: dict[str, str] = {}
    for label in sorted(by_class):
        ids = sorted(by_class[label])
        rng = np.random.default_rng([seed, zlib.crc32(label.encode("utf-8"))])
        order = rng.permutation(len(ids))
        calibration = round(len(ids) * fraction)
        for rank, index in enumerate(order):
            result[ids[int(index)]] = CALIBRATION if rank < calibration else TEST
    return result


def duplicate_groups(hashes: dict[str, str], max_distance: int = MAX_HAMMING) -> dict[str, str]:
    """Kennung zu Gruppe für Bilder mit Wahrnehmungs-Hash im Abstand bis `max_distance`.

    Gruppen entstehen transitiv. Die Gruppe heißt nach ihrer kleinsten Kennung. Einträge ohne
    Doppel erscheinen nicht im Ergebnis."""
    ids = sorted(hashes)
    values = [int(hashes[i], 16) for i in ids]
    parent = list(range(len(ids)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            if (values[i] ^ values[j]).bit_count() <= max_distance:
                a, b = root(i), root(j)
                if a != b:
                    parent[max(a, b)] = min(a, b)
    members: dict[int, list[str]] = defaultdict(list)
    for index, item_id in enumerate(ids):
        members[root(index)].append(item_id)
    return {item_id: group[0] for group in members.values() if len(group) > 1 for item_id in group}


def keep_first(groups: dict[str, str]) -> set[str]:
    """Kennungen, die als Doppel entfallen. Je Gruppe bleibt der erste Eintrag."""
    return {item_id for item_id, group in groups.items() if item_id != group}
