"""Ergebnisse je Analyseart, wie der Worker sie liefert.

Der Worker liefert Rohwerte. Kalibrierung, Vorhersagemengen, Hochrechnung und
Geokoordinaten rechnet die Anwendung. Bildkoordinaten sind Pixel im ausgerichteten
Bild mit Ursprung oben links.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

CaptureKindName = Literal["CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL"]
HABITATS = (
    "gruenland",
    "acker",
    "bluehstreifen",
    "saum_hecke",
    "wald",
    "feuchtgebiet",
    "siedlung",
)
HabitatName = Literal[
    "gruenland", "acker", "bluehstreifen", "saum_hecke", "wald", "feuchtgebiet", "siedlung"
]

# Analysearten mit der Warteschlange, in der sie üblicherweise laufen.
ANALYSIS_KINDS: dict[str, str] = {
    "capture_kind": "CPU",
    "species": "GPU",
    "structure": "GPU",
    "detection": "GPU",
    "crowns": "GPU",
    "habitat": "CPU",
    "image_description": "GPU",
}


class _Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Box(_Payload):
    x0: float = Field(ge=0)
    y0: float = Field(ge=0)
    x1: float = Field(ge=0)
    y1: float = Field(ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.x1 <= self.x0 or self.y1 <= self.y0:
            raise ValueError("Rahmen ohne Fläche")
        return self


SubjectName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")]


def _is_distribution(values: Collection[float]) -> bool:
    return all(v >= 0 for v in values) and abs(sum(values) - 1) <= 1e-3


class CaptureKindPayload(_Payload):
    """Verteilung über die Aufnahmearten. Mit Beschreibungen der Motive im Auftrag zusätzlich
    eine Verteilung über die Motive, nach denen die Anwendung die Kandidatenliste wählt."""

    kind: Literal["capture_kind"] = "capture_kind"
    scores: dict[CaptureKindName, float]
    prompt_set: str = Field(min_length=1, max_length=80)
    subjects: dict[SubjectName, float] | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def _distribution(self) -> Self:
        if set(self.scores) != {"CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL"}:
            raise ValueError("Werte für alle fünf Klassen nötig")
        if not _is_distribution(self.scores.values()):
            raise ValueError("Werte bilden keine Verteilung")
        if self.subjects is not None and not _is_distribution(self.subjects.values()):
            raise ValueError("Werte der Motive bilden keine Verteilung")
        return self


class TaxonScore(_Payload):
    taxon_key: int = Field(ge=1)
    score: float


class HabitatPayload(_Payload):
    """Zero-Shot-Einstufung eines Fotos in Lebensraumtypen als Verteilung."""

    kind: Literal["habitat"] = "habitat"
    scores: dict[HabitatName, float]
    prompt_set: str = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def _distribution(self) -> Self:
        if set(self.scores) != set(HABITATS):
            raise ValueError("Werte für alle Lebensraumtypen nötig")
        if any(v < 0 for v in self.scores.values()) or abs(sum(self.scores.values()) - 1) > 1e-3:
            raise ValueError("Werte bilden keine Verteilung")
        return self


class ImageDescriptionPayload(_Payload):
    """Kurze Beschreibung eines Fotos durch ein Bild-Sprach-Modell, deutsch und englisch.

    Die Anwendung führt sie als ungeprüften Beleg. Sie ist nie die einzige Quelle für ein
    Taxon oder eine Zahl."""

    kind: Literal["image_description"] = "image_description"
    de: str = Field(min_length=1, max_length=1200)
    en: str = Field(min_length=1, max_length=1200)
    prompt_version: str = Field(min_length=1, max_length=40)


class SpeciesPayload(_Payload):
    kind: Literal["species"] = "species"
    candidate_list: str = Field(min_length=1, max_length=120)
    region: Box | None = None
    scores: list[TaxonScore] = Field(min_length=1, max_length=50)


class DetectionItem(_Payload):
    label: str = Field(min_length=1, max_length=120)
    score: float = Field(ge=0, le=1)
    box: Box


class DetectionPayload(_Payload):
    """Erkennungen in Pixeln des ausgerichteten Originalbildes, nach Kacheln zusammengeführt.

    `label` ist die Klasse des Objektsatzes. `merged` zählt Rahmen, die beim
    Zusammenführen an Kachelgrenzen oder zwischen Klassen einer Gruppe entfielen."""

    kind: Literal["detection"] = "detection"
    prompt_set: str = Field(min_length=1, max_length=80)
    tiles: int = Field(ge=1)
    detections: list[DetectionItem] = Field(max_length=20_000)
    object_set: str | None = Field(default=None, max_length=40)
    image_size: tuple[int, int] | None = None
    merged: int = Field(default=0, ge=0)


class CrownPayload(_Payload):
    """Baumkronen als Rahmen in Pixeln des Originalbildes.

    `ground_resolution_m` ist die Bodenauflösung, mit der die Analyse gerechnet hat,
    `working_scale` der Faktor von Original- auf Arbeitsgröße."""

    kind: Literal["crowns"] = "crowns"
    tiles: int = Field(ge=1)
    crowns: list[DetectionItem] = Field(max_length=50_000)
    image_size: tuple[int, int] | None = None
    merged: int = Field(default=0, ge=0)
    ground_resolution_m: float | None = Field(default=None, gt=0, le=100)
    working_scale: float | None = Field(default=None, gt=0)


# Clusterfarben. Die ersten fünf aus Okabe und Ito und der Palette „muted“ von Paul Tol bleiben
# paarweise auch bei Farbfehlsichtigkeit unterscheidbar. Orange, Himmelblau und Blaugrün tragen
# die Markierungen von Blüten, Insekten und Kronen und stehen deshalb hinten, damit eine Farbe
# auf derselben Fotoseite nicht zwei Bedeutungen hat. Gelb braucht vor hellem Grund einen Rand.
CLUSTER_PALETTE = (
    "#0072b2",
    "#cc79a7",
    "#f0e442",
    "#882255",
    "#d55e00",
    "#332288",
    "#ddcc77",
    "#117733",
    "#999999",
    "#e69f00",
    "#56b4e9",
    "#009e73",
)


class ClusterShare(_Payload):
    index: int = Field(ge=0, le=63)
    color: str = Field(pattern=r"^#[0-9a-f]{6}$")
    area_fraction: float = Field(ge=0, le=1)


class StructurePayload(_Payload):
    """Strukturanalyse. `files` nennt je Rolle die Datei im Ergebnis.

    `shared_clusters` gibt an, dass die Bildpunkte den Clusterzentren der Erhebung
    zugeordnet wurden. Clusternummern bedeuten dann in allen Bildern dasselbe."""

    kind: Literal["structure"] = "structure"
    quality: Literal["voll", "vorschau"]
    method: Literal["kmeans", "gmm"]
    patch_fraction: float = Field(gt=0, le=0.5)
    flips: bool
    clusters: list[ClusterShare] = Field(min_length=1, max_length=64)
    files: dict[Literal["pca", "varimax", "clusters", "projection", "details"], str]
    working_size: tuple[int, int] | None = None
    library: str | None = Field(default=None, max_length=80)
    shared_clusters: bool = False

    @model_validator(mode="after")
    def _shares(self) -> Self:
        if abs(sum(c.area_fraction for c in self.clusters) - 1) > 1e-3:
            raise ValueError("Flächenanteile ergeben nicht eins")
        if len({c.index for c in self.clusters}) != len(self.clusters):
            raise ValueError("Clusternummern doppelt")
        if not {"pca", "clusters"} <= set(self.files):
            raise ValueError("Merkmalskarte und Clusterkarte fehlen")
        return self


AnalysisPayload = Annotated[
    CaptureKindPayload
    | SpeciesPayload
    | DetectionPayload
    | CrownPayload
    | StructurePayload
    | HabitatPayload
    | ImageDescriptionPayload,
    Field(discriminator="kind"),
]
