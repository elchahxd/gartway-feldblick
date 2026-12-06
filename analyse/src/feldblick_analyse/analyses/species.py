"""Artbestimmung per Zero-Shot mit BioCLIP 2 gegen eine Kandidatenliste.

Je Taxon entstehen Texte aus der taxonomischen Kette vom Reich bis zur Art, mit und
ohne englischen Volksnamen, wie BioCLIP sie im Training gesehen hat. Ihre
Merkmale werden gemittelt und je Liste, Modell und Textfassung einmal berechnet und
als NumPy-Datei zwischengespeichert. Ergebnis sind die Rohwerte (skalierte
Kosinusähnlichkeit) der besten 20 Kandidaten. Wahrscheinlichkeiten, Kalibrierung
und Vorhersagemenge berechnet die Anwendung.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

from feldblick_analyse.images import load_image
from feldblick_analyse.kinds import Context, Files, register
from feldblick_protokoll import SpeciesPayload
from feldblick_protokoll.loop import AnalysisError, JobControl
from feldblick_protokoll.payloads import Box, TaxonScore

log = logging.getLogger("feldblick.analyse")

TEXT_VERSION = "taxonomie-v1"
TOP = 20
RANKS = ("kingdom", "phylum", "class", "order", "family")
_memory: dict[str, np.ndarray] = {}


def taxon_texts(taxon: dict[str, Any]) -> list[str]:
    chain = [taxon.get(r) for r in RANKS] + [taxon.get("canonical_name")]
    taxonomic = " ".join(str(part) for part in chain if part)
    texts = [f"a photo of {taxonomic}."]
    if taxon.get("name_en"):
        texts.append(f"a photo of {taxonomic} with common name {taxon['name_en']}.")
    return texts


def read_candidates(path: Path) -> tuple[str, list[dict[str, Any]], str]:
    raw = path.read_bytes()
    try:
        data = json.loads(raw)
        taxa: list[dict[str, Any]] = data["taxa"]
        list_id = str(data["id"])
    except (json.JSONDecodeError, KeyError, TypeError):
        raise AnalysisError("Kandidatenliste ungültig", "eingabe", retryable=False) from None
    if not taxa:
        raise AnalysisError("Kandidatenliste ist leer", "eingabe", retryable=False)
    return list_id, taxa, hashlib.sha256(raw).hexdigest()


def text_matrix(
    model: Any, taxa: list[dict[str, Any]], key: str, cache: Path | None, control: JobControl
) -> np.ndarray:
    """Normierte Textmerkmale je Taxon (N, D), aus dem Zwischenspeicher oder neu berechnet."""
    if key in _memory:
        return _memory[key]
    stored = cache / f"{key}.npy" if cache else None
    if stored is not None and stored.exists():
        matrix: np.ndarray = np.load(stored)
        if matrix.shape[0] == len(taxa):
            _memory[key] = matrix
            return matrix
    rows = []
    step = 256
    for start in range(0, len(taxa), step):
        control.raise_if_cancelled()
        chunk = taxa[start : start + step]
        texts = [taxon_texts(t) for t in chunk]
        flat = [text for group in texts for text in group]
        features = model.text_features(flat)
        offset = 0
        for group in texts:
            mean = features[offset : offset + len(group)].mean(axis=0)
            rows.append(mean / np.linalg.norm(mean))
            offset += len(group)
        control.report(0.9 * min(1.0, (start + step) / len(taxa)))
    matrix = np.stack(rows).astype(np.float32)
    _memory[key] = matrix
    if stored is not None:
        # Ohne beschreibbaren Zwischenspeicher bleibt die Matrix nur im Speicher des Workers.
        try:
            stored.parent.mkdir(parents=True, exist_ok=True)
            temporary = stored.with_suffix(".tmp.npy")
            np.save(temporary, matrix)
            temporary.replace(stored)
        except OSError as fehler:
            log.warning("zwischenspeicher_nicht_beschreibbar %s", type(fehler).__name__)
    return matrix


def top_scores(
    logits: np.ndarray, taxa: list[dict[str, Any]], count: int = TOP
) -> list[TaxonScore]:
    order = np.argsort(-logits, kind="stable")[: min(count, len(taxa))]
    return [
        TaxonScore(taxon_key=int(taxa[i]["taxon_key"]), score=round(float(logits[i]), 4))
        for i in order
    ]


# BioCLIP 2.5 und SigLIP 2 rechnen nur für Aufträge, die sie ausdrücklich verlangen, etwa im
# Modellvergleich. SigLIP 2 ist kein Modell für Arten und dient als allgemeine Vergleichsgröße.
@register(
    "species",
    ("bioclip-2",),
    on_request=("bioclip-2.5-vith14", "siglip2-base-patch16-224"),
)
async def species(context: Context) -> tuple[SpeciesPayload, Files]:
    job = context.job
    candidates_path = context.inputs.get("kandidaten")
    image_path = context.inputs.get("bild")
    if candidates_path is None:
        raise AnalysisError("Kandidatenliste fehlt", "eingabe", retryable=False)
    if image_path is None:
        raise AnalysisError("Bild fehlt", "eingabe", retryable=False)
    list_id, taxa, digest = await asyncio.to_thread(read_candidates, candidates_path)
    region = Box.model_validate(job.params["region"]) if job.params.get("region") else None
    model = context.store.get(context.model)
    revision = context.store.revision(context.model)
    key = hashlib.sha256(f"{digest}:{context.model}:{revision}:{TEXT_VERSION}".encode()).hexdigest()
    texts = await asyncio.to_thread(text_matrix, model, taxa, key, context.cache, context.control)
    image = await asyncio.to_thread(load_image, image_path, 1024, region)
    features = await asyncio.to_thread(model.image_features, [image])
    logits = float(model.logit_scale) * (features[0] @ texts.T)
    context.control.report(1.0)
    payload = SpeciesPayload(candidate_list=list_id, region=region, scores=top_scores(logits, taxa))
    return payload, {}
