"""Darwin Core Archive mit Ereignis-Kern, Fundmeldungen, Medien und Messwerten.

Der Kern beschreibt Stichprobenereignisse in drei Ebenen: Erhebung, Probefläche und Foto.
Fundmeldungen, Medien und Messwerte hängen als Erweiterungen am Ereignis. Die Dateien sind
mit Tabulatoren getrennt, ohne Anführungszeichen, mit Kopfzeile, in UTF-8.
"""

from __future__ import annotations

import hashlib
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from feldblick.export import texts
from feldblick.export.collect import Data, Identification, PhotoItem, iso, local_day
from feldblick.export.texts import clean, text

DWC = "http://rs.tdwg.org/dwc/terms/"
DC = "http://purl.org/dc/terms/"
GBIF = "http://rs.gbif.org/terms/1.0/"
TEXT_NS = "http://rs.tdwg.org/dwc/text/"
EML_NS = "eml://ecoinformatics.org/eml-2.1.1"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
ID_NAMESPACE = uuid.UUID("6f1c8a52-3f0e-5d8b-9a77-1b2c3d4e5f60")

EVENT = [
    DWC + "eventID",
    DWC + "parentEventID",
    DWC + "eventType",
    DWC + "samplingProtocol",
    DWC + "sampleSizeValue",
    DWC + "sampleSizeUnit",
    DWC + "samplingEffort",
    DWC + "eventDate",
    DWC + "eventRemarks",
    DWC + "locationID",
    DWC + "decimalLatitude",
    DWC + "decimalLongitude",
    DWC + "geodeticDatum",
    DWC + "coordinateUncertaintyInMeters",
    DWC + "footprintWKT",
    DWC + "footprintSRS",
    DWC + "dataGeneralizations",
    DC + "license",
    DWC + "datasetName",
]
OCCURRENCE = [
    DWC + "eventID",
    DWC + "occurrenceID",
    DWC + "basisOfRecord",
    DWC + "occurrenceStatus",
    DWC + "scientificName",
    DWC + "taxonRank",
    DWC + "kingdom",
    DWC + "phylum",
    DWC + "class",
    DWC + "order",
    DWC + "family",
    DWC + "genus",
    DWC + "taxonID",
    DWC + "vernacularName",
    DWC + "identificationVerificationStatus",
    DWC + "identifiedBy",
    DWC + "dateIdentified",
    DWC + "identificationRemarks",
    DWC + "individualCount",
    DWC + "organismQuantity",
    DWC + "organismQuantityType",
    DWC + "occurrenceRemarks",
    DC + "license",
]
MULTIMEDIA = [
    DWC + "eventID",
    DC + "type",
    DC + "format",
    DC + "identifier",
    DC + "title",
    DC + "description",
    DC + "created",
    DC + "creator",
    DC + "license",
    DC + "rightsHolder",
]
MEASUREMENT = [
    DWC + "eventID",
    DWC + "measurementID",
    DWC + "measurementType",
    DWC + "measurementValue",
    DWC + "measurementAccuracy",
    DWC + "measurementUnit",
    DWC + "measurementDeterminedBy",
    DWC + "measurementDeterminedDate",
    DWC + "measurementMethod",
    DWC + "measurementRemarks",
]


@dataclass
class Table:
    location: str
    row_type: str
    terms: list[str]
    core: bool = False
    rows: list[dict[str, Any]] = field(default_factory=list)

    def add(self, **values: Any) -> None:
        names = {t.rsplit("/", 1)[1] for t in self.terms}
        unknown = set(values) - names
        if unknown:
            raise KeyError(f"Unbekannte Felder: {sorted(unknown)}")
        self.rows.append(values)

    def render(self) -> bytes:
        names = [t.rsplit("/", 1)[1] for t in self.terms]
        lines = ["\t".join(names)]
        lines += ["\t".join(clean(row.get(n)) for n in names) for row in self.rows]
        return ("\n".join(lines) + "\n").encode("utf-8")


def urn(value: uuid.UUID | str) -> str:
    return f"urn:uuid:{value}"


def derived(*parts: Any) -> str:
    """Stabile Kennung aus festen Teilen für Zeilen ohne eigene Kennung."""
    return urn(uuid.uuid5(ID_NAMESPACE, ":".join(str(p) for p in parts)))


def pseudonym(project_id: uuid.UUID, account_id: uuid.UUID | None, language: str) -> str:
    """Wiederkehrende Kennung einer Fachperson im Projekt, ohne Namen."""
    if account_id is None:
        return ""
    digest = hashlib.sha256(f"{project_id}:{account_id}".encode()).hexdigest()[:8]
    return f"{'Fachperson' if language == 'de' else 'expert'} {digest}"


def _period(start: date | None, end: date | None) -> str:
    if start is None:
        return ""
    if end is None or end == start:
        return start.isoformat()
    return f"{start.isoformat()}/{end.isoformat()}"


def _coord(value: float | None, digits: int = 6) -> float | None:
    return round(value, digits) if value is not None else None


@dataclass
class Archive:
    data: Data
    photo_files: dict[uuid.UUID, str]
    created: datetime
    export_id: uuid.UUID
    events: Table = field(
        default_factory=lambda: Table("event.txt", DWC + "Event", EVENT, core=True)
    )
    occurrences: Table = field(
        default_factory=lambda: Table("occurrence.txt", DWC + "Occurrence", OCCURRENCE)
    )
    media: Table = field(
        default_factory=lambda: Table("multimedia.txt", GBIF + "Multimedia", MULTIMEDIA)
    )
    measurements: Table = field(
        default_factory=lambda: Table(
            "measurementorfact.txt", DWC + "MeasurementOrFact", MEASUREMENT
        )
    )

    @property
    def language(self) -> str:
        return self.data.options.language

    @property
    def license(self) -> str:
        return texts.license_url(self.data.project.default_license)

    @property
    def name(self) -> str:
        project = self.data.project.name
        if self.data.scope == "survey" and self.data.surveys:
            return f"{self.data.surveys[0].survey.name}, {project}"
        return project

    def generalization(self, generalized: bool) -> str:
        if not generalized:
            return ""
        size = texts.number(self.data.cell_degrees, self.language, 2)
        return text("generalized", self.language, size=size)

    # --- Ereignisse ------------------------------------------------------------------

    def build(self) -> list[Table]:
        self._survey_events()
        self._plot_events()
        self._photo_events()
        self._identifications()
        self._cover()
        self._counts()
        self._densities()
        tables = [self.events, self.occurrences, self.measurements]
        if self.media.rows:
            tables.insert(2, self.media)
        return [t for t in tables if t.core or t.rows]

    def _survey_events(self) -> None:
        for item in self.data.surveys:
            survey = item.survey
            photos = [p for p in self.data.photos if p.photo.survey_id == survey.id]
            plots = [p for p in self.data.plots if p.plot.survey_id == survey.id]
            start, end = survey.start_date, survey.end_date
            if start is None:
                days = [local_day(p.photo.captured_at) for p in photos if p.photo.captured_at]
                start, end = (min(days), max(days)) if days else (None, None)
            place = item.place
            effort = (
                f"{len(photos)} {text('photos', self.language)}, {len(plots)} "
                f"{'Probeflächen' if self.language == 'de' else 'plots'}"
            )
            self.events.add(
                eventID=urn(survey.id),
                eventType="Survey",
                samplingProtocol=texts.protocol(survey, self.language),
                sampleSizeValue=survey.total_area_m2,
                sampleSizeUnit="square metre" if survey.total_area_m2 else None,
                samplingEffort=effort,
                eventDate=_period(start, end),
                eventRemarks=survey.name,
                decimalLatitude=_coord(place.lat) if place else None,
                decimalLongitude=_coord(place.lon) if place else None,
                geodeticDatum="EPSG:4326" if place else None,
                coordinateUncertaintyInMeters=place.uncertainty_m if place else None,
                footprintWKT=item.wkt,
                footprintSRS="EPSG:4326" if item.wkt else None,
                dataGeneralizations=self.generalization(bool(place and place.generalized)),
                license=self.license,
                datasetName=self.name,
            )

    def _plot_events(self) -> None:
        surveys = {s.survey.id: s.survey for s in self.data.surveys}
        for item in self.data.plots:
            plot = item.plot
            survey = surveys[plot.survey_id]
            photos = [p for p in self.data.photos if p.photo.plot_id == plot.id]
            days = [local_day(p.photo.captured_at) for p in photos if p.photo.captured_at]
            start, end = (min(days), max(days)) if days else (survey.start_date, survey.end_date)
            self.events.add(
                eventID=urn(plot.id),
                parentEventID=urn(survey.id),
                eventType="Sample",
                samplingProtocol=texts.protocol(survey, self.language),
                sampleSizeValue=round(plot.area_m2, 4),
                sampleSizeUnit="square metre",
                samplingEffort=f"{len(photos)} {text('photos', self.language)}",
                eventDate=_period(start, end),
                eventRemarks=f"{text('plot', self.language)} {plot.code}",
                locationID=plot.code,
                decimalLatitude=_coord(item.place.lat),
                decimalLongitude=_coord(item.place.lon),
                geodeticDatum="EPSG:4326",
                coordinateUncertaintyInMeters=item.place.uncertainty_m,
                footprintWKT=item.wkt,
                footprintSRS="EPSG:4326" if item.wkt else None,
                dataGeneralizations=self.generalization(item.place.generalized),
                license=self.license,
                datasetName=self.name,
            )

    def _photo_parent(self, item: PhotoItem) -> str | None:
        photo = item.photo
        plots = {p.plot.id for p in self.data.plots}
        surveys = {s.survey.id for s in self.data.surveys}
        if photo.plot_id in plots:
            return urn(photo.plot_id) if photo.plot_id else None
        if photo.survey_id in surveys:
            return urn(photo.survey_id) if photo.survey_id else None
        return None

    def _photo_events(self) -> None:
        surveys = {s.survey.id: s.survey for s in self.data.surveys}
        for item in self.data.photos:
            photo = item.photo
            place = item.place
            survey = surveys.get(photo.survey_id) if photo.survey_id else None
            when = iso(photo.captured_at)
            if not when and survey is not None:
                when = _period(survey.start_date, survey.end_date)
            kind = photo.capture_kind.value if photo.capture_kind else None
            protocol = text("photo", self.language)
            if kind:
                protocol += ", " + texts.CAPTURE.get(kind, {}).get(self.language, kind)
            self.events.add(
                eventID=urn(photo.id),
                parentEventID=self._photo_parent(item),
                eventType="Observation",
                samplingProtocol=protocol,
                eventDate=when,
                decimalLatitude=_coord(place.lat) if place else None,
                decimalLongitude=_coord(place.lon) if place else None,
                geodeticDatum="EPSG:4326" if place else None,
                coordinateUncertaintyInMeters=(
                    round(place.uncertainty_m, 1) if place and place.uncertainty_m else None
                ),
                dataGeneralizations=self.generalization(bool(place and place.generalized)),
                license=self.license,
                datasetName=self.name,
            )
            self._medium(item)

    def _medium(self, item: PhotoItem) -> None:
        photo = item.photo
        path = self.photo_files.get(photo.id)
        if path is None:
            return
        kind = photo.capture_kind.value if photo.capture_kind else None
        self.media.add(
            eventID=urn(photo.id),
            type="StillImage",
            format="image/webp",
            identifier=path,
            title=f"{text('photo', self.language)} {str(photo.id)[:8]}",
            description=texts.CAPTURE.get(kind, {}).get(self.language) if kind else None,
            created=iso(photo.captured_at),
            creator=photo.creator,
            license=texts.license_url(photo.license),
            rightsHolder=photo.creator,
        )

    # --- Fundmeldungen ---------------------------------------------------------------

    def _identifications(self) -> None:
        language = self.language
        for entry in self.data.identifications:
            taxon = entry.taxon
            if taxon is None:
                continue
            row = entry.row
            name = taxon.name_de if language == "de" else taxon.name_en
            self.occurrences.add(
                eventID=urn(row.photo_id),
                occurrenceID=urn(row.id),
                basisOfRecord="HumanObservation" if entry.confirmed else "MachineObservation",
                occurrenceStatus="present",
                scientificName=taxon.scientific_name,
                taxonRank=taxon.rank.lower(),
                kingdom=taxon.kingdom,
                phylum=taxon.phylum,
                **{"class": taxon.class_name, "order": taxon.order_name},
                family=taxon.family,
                genus=taxon.genus,
                taxonID=(
                    f"https://www.gbif.org/species/{taxon.gbif_key}" if taxon.gbif_key else None
                ),
                vernacularName=name,
                identificationVerificationStatus="verified" if entry.confirmed else "unverified",
                identifiedBy=self._identified_by(entry),
                dateIdentified=self._identified_on(entry),
                identificationRemarks=self._remarks(entry),
                occurrenceRemarks=None if entry.confirmed else text("automatic", language),
                license=self.license,
            )

    def _identified_by(self, entry: Identification) -> str:
        if not entry.confirmed:
            return f"{entry.row.model} {entry.row.model_revision}"
        review = entry.review
        if review is None:
            return ""
        people = [review.reviewer_id, review.second_reviewer_id]
        names = [pseudonym(self.data.project.id, p, self.language) for p in people if p is not None]
        return " | ".join(names)

    def _identified_on(self, entry: Identification) -> str:
        if entry.confirmed and entry.review is not None:
            return iso(local_day(entry.review.second_at or entry.review.created_at))
        return iso(local_day(entry.row.created_at))

    def _remarks(self, entry: Identification) -> str:
        row = entry.row
        language = self.language
        p = texts.number(row.top_probability, language, 2)
        if not entry.confirmed:
            return text(
                "machine_id",
                language,
                model=row.model,
                revision=row.model_revision,
                p=p,
                n=len(row.prediction_set),
                level=texts.number(row.set_level, language, 2),
            )
        proposal = row.candidates[0].get("name", "") if row.candidates else ""
        return text(
            "human_id", language, model=row.model, revision=row.model_revision, name=proposal, p=p
        )

    def _cover(self) -> None:
        for entry in self.data.cover:
            taxon = entry.get("taxon")
            if taxon is None:
                continue
            name = taxon.name_de if self.language == "de" else taxon.name_en
            self.occurrences.add(
                eventID=urn(entry["plot_id"]),
                occurrenceID=derived("deckung", entry["plot_id"], taxon.id),
                basisOfRecord="HumanObservation",
                occurrenceStatus="present",
                scientificName=taxon.scientific_name,
                taxonRank=taxon.rank.lower(),
                kingdom=taxon.kingdom,
                family=taxon.family,
                genus=taxon.genus,
                taxonID=(
                    f"https://www.gbif.org/species/{taxon.gbif_key}" if taxon.gbif_key else None
                ),
                vernacularName=name,
                identificationVerificationStatus="verified",
                identificationRemarks=text("cover_id", self.language, n=entry["photos"]),
                organismQuantity=round(entry["share"] * 100, 2),
                organismQuantityType="% cover",
                license=self.license,
            )

    # --- Messwerte ---------------------------------------------------------------------

    def _counts(self) -> None:
        from feldblick.server.routes.counts import group_texts

        language = self.language
        for row in self.data.counts:
            label = group_texts(row.object_set, row.group_name)[language]
            low, high = row.lower, row.upper
            self.measurements.add(
                eventID=urn(row.photo_id),
                measurementID=urn(row.id),
                measurementType=f"{text('count', language)} {label}",
                measurementValue=round(row.expected, 2),
                measurementAccuracy=text("interval", language, low=low, high=high),
                measurementUnit="individuals",
                measurementDeterminedBy=f"{row.model} {row.model_revision}",
                measurementDeterminedDate=iso(local_day(row.created_at)),
                measurementMethod=text(
                    "count_method",
                    language,
                    model=row.model,
                    method=row.method,
                    calibrated=text("yes" if row.calibrated else "no", language),
                ),
                measurementRemarks=text("automatic", language),
            )

    def _densities(self) -> None:
        language = self.language
        for entry in self.data.densities:
            label = entry["label"][language]
            by = " | ".join(entry["models"])
            if entry["level"] == "plot":
                self.measurements.add(
                    eventID=urn(entry["plot_id"]),
                    measurementID=derived(
                        "dichte", entry["plot_id"], entry["object_set"], entry["group"]
                    ),
                    measurementType=f"{text('density', language)} {label}",
                    measurementValue=entry["density"],
                    measurementUnit="individuals per square metre",
                    measurementDeterminedBy=by,
                    measurementMethod=text("plot_density_method", language, source=entry["source"]),
                    measurementRemarks=text("automatic", language),
                )
                continue
            estimate = entry["density"]
            if not estimate:
                continue
            assumptions = " ".join(a[language] for a in entry["assumptions"])
            interval = text(
                "interval",
                language,
                low=texts.number(estimate["lower"], language, 4),
                high=texts.number(estimate["upper"], language, 4),
            )
            self.measurements.add(
                eventID=urn(entry["survey_id"]),
                measurementID=derived(
                    "dichte", entry["survey_id"], entry["object_set"], entry["group"]
                ),
                measurementType=f"{text('density', language)} {label}",
                measurementValue=estimate["mean"],
                measurementAccuracy=interval,
                measurementUnit="individuals per square metre",
                measurementDeterminedBy=by,
                measurementMethod=text(
                    "survey_density_method",
                    language,
                    n=entry["n_plots"],
                    method=estimate["method"],
                ),
                measurementRemarks=assumptions,
            )
            total = entry["extrapolation"]
            if total:
                self.measurements.add(
                    eventID=urn(entry["survey_id"]),
                    measurementID=derived(
                        "hochrechnung", entry["survey_id"], entry["object_set"], entry["group"]
                    ),
                    measurementType=f"{text('extrapolation', language)} {label}",
                    measurementValue=total["total"],
                    measurementAccuracy=text(
                        "interval", language, low=total["lower"], high=total["upper"]
                    ),
                    measurementUnit="individuals",
                    measurementDeterminedBy=by,
                    measurementMethod=text(
                        "survey_density_method",
                        language,
                        n=entry["n_plots"],
                        method=estimate["method"],
                    ),
                    measurementRemarks=assumptions,
                )
        for entry in self.data.cover:
            label = entry["label"][language]
            self.measurements.add(
                eventID=urn(entry["plot_id"]),
                measurementID=derived("deckung", entry["plot_id"], entry["key"]),
                measurementType=f"{text('cover', language)} {label}",
                measurementValue=round(entry["share"] * 100, 2),
                measurementUnit="percent",
                measurementMethod=text("cover_id", language, n=entry["photos"]),
            )


# --- meta.xml und eml.xml ------------------------------------------------------------------


def meta_xml(tables: list[Table]) -> bytes:
    ET.register_namespace("", TEXT_NS)
    root = ET.Element(f"{{{TEXT_NS}}}archive", {"metadata": "eml.xml"})
    for table in tables:
        element = ET.SubElement(
            root,
            f"{{{TEXT_NS}}}{'core' if table.core else 'extension'}",
            {
                "encoding": "UTF-8",
                "fieldsTerminatedBy": "\\t",
                "linesTerminatedBy": "\\n",
                "fieldsEnclosedBy": "",
                "ignoreHeaderLines": "1",
                "rowType": table.row_type,
            },
        )
        files = ET.SubElement(element, f"{{{TEXT_NS}}}files")
        ET.SubElement(files, f"{{{TEXT_NS}}}location").text = table.location
        ET.SubElement(element, f"{{{TEXT_NS}}}{'id' if table.core else 'coreid'}", {"index": "0"})
        for index, term in enumerate(table.terms):
            ET.SubElement(element, f"{{{TEXT_NS}}}field", {"index": str(index), "term": term})
    ET.indent(root)
    return bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True)) + b"\n"


def _para(parent: ET.Element, tag: str, content: str) -> ET.Element:
    element = ET.SubElement(parent, tag)
    ET.SubElement(element, "para").text = content
    return element


def eml_xml(archive: Archive) -> bytes:
    data = archive.data
    language = archive.language
    project = data.project
    ET.register_namespace("eml", EML_NS)
    root = ET.Element(
        f"{{{EML_NS}}}eml",
        {
            "packageId": str(archive.export_id),
            "system": "feldblick",
            "scope": "system",
            XML_LANG: language,
        },
    )
    dataset = ET.SubElement(root, "dataset")
    ET.SubElement(dataset, "alternateIdentifier").text = urn(archive.export_id)
    ET.SubElement(dataset, "title", {XML_LANG: language}).text = archive.name
    party = project.default_creator or project.name
    for tag in ("creator", "metadataProvider"):
        ET.SubElement(ET.SubElement(dataset, tag), "organizationName").text = party
    ET.SubElement(dataset, "pubDate").text = local_day(archive.created).isoformat()
    ET.SubElement(dataset, "language").text = language
    abstract = ET.SubElement(dataset, "abstract")
    descriptions = [project.description] + [s.survey.description for s in data.surveys]
    for content in [d for d in descriptions if d] + [text("abstract", language)]:
        ET.SubElement(abstract, "para").text = content
    code = project.default_license
    if code in texts.LICENSE_URL:
        rights = ET.SubElement(dataset, "intellectualRights")
        para = ET.SubElement(rights, "para")
        para.text = text("rights", language, name=texts.LICENSE_NAME[code])
        link = ET.SubElement(para, "ulink", {"url": texts.LICENSE_URL[code]})
        ET.SubElement(link, "citetitle").text = texts.LICENSE_NAME[code]
    else:
        _para(dataset, "intellectualRights", text("rights_internal", language))
    coverage = ET.SubElement(dataset, "coverage")
    bounds = data.bounds()
    if bounds is not None:
        geographic = ET.SubElement(coverage, "geographicCoverage")
        ET.SubElement(geographic, "geographicDescription").text = archive.name
        box = ET.SubElement(geographic, "boundingCoordinates")
        west, south, east, north = bounds
        for tag, value in (
            ("westBoundingCoordinate", west),
            ("eastBoundingCoordinate", east),
            ("northBoundingCoordinate", north),
            ("southBoundingCoordinate", south),
        ):
            ET.SubElement(box, tag).text = f"{value:.6f}"
    start, end = data.period()
    if start is not None:
        temporal = ET.SubElement(coverage, "temporalCoverage")
        dates = ET.SubElement(temporal, "rangeOfDates")
        for tag, day in (("beginDate", start), ("endDate", end or start)):
            ET.SubElement(ET.SubElement(dates, tag), "calendarDate").text = day.isoformat()
    if not len(coverage):
        dataset.remove(coverage)
    ET.SubElement(ET.SubElement(dataset, "contact"), "organizationName").text = party
    methods = ET.SubElement(dataset, "methods")
    step = ET.SubElement(methods, "methodStep")
    _para(step, "description", text("methods", language))
    sampling = ET.SubElement(methods, "sampling")
    study = ET.SubElement(sampling, "studyExtent")
    _para(study, "description", archive.name)
    protocols = sorted({texts.protocol(s.survey, language) for s in data.surveys})
    _para(sampling, "samplingDescription", " ".join(p + "." for p in protocols) or archive.name)
    meta = ET.SubElement(ET.SubElement(root, "additionalMetadata"), "metadata")
    gbif = ET.SubElement(meta, "gbif")
    ET.SubElement(gbif, "dateStamp").text = archive.created.astimezone(UTC).isoformat()
    ET.SubElement(gbif, "hierarchyLevel").text = "dataset"
    ET.indent(root)
    return bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True)) + b"\n"


def build(
    data: Data, photo_files: dict[uuid.UUID, str], created: datetime, export_id: uuid.UUID
) -> tuple[list[tuple[str, bytes]], dict[str, int]]:
    """Dateien des Archivs ohne Fotos und die Zeilenzahl je Tabelle."""
    archive = Archive(data, photo_files, created, export_id)
    tables = archive.build()
    files = [(t.location, t.render()) for t in tables]
    files.append(("meta.xml", meta_xml(tables)))
    files.append(("eml.xml", eml_xml(archive)))
    return files, {t.location: len(t.rows) for t in tables}
