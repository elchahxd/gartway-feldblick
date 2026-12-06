"""Deterministische Ergebnisse je Analyseart aus einem Hash des Bildes und festen Regeln."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from analyse_simulator import beispiele, wiese
from analyse_simulator.scenarios import Scenario
from feldblick_protokoll.loop import AnalysisError
from feldblick_protokoll.messages import ClaimedJob
from feldblick_protokoll.payloads import (
    CLUSTER_PALETTE,
    HABITATS,
    Box,
    CaptureKindPayload,
    ClusterShare,
    CrownPayload,
    DetectionItem,
    DetectionPayload,
    HabitatPayload,
    ImageDescriptionPayload,
    SpeciesPayload,
    StructurePayload,
    TaxonScore,
)

CLASSES = ("CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL")
# Okabe-Ito, unterscheidbar bei Farbfehlsichtigkeit
PALETTE = CLUSTER_PALETTE
DETECTION_TILE = 1024
CROWN_TILE = 400


def image_seed(path: Path, seed: int, extra: str = "") -> int:
    digest = hashlib.sha256(path.read_bytes() + extra.encode()).digest()
    return int.from_bytes(digest[:8], "big") ^ seed


def load_image(path: Path) -> Image.Image:
    with Image.open(path) as image:
        image.load()
        return ImageOps.exif_transpose(image).convert("RGB")


def _distribution(weights: np.ndarray, classes: tuple[str, ...] = CLASSES) -> dict[str, float]:
    weights = np.clip(weights, 1e-6, None)
    weights = weights / weights.sum()
    values = [round(float(w), 6) for w in weights]
    values[int(np.argmax(values))] += round(1.0 - sum(values), 6)
    return dict(zip(classes, values, strict=True))


def _subjects(job: ClaimedJob, rng: np.random.Generator, scenario: Scenario) -> dict[str, float]:
    """Verteilung über die Motive des Auftrags. Ohne `sim_motiv` führt die Pflanze, denn die
    Fotos des Simulators zeigen Wiesen. Die Reihenfolge der Motive im Auftrag ist nicht fest."""
    names = tuple(sorted(str(k) for k in job.params["subject_prompts"]))
    forced = job.params.get("sim_motiv")
    default = "pflanze" if "pflanze" in names else names[0]
    main = names.index(str(forced) if forced in names else default)
    if scenario == "unsicher":
        weights = rng.dirichlet([12.0] * len(names))
        weights[main] += 0.05
    else:
        weights = rng.dirichlet([1.0] * len(names)) * 0.15
        weights[main] += 0.85
    return _distribution(weights, names)


def habitat(job: ClaimedJob, path: Path, scenario: Scenario) -> HabitatPayload:
    """Lebensraumtyp aus dem Hash des Bildes, mit `sim_habitat` festlegbar."""
    rng = np.random.default_rng(image_seed(path, job.seed, "lebensraum"))
    forced = job.params.get("sim_habitat")
    main = str(forced) if forced in HABITATS else HABITATS[int(rng.integers(0, len(HABITATS)))]
    weights = rng.dirichlet([1.0] * len(HABITATS)) * 0.2
    weights[HABITATS.index(main)] += 0.8
    weights = np.clip(weights, 1e-6, None)
    weights /= weights.sum()
    values = [round(float(w), 6) for w in weights]
    values[int(np.argmax(values))] += round(1.0 - sum(values), 6)
    return HabitatPayload(
        scores=dict(zip(HABITATS, values, strict=True)),
        prompt_set=str(job.params.get("prompt_set", "simulator")),
    )


FLOWER_COLOURS = (
    ("weiss", "Weiß", "white"),
    ("gelb", "Gelb", "yellow"),
    ("violett", "Violett", "purple"),
)


def colour_shares(image: Image.Image) -> dict[str, float]:
    """Anteile grüner, blühender und bodenfarbener Bildpunkte eines verkleinerten Bildes."""
    small = np.asarray(image.resize((128, 128)), dtype=np.float32)
    r, g, b = small[..., 0], small[..., 1], small[..., 2]
    return {
        "gruen": float(np.mean((g > r * 1.05) & (g > b * 1.05))),
        "weiss": float(np.mean((r > 200) & (g > 200) & (b > 200))),
        "gelb": float(np.mean((r > 180) & (g > 150) & (b < 110))),
        "violett": float(np.mean((b > g * 1.1) & (r > g * 1.05))),
        "boden": float(np.mean((r > g) & (g > b) & (r < 190) & (r - b > 25))),
    }


def image_description(job: ClaimedJob, path: Path, scenario: Scenario) -> ImageDescriptionPayload:
    """Kurze Beschreibung aus Farbanteilen des Bildes. `sim_beschreibung` legt sie fest."""
    forced = job.params.get("sim_beschreibung")
    if isinstance(forced, dict) and forced.get("de") and forced.get("en"):
        return ImageDescriptionPayload(
            de=str(forced["de"]), en=str(forced["en"]), prompt_version="simulator"
        )
    shares = colour_shares(load_image(path))
    if shares["gruen"] > 0.6:
        stand = (
            "Dichter, grüner Bestand aus Gräsern und Kräutern.",
            "Dense green stand of grasses and herbs.",
        )
    elif shares["gruen"] > 0.3:
        stand = (
            "Lückiger Bestand mit grünen und trockenen Anteilen.",
            "Patchy stand with green and dry parts.",
        )
    else:
        stand = (
            "Wenig grüne Vegetation, andere Flächen bestimmen das Bild.",
            "Little green vegetation, other surfaces dominate the image.",
        )
    colours = [(de, en) for key, de, en in FLOWER_COLOURS if shares[key] > 0.01]
    if colours:
        de_list = " und ".join(c[0] for c in colours)
        en_list = " and ".join(c[1] for c in colours)
        flowers = (
            f"Blüten in {de_list} sind über das Bild verstreut.",
            f"Flowers in {en_list} are scattered across the image.",
        )
    else:
        flowers = ("Blüten sind kaum zu sehen.", "Flowers are hardly visible.")
    if shares["boden"] > 0.15:
        soil = (
            "Offener Boden ist an mehreren Stellen sichtbar.",
            "Bare soil is visible in several places.",
        )
    else:
        soil = ("Offener Boden ist kaum sichtbar.", "Bare soil is hardly visible.")
    parts = (stand, flowers, soil)
    return ImageDescriptionPayload(
        de=" ".join(p[0] for p in parts),
        en=" ".join(p[1] for p in parts),
        prompt_version="simulator",
    )


def capture_kind(job: ClaimedJob, path: Path, scenario: Scenario) -> CaptureKindPayload:
    """Aufnahmeart aus Hinweisen der Metadaten, sonst aus dem Hash des Bildes."""
    rng = np.random.default_rng(image_seed(path, job.seed))
    context = job.context
    meta: dict[str, Any] = context.get("metadata") or {}
    forced = job.params.get("sim_capture_kind")
    if forced in CLASSES:
        main = str(forced)
    elif (context.get("geo") or {}).get("epsg") or float(meta.get("flughoehe_m") or 0) > 5:
        main = "AERIAL"
    elif float(meta.get("kameraneigung_grad") or 0) <= -60:
        main = "TOPDOWN"
    else:
        main = CLASSES[int(rng.integers(0, 4))]
    if scenario == "unsicher":
        weights = rng.dirichlet([12.0] * 5)
        weights[CLASSES.index(main)] += 0.05
    else:
        weights = rng.dirichlet([1.0] * 5) * 0.15
        weights[CLASSES.index(main)] += 0.85
    subjects = _subjects(job, rng, scenario) if job.params.get("subject_prompts") else None
    return CaptureKindPayload(
        scores=_distribution(weights),
        prompt_set=str(job.params.get("prompt_set", "simulator")),
        subjects=subjects,
    )


def species(
    job: ClaimedJob, path: Path, candidates_path: Path | None, scenario: Scenario
) -> SpeciesPayload:
    """Rohwerte der 20 besten Kandidaten. Arten derselben Gattung liegen nah beieinander."""
    if candidates_path is None:
        raise AnalysisError("Kandidatenliste fehlt", "eingabe", retryable=False)
    candidates = json.loads(candidates_path.read_text(encoding="utf-8"))
    taxa: list[dict[str, Any]] = candidates["taxa"]
    if not taxa:
        raise AnalysisError("Kandidatenliste ist leer", "eingabe", retryable=False)
    region = job.params.get("region")
    rng = np.random.default_rng(image_seed(path, job.seed, json.dumps(region)))
    count = len(taxa)
    true = int(rng.integers(count))
    logits = rng.normal(0.0, 1.0, count)
    boost = 1.2 if scenario == "unsicher" else 7.0
    image = load_image(path)
    meadow = wiese.indizes(taxa)
    if meadow:
        group = meadow.get(wiese.bluetenfarbe(image)) or meadow["alle"]
        true = group[int(rng.integers(len(group)))]
        for index in meadow["alle"]:
            logits[index] += boost * 0.4
    known = beispiele.finde(image)
    if known is not None:
        width, height = image.size
        share = (
            {k: float(region[k]) / (width if k[0] == "x" else height) for k in region}
            if region
            else None
        )
        position = {str(t.get("canonical_name")): i for i, t in enumerate(taxa)}
        # Ein Ausschnitt ohne Blüte zeigt auf einer Draufsicht vor allem Gras.
        art = beispiele.art_im_ausschnitt(known, share)
        gras = [n for n in wiese.GRAESER if n in position]
        if art is None and gras:
            art = gras[int(rng.integers(len(gras)))]
        source = position.get(art or "")
        if source is not None:
            true = source
        else:
            known = None
    genus = taxa[true].get("genus")
    for index, taxon in enumerate(taxa):
        if genus and taxon.get("genus") == genus and index != true:
            logits[index] += boost * 0.45
    logits[true] += boost
    if known is not None and scenario != "unsicher":
        # Bekanntes Beispielfoto. Die Art aus der Quelle führt mit einem Abstand, der je Bild
        # schwankt, damit Wahrscheinlichkeiten und Vorhersagemengen unterschiedlich ausfallen.
        logits[true] = float(np.max(np.delete(logits, true))) + float(rng.uniform(0.6, 2.6))
    order = np.argsort(-logits, kind="stable")[: min(20, count)]
    return SpeciesPayload(
        candidate_list=str(candidates["id"]),
        region=Box.model_validate(region) if region else None,
        scores=[
            TaxonScore(taxon_key=int(taxa[i]["taxon_key"]), score=round(float(logits[i]), 4))
            for i in order
        ],
    )


def _salient_points(image: Image.Image, rng: np.random.Generator, count: int) -> np.ndarray:
    """Punkte bevorzugt an farbkräftigen Stellen, wie Blüten sie bieten."""
    small = np.asarray(image.resize((64, 64), Image.Resampling.BOX), dtype=np.float32) / 255
    saturation = small.max(axis=2) - small.min(axis=2)
    weights = (saturation**2).ravel() + 1e-4
    cells = rng.choice(weights.size, size=count, p=weights / weights.sum())
    jitter = rng.random((count, 2))
    ys, xs = np.divmod(cells, 64)
    return np.stack([(xs + jitter[:, 0]) / 64, (ys + jitter[:, 1]) / 64], axis=1)


def _box(cx: float, cy: float, size: float, width: int, height: int) -> Box:
    half = size / 2
    x0, y0 = max(cx - half, 0.0), max(cy - half, 0.0)
    x1, y1 = min(cx + half, float(width)), min(cy + half, float(height))
    return Box(
        x0=round(x0, 2), y0=round(y0, 2), x1=round(max(x1, x0 + 1), 2), y1=round(max(y1, y0 + 1), 2)
    )


# Farbklassen der Blüten im Objektsatz `blueten`, siehe config/objekte.yaml
FARBKLASSEN = ("weiss", "gelb", "violett_blau", "rot_rosa")


def _colour_masks(pixels: np.ndarray) -> np.ndarray:
    """Masken für weiße, gelbe, violette oder blaue und rote oder rosa Bildpunkte (4, H, W)."""
    r, g, b = pixels[..., 0], pixels[..., 1], pixels[..., 2]
    high, low = pixels.max(axis=2), pixels.min(axis=2)
    white = (low > 0.72) & (high - low < 0.2)
    yellow = (r > 0.65) & (g > 0.55) & (b < 0.45) & (r - b > 0.3)
    violet = (b > g * 1.12) & (high > 0.35) & ~white
    red = (r > 0.55) & (r > g * 1.35) & (r > b * 1.05) & ~yellow
    return np.stack([white, yellow, violet, red])


def _components(mask: np.ndarray) -> np.ndarray:
    """Zusammenhängende Flächen einer Maske mit Vierer-Nachbarschaft, 0 für Hintergrund."""
    height, width = mask.shape
    big = height * width + 1
    labels = np.where(mask, np.arange(1, mask.size + 1).reshape(mask.shape), big)
    while True:
        padded = np.pad(labels, 1, constant_values=big)
        neighbours = np.minimum.reduce(
            [
                padded[1:-1, 1:-1],
                padded[:-2, 1:-1],
                padded[2:, 1:-1],
                padded[1:-1, :-2],
                padded[1:-1, 2:],
            ]
        )
        updated = np.where(mask, neighbours, big)
        if np.array_equal(updated, labels):
            break
        labels = updated
    return np.where(mask, labels, 0)


# Der Simulator kennt keine Personen. Er nimmt reines Magenta als Person und reines Cyan als
# Kennzeichen, damit Tests das Unkenntlichmachen für öffentliche Ansichten ohne Modell prüfen.
PRIVACY_SET = "privatsphaere"
PRIVACY_MARKS = (("person", (1.0, 0.0, 1.0)), ("kennzeichen", (0.0, 1.0, 1.0)))


def _privacy_marks(image: Image.Image) -> list[tuple[tuple[float, float, float, float], str]]:
    """Flächen in den Markierungsfarben als Rahmen in Anteilen des Bildes."""
    width = 192
    height = max(round(image.height * width / image.width), 1)
    small = np.asarray(image.resize((width, height), Image.Resampling.BOX), dtype=np.float32)
    found: list[tuple[tuple[float, float, float, float], str]] = []
    for label, colour in PRIVACY_MARKS:
        mask = np.abs(small / 255 - np.array(colour, dtype=np.float32)).max(axis=2) < 0.25
        labels = _components(mask)
        for value in np.unique(labels[labels > 0]):
            ys, xs = np.nonzero(labels == value)
            if ys.size < 2:
                continue
            box = (
                xs.min() / width,
                ys.min() / height,
                (xs.max() + 1) / width,
                (ys.max() + 1) / height,
            )
            found.append(((float(box[0]), float(box[1]), float(box[2]), float(box[3])), label))
    return found


def _flower_blobs(image: Image.Image) -> list[tuple[float, float, float, float, int, int]]:
    """Farbige Flecken in Blütengröße als Rahmen in Anteilen des Bildes, mit Farbklasse.

    Liefert x0, y0, x1, y1, die Farbklasse als Index in `FARBKLASSEN` und die Fläche in
    Bildpunkten des verkleinerten Bildes."""
    width = 192
    height = max(round(image.height * width / image.width), 1)
    small = np.asarray(image.resize((width, height), Image.Resampling.BOX), dtype=np.float32)
    masks = _colour_masks(small / 255)
    labels = _components(masks.any(axis=0))
    values, sizes = np.unique(labels[labels > 0], return_counts=True)
    # Eine Fläche über 3 % des Bildes spricht für eine Nahaufnahme. Dann zählen nur die großen
    # Blüten, kleine Flecken im unscharfen Hintergrund nicht.
    closeup = sizes.size > 0 and sizes.max() > 0.03 * width * height
    smallest = 0.01 * width * height if closeup else 3
    largest = width * height if closeup else 0.03 * width * height
    found: list[tuple[float, float, float, float, int, int]] = []
    for value, size in zip(values, sizes, strict=True):
        if not smallest <= size <= largest:
            continue
        ys, xs = np.nonzero(labels == value)
        colour = int(np.argmax(masks[:, ys, xs].sum(axis=1)))
        found.append(
            (
                max(xs.min() - 0.5, 0) / width,
                max(ys.min() - 0.5, 0) / height,
                min(xs.max() + 1.5, width) / width,
                min(ys.max() + 1.5, height) / height,
                colour,
                int(ys.size),
            )
        )
    return sorted(found, key=lambda f: (-f[5], f[0], f[1]))


def _colour_of(image: Image.Image, box: tuple[float, float, float, float]) -> int:
    """Farbklasse der Blüte in einem Rahmen in Anteilen des Bildes."""
    crop = image.crop(
        (
            int(box[0] * image.width),
            int(box[1] * image.height),
            max(int(box[2] * image.width), int(box[0] * image.width) + 1),
            max(int(box[3] * image.height), int(box[1] * image.height) + 1),
        )
    ).resize((24, 24), Image.Resampling.BOX)
    masks = _colour_masks(np.asarray(crop, dtype=np.float32) / 255)
    counts = masks.reshape(4, -1).sum(axis=1)
    return int(np.argmax(counts)) if counts.max() > 0 else 0


def _frame(box: tuple[float, float, float, float], width: int, height: int) -> Box:
    """Rahmen in Pixeln aus Anteilen des Bildes, auf das Bild beschnitten."""
    x0 = min(max(box[0] * width, 0.0), width - 1.0)
    y0 = min(max(box[1] * height, 0.0), height - 1.0)
    x1 = min(max(box[2] * width, x0 + 1.0), float(width))
    y1 = min(max(box[3] * height, y0 + 1.0), float(height))
    return Box(x0=round(x0, 2), y0=round(y0, 2), x1=round(x1, 2), y1=round(y1, 2))


def _label(labels: list[str], colour: int) -> str:
    name = FARBKLASSEN[colour]
    return name if name in labels else labels[0]


def _example_traits(
    inputs: dict[str, Path], examples: list[dict[str, Any]]
) -> tuple[set[str], set[int], list[float]]:
    """Arten, Farbklassen und Flächenanteile der markierten Beispiele.

    Die Art kennt der Simulator nur, wenn das Beispiel auf einem bekannten Beispielfoto auf einer
    annotierten Blüte liegt."""
    species: set[str] = set()
    colours: set[int] = set()
    areas: list[float] = []
    for example in examples:
        path = inputs.get(str(example.get("eingabe")))
        if path is None:
            raise AnalysisError("Beispielfoto fehlt", "eingabe", retryable=False)
        picture = load_image(path)
        x0, y0, x1, y1 = (float(v) for v in example["box"])
        share = (x0 / picture.width, y0 / picture.height, x1 / picture.width, y1 / picture.height)
        colours.add(_colour_of(picture, share))
        areas.append(max(share[2] - share[0], 0.0) * max(share[3] - share[1], 0.0))
        known = beispiele.finde(picture)
        if known is not None and known.get("blueten"):
            region = dict(zip(("x0", "y0", "x1", "y1"), share, strict=True))
            art = beispiele.art_im_ausschnitt(known, region)
            if art is not None:
                species.add(art)
    return species, colours, areas


def _by_example(
    job: ClaimedJob,
    image: Image.Image,
    inputs: dict[str, Path],
    rng: np.random.Generator,
) -> list[tuple[tuple[float, float, float, float], float]]:
    """Rahmen ähnlicher Objekte zu markierten Beispielen.

    Auf bekannten Fotos sind das die annotierten Blüten derselben Art. Sonst sind es farbige
    Flecken in der Farbe der Beispiele und in ähnlicher Größe."""
    species, colours, areas = _example_traits(inputs, list(job.params["beispiele"]))
    known = beispiele.finde(image)
    found: list[tuple[tuple[float, float, float, float], float]] = []
    if species and known is not None and known.get("blueten"):
        for x0, y0, x1, y1, art in known["blueten"]:
            if art not in species or rng.random() < 0.08:
                continue
            spread = rng.normal(0.0, 0.05, 4) * np.array([x1 - x0, y1 - y0, x1 - x0, y1 - y0])
            box = (x0 + spread[0], y0 + spread[1], x1 + spread[2], y1 + spread[3])
            found.append((box, float(rng.beta(7, 2))))
        return found
    smallest, largest = min(areas) / 4, max(areas) * 4
    for blob in _flower_blobs(image)[:120]:
        area = (blob[2] - blob[0]) * (blob[3] - blob[1])
        if blob[4] in colours and smallest <= area <= largest:
            found.append((blob[:4], float(rng.beta(5, 2))))
    return found


def detection(
    job: ClaimedJob, path: Path, scenario: Scenario, inputs: dict[str, Path] | None = None
) -> DetectionPayload:
    """Blütenrahmen aus den Angaben bekannter Beispielfotos, sonst auf farbigen Flecken.

    Bei bekannten Fotos fehlen einige Blüten, die Rahmen streuen leicht, und wenige Fehlalarme
    mit kleinen Werten kommen hinzu, wie bei einem echten Modell. Mit markierten Beispielen
    sucht der Simulator Objekte derselben Art oder derselben Farbe und Größe."""
    image = load_image(path)
    width, height = image.size
    rng = np.random.default_rng(image_seed(path, job.seed, "erkennung"))
    classes = job.params.get("classes")
    labels = list(classes) if isinstance(classes, dict) and classes else ["bluete"]
    tiles = math.ceil(width / DETECTION_TILE) * math.ceil(height / DETECTION_TILE)
    if job.params.get("object_set") == PRIVACY_SET:
        marks = [] if scenario == "leer" else _privacy_marks(image)
        return DetectionPayload(
            prompt_set=str(job.params.get("prompt_set", "simulator")),
            tiles=max(tiles, 1),
            detections=[
                DetectionItem(label=label, score=0.9, box=_frame(box, width, height))
                for box, label in marks
            ],
            object_set=PRIVACY_SET,
            image_size=(width, height),
        )
    boxes: list[tuple[tuple[float, float, float, float], int, float]] = []
    known = beispiele.finde(image)
    examples = job.params.get("beispiele")
    if examples is not None:
        if not isinstance(examples, list) or not examples:
            raise AnalysisError("Beispiele unvollständig", "eingabe", retryable=False)
        labels = [str(job.params.get("label") or "Vorlage")]
    if scenario == "leer":
        pass
    elif examples is not None:
        boxes = [(box, 0, score) for box, score in _by_example(job, image, inputs or {}, rng)]
    elif known is not None and known.get("blueten"):
        for x0, y0, x1, y1, _art in known["blueten"]:
            if rng.random() < 0.08:
                continue
            spread = rng.normal(0.0, 0.05, 4) * np.array([x1 - x0, y1 - y0, x1 - x0, y1 - y0])
            box = (x0 + spread[0], y0 + spread[1], x1 + spread[2], y1 + spread[3])
            boxes.append((box, _colour_of(image, box), float(rng.beta(7, 2))))
        for blob in _flower_blobs(image)[: int(rng.integers(1, 4))]:
            boxes.append((blob[:4], blob[4], float(rng.beta(2, 6))))
    else:
        blobs = _flower_blobs(image)[:60]
        for blob in blobs:
            boxes.append((blob[:4], blob[4], float(rng.beta(5, 2))))
        if not blobs:
            count = int(rng.poisson(6))
            for fx, fy in _salient_points(image, rng, count) if count else []:
                size = float(rng.uniform(0.02, 0.05))
                boxes.append(((fx - size / 2, fy - size / 2, fx + size / 2, fy + size / 2), 0, 0.4))
    items = [
        DetectionItem(
            label=_label(labels, colour), score=round(score, 4), box=_frame(box, width, height)
        )
        for box, colour, score in boxes
    ]
    return DetectionPayload(
        prompt_set=str(job.params.get("prompt_set", "simulator")),
        tiles=max(tiles, 1),
        detections=items,
        object_set=job.params.get("object_set"),
        image_size=(width, height),
    )


def crowns(job: ClaimedJob, path: Path, scenario: Scenario) -> CrownPayload:
    """Kronen auf einem verrauschten Raster mit 4 bis 10 m Durchmesser."""
    image = load_image(path)
    width, height = image.size
    rng = np.random.default_rng(image_seed(path, job.seed, "kronen"))
    geo = job.context.get("geo") or {}
    known = job.params.get("ground_resolution_m") or geo.get("bodenaufloesung_m")
    resolution = float(known or 0.1)
    tiles = max(math.ceil(width / CROWN_TILE) * math.ceil(height / CROWN_TILE), 1)
    items: list[DetectionItem] = []
    if scenario != "leer":
        spacing = max(8.0 / resolution, 6.0)
        cover = float(rng.uniform(0.35, 0.8))
        for row in range(int(height // spacing)):
            for col in range(int(width // spacing)):
                if rng.random() > cover:
                    continue
                diameter = float(rng.uniform(4.0, 10.0)) / resolution
                cx = (col + 0.5 + rng.uniform(-0.25, 0.25)) * spacing
                cy = (row + 0.5 + rng.uniform(-0.25, 0.25)) * spacing
                items.append(
                    DetectionItem(
                        label="Krone",
                        score=round(float(rng.beta(6, 2)), 4),
                        box=_box(cx, cy, min(diameter, spacing), width, height),
                    )
                )
    return CrownPayload(
        tiles=tiles,
        crowns=items,
        image_size=(width, height),
        ground_resolution_m=float(known) if known else None,
        working_scale=1.0,
    )


def _kmeans(
    data: np.ndarray, k: int, rng: np.random.Generator, rounds: int = 25, starts: int = 6
) -> np.ndarray:
    """K-Means mit mehreren k-means++-Starts. Behalten wird die Zuordnung mit der kleinsten
    Streuung innerhalb der Cluster. Gleicher Startwert ergibt dieselbe Zuordnung."""
    best, lowest = _kmeans_once(data, k, rng, rounds)
    for _ in range(starts - 1):
        labels, inertia = _kmeans_once(data, k, rng, rounds)
        if inertia < lowest:
            best, lowest = labels, inertia
    return best


def _kmeans_once(
    data: np.ndarray, k: int, rng: np.random.Generator, rounds: int
) -> tuple[np.ndarray, float]:
    centers = [data[int(rng.integers(len(data)))]]
    for _ in range(1, k):
        distance = np.min([((data - c) ** 2).sum(axis=1) for c in centers], axis=0)
        total = distance.sum()
        probabilities = distance / total if total > 0 else None
        centers.append(data[int(rng.choice(len(data), p=probabilities))])
    center_array = np.array(centers)
    labels = np.zeros(len(data), dtype=np.int64)
    for _ in range(rounds):
        labels = np.argmin(((data[:, None, :] - center_array[None]) ** 2).sum(axis=2), axis=1)
        for index in range(k):
            members = data[labels == index]
            if len(members):
                center_array[index] = members.mean(axis=0)
    inertia = float(((data - center_array[labels]) ** 2).sum())
    return labels, inertia


def _varimax(loadings: np.ndarray, rounds: int = 50, tol: float = 1e-6) -> np.ndarray:
    rows, cols = loadings.shape
    rotation = np.eye(cols)
    previous = 0.0
    for _ in range(rounds):
        rotated = loadings @ rotation
        gradient = loadings.T @ (rotated**3 - rotated @ np.diag((rotated**2).sum(axis=0)) / rows)
        u, s, vt = np.linalg.svd(gradient)
        rotation = u @ vt
        if previous and s.sum() < previous * (1 + tol):
            break
        previous = float(s.sum())
    result: np.ndarray = loadings @ rotation
    return result


def _smooth(values: np.ndarray, radius: int = 1) -> np.ndarray:
    """Mittelwert über ein Fenster von (2r+1) mal (2r+1) Bildpunkten je Kanal."""
    size = 2 * radius + 1
    padded = np.pad(values, ((radius, radius), (radius, radius), (0, 0)), mode="edge")
    height, width = values.shape[:2]
    total = sum(
        padded[dy : dy + height, dx : dx + width] for dy in range(size) for dx in range(size)
    )
    return np.asarray(total, dtype=np.float32) / (size * size)


def _majority(labels: np.ndarray, k: int, rounds: int = 2) -> np.ndarray:
    """Mehrheitsfilter über drei mal drei Bildpunkte, damit Cluster zusammenhängende Flächen
    bilden und nicht als Rauschen erscheinen."""
    height, width = labels.shape
    for _ in range(rounds):
        padded = np.pad(labels, 1, mode="edge")
        votes = np.zeros((k, height, width), dtype=np.int16)
        for dy in range(3):
            for dx in range(3):
                window = padded[dy : dy + height, dx : dx + width]
                for cluster in range(k):
                    votes[cluster] += window == cluster
        labels = votes.argmax(axis=0)
    return labels


def _to_rgb(values: np.ndarray, shape: tuple[int, int]) -> Image.Image:
    low = np.percentile(values, 2, axis=0)
    high = np.percentile(values, 98, axis=0)
    scaled = np.clip((values - low) / np.maximum(high - low, 1e-6), 0, 1)
    return Image.fromarray((scaled.reshape(*shape, 3) * 255).astype(np.uint8), "RGB")


def _shared_projection(path: Path | None) -> tuple[np.ndarray, ...] | None:
    """Mittelwert, Streuung, Achsen und Clusterzentren aus der Projektion der Erhebung."""
    if path is None:
        return None
    data = np.load(path)
    if data.ndim != 2 or data.shape[0] <= 5:
        return None
    return data[0], data[1], data[2:5], data[5:, :3]


def structure(
    job: ClaimedJob,
    path: Path,
    target: Path,
    scenario: Scenario,
    projection: Path | None = None,
) -> tuple[StructurePayload, dict[str, Path]]:
    """Merkmalskarte aus Farbe und lokaler Textur, Projektion mit PCA und Varimax, K-Means.

    Mit `shared_clusters` und einer Projektion der Erhebung werden die Bildpunkte
    deren Clusterzentren zugeordnet, ohne Neuordnung nach Fläche."""
    image = load_image(path)
    quality = str(job.params.get("quality") or ("vorschau" if job.queue == "CPU" else "voll"))
    patch_fraction = float(job.params.get("patch_fraction", 0.1))
    short = 96 if quality == "vorschau" else 160
    scale = short / min(image.size)
    grid = (max(round(image.height * scale), 1), max(round(image.width * scale), 1))
    small = np.asarray(image.resize((grid[1], grid[0]), Image.Resampling.BOX), dtype=np.float32)
    small /= 255
    padded = np.pad(small, ((1, 1), (1, 1), (0, 0)), mode="edge")
    windows = np.stack(
        [padded[dy : dy + grid[0], dx : dx + grid[1]] for dy in range(3) for dx in range(3)]
    )
    texture = windows.std(axis=0)
    excess_green = 2 * small[..., 1] - small[..., 0] - small[..., 2]
    features = _smooth(np.concatenate([small, texture, excess_green[..., None]], axis=2))
    features = features.reshape(-1, 7)
    shared = _shared_projection(projection) if job.params.get("shared_clusters") else None
    if shared is not None:
        mean, std, components, centers = shared
    else:
        mean = features.mean(axis=0)
        std = features.std(axis=0) + 1e-6
    standard = (features - mean) / std
    if shared is None:
        _u, _s, vt = np.linalg.svd(standard, full_matrices=False)
        components = vt[:3]
    projected = standard @ components.T
    rotated = standard @ _varimax(components.T)
    rng = np.random.default_rng(image_seed(path, job.seed, "struktur"))
    if shared is not None:
        distances = ((projected[:, None, :] - centers[None, :, :]) ** 2).sum(-1)
        k = len(centers)
        labels = _majority(distances.argmin(axis=1).reshape(grid), k).ravel()
        shares = np.bincount(labels, minlength=k) / labels.size
    else:
        wanted = job.params.get("clusters")
        k = int(wanted) if wanted not in (None, "auto") else 3 + int(rng.integers(0, 3))
        labels = _kmeans(projected.astype(np.float64), k, rng)
        labels = _majority(labels.reshape(grid), k).ravel()
        shares = np.bincount(labels, minlength=k) / labels.size
        order = np.argsort(-shares, kind="stable")
        relabel = np.empty(k, dtype=np.int64)
        relabel[order] = np.arange(k)
        labels = relabel[labels]
        shares = shares[order]
        centers = np.stack(
            [
                projected[labels == i].mean(axis=0) if np.any(labels == i) else np.zeros(3)
                for i in range(k)
            ]
        )

    target.mkdir(parents=True, exist_ok=True)
    files = {
        "pca.png": target / "pca.png",
        "varimax.png": target / "varimax.png",
        "cluster.png": target / "cluster.png",
        "projektion.npy": target / "projektion.npy",
    }
    _to_rgb(projected, grid).save(files["pca.png"], optimize=True)
    _to_rgb(rotated, grid).save(files["varimax.png"], optimize=True)
    cluster_image = Image.fromarray(labels.reshape(grid).astype(np.uint8), "P")
    palette: list[int] = []
    for color in PALETTE:
        palette.extend(int(color[i : i + 2], 16) for i in (1, 3, 5))
    cluster_image.putpalette(palette + [0] * (768 - len(palette)))
    cluster_image.save(files["cluster.png"], optimize=True)
    rows = np.zeros((len(centers), 7))
    rows[:, :3] = centers
    np.save(files["projektion.npy"], np.concatenate([mean[None], std[None], components, rows]))

    clusters = [
        ClusterShare(index=i, color=PALETTE[i % len(PALETTE)], area_fraction=round(float(s), 6))
        for i, s in enumerate(shares)
    ]
    drift = round(1.0 - sum(c.area_fraction for c in clusters), 6)
    clusters[0] = clusters[0].model_copy(
        update={"area_fraction": round(clusters[0].area_fraction + drift, 6)}
    )
    payload = StructurePayload(
        quality=quality,
        method="kmeans",
        patch_fraction=patch_fraction,
        flips=quality == "voll",
        clusters=clusters,
        files={
            "pca": "pca.png",
            "varimax": "varimax.png",
            "clusters": "cluster.png",
            "projection": "projektion.npy",
        },
        working_size=(grid[1], grid[0]),
        shared_clusters=shared is not None,
    )
    return payload, files
