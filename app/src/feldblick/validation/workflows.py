"""Arbeitsabläufe der Validierung und ihre Aufträge je Prüfsatzeintrag.

Jeder Eintrag eines Prüfsatzes wird als gewöhnlicher Analyseauftrag auf die Warteschlange
gelegt, mit denselben Parametern wie im Betrieb. So prüft der Lauf genau den Weg, den auch
die Fotos nehmen, auf dem Simulator, der CPU oder der GPU. `params.validierung` verbindet den
Auftrag mit Lauf, Eintrag und Variante. Das Bild liefert die Anwendung aus dem Verzeichnis
der Prüfsätze statt aus der Fotoablage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from feldblick.db.models import DatasetItem, DatasetKind, Queue
from feldblick.validation.runconfig import RunConfig, Workflow

KEY = "validierung"
SIM_KEY = "sim_wahrheit"
BASE = "basis"
MIRRORED = "gespiegelt"

KINDS: dict[str, str | None] = {
    "artbestimmung": "species",
    "bildzuordnung": "capture_kind",
    "kronen": "crowns",
    "blueten": "detection",
    "struktur": "structure",
    "beschreibung": None,
}
DATASETS: dict[str, frozenset[DatasetKind]] = {
    "artbestimmung": frozenset({DatasetKind.SPECIES, DatasetKind.REVIEW}),
    "bildzuordnung": frozenset({DatasetKind.CAPTURE_KIND}),
    "kronen": frozenset({DatasetKind.CROWNS}),
    "blueten": frozenset({DatasetKind.FLOWERS}),
    "struktur": frozenset(
        {DatasetKind.FLOWERS, DatasetKind.CAPTURE_KIND, DatasetKind.CROWNS, DatasetKind.SPECIES}
    ),
    "beschreibung": frozenset({DatasetKind.EVIDENCE}),
}


@dataclass(frozen=True)
class ChildJob:
    variant: str
    queue: Queue
    kind: str
    params: dict[str, Any]
    seed: int


def _capture_params() -> dict[str, Any]:
    from feldblick.analysis.pathways import active

    capture = active().capture_kind
    return {"prompt_set": capture.prompt_set, "prompts": capture.prompts}


def _object_params(name: str) -> dict[str, Any]:
    from feldblick.analysis import objects

    return objects.active().sets[name].job_params(name)


def truth(workflow: str, item: DatasetItem, config: RunConfig) -> dict[str, Any] | None:
    """Wahrheit für den Simulator. Echte Worker werten sie nicht aus."""
    rate = config.simulator.hit_rate
    labels = item.labels
    if workflow == "artbestimmung":
        return {"taxon_key": int(labels["taxon_key"]), "treffer": rate}
    if workflow == "bildzuordnung":
        return {"klasse": str(labels["klasse"]), "treffer": rate}
    if workflow == "kronen":
        return {"rahmen": labels["kronen"], "treffer": rate}
    if workflow == "blueten":
        return {"rahmen": labels["blueten"], "treffer": rate}
    return None


def expected(workflow: str, item: DatasetItem) -> dict[str, Any]:
    """Was der Lauf mit dem Ergebnis vergleicht."""
    labels = item.labels
    if workflow == "artbestimmung":
        return {
            "taxon_key": int(labels["taxon_key"]),
            "name": labels.get("name"),
            "gattung": labels.get("gattung"),
            "familie": labels.get("familie"),
            "zelle": labels.get("zelle"),
            "beobachtet": labels.get("beobachtet"),
        }
    if workflow == "bildzuordnung":
        return {"klasse": labels["klasse"]}
    if workflow == "kronen":
        return {"rahmen": labels["kronen"], "anzahl": int(labels["anzahl"])}
    if workflow == "blueten":
        return {"rahmen": labels["blueten"], "anzahl": int(labels["anzahl"])}
    if workflow == "beschreibung":
        return {k: v for k, v in labels.items() if k != "paket"}
    return {}


def children(
    workflow: Workflow,
    item: DatasetItem,
    config: RunConfig,
    run_id: str,
    *,
    simulator: bool,
) -> list[ChildJob]:
    """Aufträge für einen Eintrag. Die Strukturanalyse erhält je Startwert und gespiegelt
    einen eigenen Auftrag, alle anderen Abläufe genau einen."""
    kind = KINDS[workflow]
    if kind is None:
        return []
    params: dict[str, Any]
    queue: str
    if workflow == "artbestimmung":
        params = {"candidate_list": config.species.candidate_list}
        if config.species.model:
            params["model"] = config.species.model
        queue = config.species.queue
    elif workflow == "bildzuordnung":
        params = _capture_params()
        queue = config.capture_kind.queue
    elif workflow == "kronen":
        resolution = item.labels.get("bodenaufloesung_m")
        params = {"ground_resolution_m": resolution} if resolution else {}
        queue = config.crowns.queue
    elif workflow == "blueten":
        params = _object_params(config.flowers.object_set)
        queue = config.flowers.queue
    else:
        section = config.structure
        params = {"quality": section.quality, "clusters": section.clusters, "flips": False}
        queue = section.queue
    hint = truth(workflow, item, config) if simulator else None
    if hint is not None:
        params[SIM_KEY] = hint

    def job(variant: str, seed: int, extra: dict[str, Any] | None = None) -> ChildJob:
        link = {"lauf": run_id, "eintrag": str(item.id), "variante": variant}
        return ChildJob(
            variant=variant,
            queue=Queue(queue),
            kind=kind,
            params=params | (extra or {}) | {KEY: link},
            seed=seed,
        )

    if workflow != "struktur":
        return [job(BASE, config.seed)]
    seeds = config.structure.seeds
    jobs = [job(f"start-{seed}", seed) for seed in seeds]
    if config.structure.flips:
        jobs.append(job(MIRRORED, seeds[0], {"spiegeln": True}))
    return jobs


def link_of(params: dict[str, Any]) -> dict[str, str] | None:
    value = params.get(KEY)
    return value if isinstance(value, dict) and "lauf" in value else None
