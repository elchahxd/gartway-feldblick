"""Satz 3: Aufnahmearten für die Bildzuordnung.

Kandidaten je Klasse
- Nahaufnahme aus Satz 1 (iNaturalist-Fotos)
- Draufsicht aus dem Eindhoven Wildflower Dataset, Landschaftstypen Sumpf und Stadt, die
  in Satz 4 nicht vorkommen
- Luftbild aus Satz 2 (NEON-Orthofotos)
- Schrägaufnahme und Landschaft aus Kategorien von Wikimedia Commons mit offener Lizenz

Das Label kommt aus Quelle oder Kategorie. Eine Sichtprüfung auf Übersichtsbildern bestätigt,
ändert oder verwirft es. Die Entscheidungen stehen in `daten/pruefsaetze/aufnahmearten/
sichtpruefung.json`, Kandidaten ohne Entscheidung bleiben mit `sichtpruefung: offen` im Satz.
Die Übersichtsbilder entstehen im Datenverzeichnis unter `uebersicht/`.
"""

from __future__ import annotations

import asyncio
import html
import json
import os
import re
import shutil
import zlib
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from feldblick.validation import fetch, licenses, split
from feldblick.validation import manifest as manifest_module
from feldblick.validation.manifest import Entry, Manifest, Source
from feldblick.validation.sets import flowers
from feldblick.validation.sets.common import Context, bounded, finish

SLUG = "aufnahmearten"
NAME = "Aufnahmearten"
COMMONS = "https://commons.wikimedia.org/w/api.php"
CANDIDATES = {"CLOSEUP": 60, "TOPDOWN": 55, "AERIAL": 50, "OBLIQUE": 70, "LANDSCAPE": 70}
CATEGORIES = {
    "OBLIQUE": ["Flower meadows"],
    "LANDSCAPE": ["Landscapes of Germany", "Fields in Germany"],
}
EWD_TYPES = ("Marsh", "Urban")
THUMB_WIDTH = 1024
CHECK_FILE = "sichtpruefung.json"
SHEET_COLUMNS = 6
SHEET_ROWS = 5
TILE = 220
_TAGS = re.compile(r"<[^>]+>")


def draw(keys: list[str], count: int, seed: int, label: str) -> list[str]:
    ordered = sorted(keys)
    rng = np.random.default_rng([seed, zlib.crc32(label.encode("utf-8"))])
    picks = rng.choice(len(ordered), size=min(count, len(ordered)), replace=False)
    return sorted(ordered[int(i)] for i in picks)


def link(source: Path, target: Path) -> None:
    """Harter Link auf die Datei des anderen Satzes, sonst eine Kopie."""
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)


def from_set(ctx: Context, slug: str, label: str) -> list[dict[str, Any]]:
    """Kandidaten aus einem bereits gebauten Satz. Die Bilder werden verlinkt."""
    built = manifest_module.read(ctx.manifest_dir(slug) / manifest_module.MANIFEST_NAME)
    by_id = {e.id: e for e in built.entries if e.file}
    chosen = draw(list(by_id), CANDIDATES[label], ctx.seed, label)
    result = []
    for entry_id in chosen:
        entry = by_id[entry_id]
        assert entry.file is not None
        suffix = Path(entry.file).suffix
        target = f"bilder/{label.lower()}-{entry_id}{suffix}"
        link(ctx.data(slug) / entry.file, ctx.data(SLUG) / target)
        result.append(
            {
                "id": f"{label.lower()}-{entry_id}",
                "source": entry.source,
                "external_id": entry.external_id,
                "media_url": str(entry.media_url) if entry.media_url else None,
                "file": target,
                "sha256": entry.sha256,
                "license": entry.license,
                "creator": entry.creator,
                "source_dataset": f"Satz {slug}, Eintrag {entry_id}",
                "klasse": label,
            }
        )
    return result


async def from_ewd(ctx: Context) -> list[dict[str, Any]]:
    data = await flowers.listing(ctx, SLUG)
    by_kind = flowers.pairs(data)
    stems = [s for kind in EWD_TYPES for s in by_kind.get(kind, {})]
    kinds = {s: kind for kind in EWD_TYPES for s in by_kind.get(kind, {})}
    chosen = draw(stems, CANDIDATES["TOPDOWN"], ctx.seed, "TOPDOWN")

    async def load(stem: str) -> dict[str, Any]:
        image = by_kind[kinds[stem]][stem]["bild"]
        url = flowers.access_url(image["id"])
        target = f"bilder/topdown-ewd-{stem}.jpg"
        digest = await fetch.download(ctx.http, url, ctx.data(SLUG) / target)
        return {
            "id": f"topdown-ewd-{stem}",
            "source": "dataverse",
            "external_id": stem,
            "media_url": url,
            "file": target,
            "sha256": digest,
            "license": "CC-BY-4.0",
            "creator": "Gerard Schouten, Bas S. H. T. Michielsen, Barbara Gravendeel",
            "source_dataset": f"Eindhoven Wildflower Dataset, doi:{flowers.DOI}",
            "klasse": "TOPDOWN",
        }

    return await bounded([partial(load, s) for s in chosen], 2)


def _artist(meta: dict[str, Any]) -> str:
    raw = str((meta.get("Artist") or {}).get("value") or "")
    return html.unescape(_TAGS.sub("", raw)).strip()[:300] or "unbekannt"


async def commons_members(ctx: Context, category: str) -> list[dict[str, Any]]:
    """Dateien einer Kategorie mit Lizenz, Urheber und Vorschauadresse, zwischengespeichert."""
    cache = f"commons-{re.sub(r'[^a-z0-9]+', '-', category.lower())}.json"
    cached = ctx.cached_json(SLUG, cache)
    if cached is not None:
        return list(cached)
    titles: list[str] = []
    params: dict[str, Any] = {
        "action": "query",
        "format": "json",
        "list": "categorymembers",
        "cmtitle": f"Category:{category}",
        "cmtype": "file",
        "cmlimit": 500,
    }
    while True:
        response = await ctx.http.get(COMMONS, params=params)
        response.raise_for_status()
        data = response.json()
        titles += [m["title"] for m in data["query"]["categorymembers"]]
        if "continue" not in data:
            break
        params.update(data["continue"])
    files: list[dict[str, Any]] = []
    for start in range(0, len(titles), 50):
        response = await ctx.http.get(
            COMMONS,
            params={
                "action": "query",
                "format": "json",
                "titles": "|".join(titles[start : start + 50]),
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|mime|size|sha1",
                "iiurlwidth": THUMB_WIDTH,
            },
        )
        response.raise_for_status()
        for page in response.json()["query"]["pages"].values():
            info = (page.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata") or {}
            files.append(
                {
                    "title": page["title"],
                    "mime": info.get("mime"),
                    "thumb": info.get("thumburl"),
                    "page": info.get("descriptionurl"),
                    "license": (meta.get("LicenseShortName") or {}).get("value"),
                    "license_url": (meta.get("LicenseUrl") or {}).get("value"),
                    "artist": _artist(meta),
                    "width": info.get("width"),
                    "height": info.get("height"),
                }
            )
    files.sort(key=lambda f: f["title"])
    ctx.store_json(SLUG, cache, files)
    return files


async def from_commons(ctx: Context, label: str, rejected: dict[str, int]) -> list[dict[str, Any]]:
    pool: dict[str, dict[str, Any]] = {}
    for category in CATEGORIES[label]:
        for item in await commons_members(ctx, category):
            if item["mime"] != "image/jpeg" or not item["thumb"]:
                continue
            code = licenses.acceptable(item["license_url"] or item["license"])
            if code is None:
                rejected[label] = rejected.get(label, 0) + 1
                continue
            pool.setdefault(item["title"], item | {"code": code, "category": category})
    chosen = draw(list(pool), CANDIDATES[label], ctx.seed, label)

    async def load(title: str) -> dict[str, Any]:
        item = pool[title]
        key = f"{zlib.crc32(title.encode('utf-8')):08x}"
        target = f"bilder/{label.lower()}-commons-{key}.jpg"
        digest = await fetch.download(ctx.http, item["thumb"], ctx.data(SLUG) / target)
        return {
            "id": f"{label.lower()}-commons-{key}",
            "source": "commons",
            "external_id": title[:200],
            "media_url": item["thumb"],
            "file": target,
            "sha256": digest,
            "license": item["code"],
            "creator": item["artist"],
            "source_dataset": f"Wikimedia Commons, Kategorie {item['category']}",
            "klasse": label,
            "seite": item["page"],
        }

    return await bounded([partial(load, t) for t in chosen], 2)


def contact_sheets(folder: Path, candidates: list[dict[str, Any]]) -> list[Path]:
    """Übersichtsbilder mit Nummern für die Sichtprüfung, je Klasse eigene Bögen."""
    target = folder / "uebersicht"
    target.mkdir(parents=True, exist_ok=True)
    sheets: list[Path] = []
    index: dict[str, str] = {}
    per_sheet = SHEET_COLUMNS * SHEET_ROWS
    by_class: dict[str, list[dict[str, Any]]] = {}
    for item in candidates:
        by_class.setdefault(item["klasse"], []).append(item)
    for label, items in sorted(by_class.items()):
        for page, start in enumerate(range(0, len(items), per_sheet), start=1):
            sheet = Image.new("RGB", (SHEET_COLUMNS * TILE, SHEET_ROWS * TILE), "white")
            pen = ImageDraw.Draw(sheet)
            for offset, item in enumerate(items[start : start + per_sheet]):
                number = f"{label[:2]}{start + offset + 1:02d}"
                index[number] = item["id"]
                with Image.open(folder / item["file"]) as image:
                    image.draft("RGB", (TILE * 2, TILE * 2))
                    thumb = image.convert("RGB")
                    thumb.thumbnail((TILE - 8, TILE - 24))
                x, y = (offset % SHEET_COLUMNS) * TILE, (offset // SHEET_COLUMNS) * TILE
                sheet.paste(thumb, (x + 4, y + 20))
                pen.rectangle((x, y, x + 60, y + 18), fill="black")
                pen.text((x + 4, y + 3), number, fill="white")
            path = target / f"{label.lower()}-{page}.jpg"
            sheet.save(path, quality=80)
            sheets.append(path)
    (target / "nummern.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    return sheets


def decisions(ctx: Context) -> dict[str, dict[str, str]]:
    path = ctx.manifest_dir(SLUG) / CHECK_FILE
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return dict(data["entscheidungen"])


async def build(ctx: Context) -> Manifest:
    folder = ctx.data(SLUG)
    rejected: dict[str, int] = {}
    candidates = from_set(ctx, "pflanzen-de-2026", "CLOSEUP")
    candidates += from_set(ctx, "baumkronen-neon", "AERIAL")
    candidates += await from_ewd(ctx)
    for label in CATEGORIES:
        candidates += await from_commons(ctx, label, rejected)
    sheets = await asyncio.to_thread(contact_sheets, folder, candidates)
    ctx.log(f"{SLUG}: {len(candidates)} Kandidaten, {len(sheets)} Übersichtsbilder")
    checked = decisions(ctx)
    kept: list[dict[str, Any]] = []
    for item in candidates:
        decision = checked.get(item["id"])
        if decision is None:
            kept.append(item | {"final": item["klasse"], "pruefung": "offen"})
        elif decision["entscheidung"] == "verworfen":
            continue
        else:
            final = decision.get("klasse", item["klasse"])
            state = "bestaetigt" if final == item["klasse"] else "geaendert"
            kept.append(item | {"final": final, "pruefung": state, "grund": decision.get("grund")})
    parts = split.stratified([(i["id"], i["final"]) for i in kept], fraction=0.4, seed=ctx.seed)
    entries = []
    for item in kept:
        labels: dict[str, Any] = {
            "klasse": item["final"],
            "klasse_aus_quelle": item["klasse"],
            "sichtpruefung": item["pruefung"],
            "vorlaeufig": True,
        }
        if item.get("grund"):
            labels["grund"] = item["grund"]
        if item.get("seite"):
            labels["seite"] = item["seite"]
        entries.append(
            Entry(
                id=item["id"],
                source=item["source"],
                external_id=item["external_id"],
                media_url=item["media_url"],
                file=item["file"],
                sha256=item["sha256"],
                license=item["license"],
                creator=item["creator"],
                source_dataset=item["source_dataset"],
                labels=labels,
                split=parts[item["id"]],
            )
        )
    per_class: dict[str, int] = {}
    states: dict[str, int] = {}
    for entry in entries:
        per_class[entry.labels["klasse"]] = per_class.get(entry.labels["klasse"], 0) + 1
        states[entry.labels["sichtpruefung"]] = states.get(entry.labels["sichtpruefung"], 0) + 1
    counts = {
        "kandidaten": len(candidates),
        "je_klasse": dict(sorted(per_class.items())),
        "sichtpruefung": dict(sorted(states.items())),
        "verworfen": len(candidates) - len(entries),
        "lizenz_abgewiesen": rejected,
    }
    return finish(
        ctx,
        slug=SLUG,
        name=NAME,
        kind="CAPTURE_KIND",
        selection={
            "kandidaten_je_klasse": CANDIDATES,
            "kategorien": CATEGORIES,
            "draufsicht_landschaftstypen": list(EWD_TYPES),
            "vorschaubreite_commons": THUMB_WIDTH,
            "kalibrieranteil": 0.4,
        },
        sources=[
            Source(
                name="Wikimedia Commons",
                url="https://commons.wikimedia.org",
                license="je Datei, hier nur offene Lizenzen ohne NC und ND",
                citation="Wikimedia Commons, Urheber und Lizenz je Datei im Manifest.",
                retrieved_at=ctx.now,
            ),
            flowers.source(ctx),
            Source(
                name="Sätze pflanzen-de-2026 und baumkronen-neon",
                url="https://doi.org/10.15468/ab3s5x",
                license="CC0 1.0, CC BY 4.0",
                citation="Datenblätter der Sätze pflanzen-de-2026 und baumkronen-neon.",
                retrieved_at=ctx.now,
            ),
        ],
        counts=counts,
        entries=entries,
    )
