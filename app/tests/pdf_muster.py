"""Muster-PDF für Tests, ohne Bibliothek aus einfachen PDF-Objekten gebaut.

Jede Seite trägt Textzeilen in Helvetica mit WinAnsiEncoding, damit Umlaute ankommen.
"""

from __future__ import annotations


def _text(zeile: str) -> str:
    return zeile.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def muster_pdf(seiten: list[list[str]], *, zusatz: bytes = b"") -> bytes:
    """PDF mit einer Seite je Liste von Zeilen. `zusatz` landet als weiteres Objekt im Katalog,
    etwa eine OpenAction mit JavaScript."""
    objekte: list[bytes] = []
    anzahl = len(seiten)
    erste_seite = 4
    kinder = " ".join(f"{erste_seite + 2 * i} 0 R" for i in range(anzahl))
    katalog = b"<< /Type /Catalog /Pages 2 0 R " + zusatz + b">>"
    objekte.append(katalog)
    objekte.append(f"<< /Type /Pages /Kids [{kinder}] /Count {anzahl} >>".encode())
    objekte.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )
    for i, zeilen in enumerate(seiten):
        inhalt_nr = erste_seite + 2 * i + 1
        objekte.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {inhalt_nr} 0 R >>".encode()
        )
        befehle = ["BT", "/F1 11 Tf", "14 TL", "56 780 Td"]
        for zeile in zeilen:
            befehle.append(f"({_text(zeile)}) Tj T*")
        befehle.append("ET")
        strom = "\n".join(befehle).encode("cp1252")
        objekte.append(
            b"<< /Length " + str(len(strom)).encode() + b" >>\nstream\n" + strom + b"\nendstream"
        )
    ausgabe = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    stellen = []
    for nummer, objekt in enumerate(objekte, start=1):
        stellen.append(len(ausgabe))
        ausgabe += f"{nummer} 0 obj\n".encode() + objekt + b"\nendobj\n"
    xref = len(ausgabe)
    ausgabe += f"xref\n0 {len(objekte) + 1}\n0000000000 65535 f \n".encode()
    for stelle in stellen:
        ausgabe += f"{stelle:010d} 00000 n \n".encode()
    ausgabe += (
        f"trailer\n<< /Size {len(objekte) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(ausgabe)
