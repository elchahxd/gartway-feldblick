"""Datenmodell von Feldblick.

Bezeichner sind englisch, das Glossar in docs/glossar.md ordnet sie den
deutschen Begriffen der Oberfläche zu. Räumliche Spalten liegen in WGS84
(EPSG:4326), Flächen und Abstände werden in ETRS89/UTM 32N (EPSG:25832)
berechnet.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import Any, ClassVar

from geoalchemy2 import Geometry
from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

WGS84 = 4326
UTM32 = 25832


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {dict[str, Any]: JSONB, list[Any]: JSONB}


def _enum(cls: type[enum.Enum], name: str) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=24,
        values_callable=lambda e: [m.value for m in e],
    )


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _fk(target: str, *, nullable: bool = False, ondelete: str = "CASCADE") -> Mapped[Any]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), nullable=nullable, index=True
    )


def _geom(kind: str, *, nullable: bool = True) -> Mapped[Any]:
    return mapped_column(
        Geometry(geometry_type=kind, srid=WGS84, spatial_index=True), nullable=nullable
    )


# --- Aufzählungen -------------------------------------------------------------


class Role(enum.StrEnum):
    CONTRIBUTOR = "CONTRIBUTOR"  # Erfassung
    REVIEWER = "REVIEWER"  # Begutachtung
    MANAGER = "MANAGER"  # Projektleitung
    ADMIN = "ADMIN"  # Administration


class SurveyMethod(enum.StrEnum):
    FREE = "FREE"
    QUADRAT = "QUADRAT"
    TRANSECT = "TRANSECT"
    AERIAL = "AERIAL"


class SamplingDesign(enum.StrEnum):
    RANDOM = "RANDOM"
    SYSTEMATIC = "SYSTEMATIC"
    OPPORTUNISTIC = "OPPORTUNISTIC"


class SurveyStatus(enum.StrEnum):
    PLANNED = "PLANNED"
    RUNNING = "RUNNING"
    CLOSED = "CLOSED"


class PlotOrigin(enum.StrEnum):
    MANUAL = "MANUAL"
    IMPORT = "IMPORT"
    GRID = "GRID"
    RANDOM = "RANDOM"


class CaptureKind(enum.StrEnum):
    CLOSEUP = "CLOSEUP"  # Nahaufnahme
    TOPDOWN = "TOPDOWN"  # Draufsicht
    OBLIQUE = "OBLIQUE"  # Schrägaufnahme
    LANDSCAPE = "LANDSCAPE"  # Landschaft
    AERIAL = "AERIAL"  # Luftbild


class Provenance(enum.StrEnum):
    MODEL = "MODEL"
    METADATA = "METADATA"
    REVIEW = "REVIEW"
    EXIF = "EXIF"
    MAP = "MAP"
    DEVICE = "DEVICE"
    GEOTIFF = "GEOTIFF"
    IMPORT = "IMPORT"


class PhotoStatus(enum.StrEnum):
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    ANALYSED = "ANALYSED"
    FAILED = "FAILED"


class Queue(enum.StrEnum):
    APP = "APP"
    CPU = "CPU"
    GPU = "GPU"


class JobStatus(enum.StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class DetectionKind(enum.StrEnum):
    FLOWER = "FLOWER"
    CROWN = "CROWN"
    OBJECT = "OBJECT"


class ResultStatus(enum.StrEnum):
    PROPOSED = "PROPOSED"
    CONFIRMED = "CONFIRMED"
    CORRECTED = "CORRECTED"
    REJECTED = "REJECTED"


class EvidenceKind(enum.StrEnum):
    ANALYSIS = "ANALYSIS"
    GBIF_OCCURRENCES = "GBIF_OCCURRENCES"
    GBIF_SPECIES = "GBIF_SPECIES"
    GLOBI = "GLOBI"
    EOL = "EOL"
    LANDCOVER = "LANDCOVER"
    PROTECTED_AREA = "PROTECTED_AREA"
    ELEVATION = "ELEVATION"
    IMAGE_DESCRIPTION = "IMAGE_DESCRIPTION"
    REPORT = "REPORT"
    REVIEW = "REVIEW"


class SummaryScope(enum.StrEnum):
    PHOTO = "PHOTO"
    PLOT = "PLOT"
    SURVEY = "SURVEY"


class SummaryStatus(enum.StrEnum):
    DRAFT = "DRAFT"
    RELEASED = "RELEASED"


class ReviewTarget(enum.StrEnum):
    SPECIES = "SPECIES"
    DETECTION = "DETECTION"
    CLUSTER = "CLUSTER"
    CAPTURE_KIND = "CAPTURE_KIND"


class ReviewStatus(enum.StrEnum):
    PENDING_SECOND = "PENDING_SECOND"
    FINAL = "FINAL"


class DatasetKind(enum.StrEnum):
    SPECIES = "SPECIES"
    CROWNS = "CROWNS"
    CAPTURE_KIND = "CAPTURE_KIND"
    FLOWERS = "FLOWERS"
    EVIDENCE = "EVIDENCE"
    REVIEW = "REVIEW"


class Split(enum.StrEnum):
    CALIBRATION = "CALIBRATION"
    TEST = "TEST"


class RunStatus(enum.StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class ReportStatus(enum.StrEnum):
    PENDING = "PENDING"  # wartet auf die Verarbeitung oder wird verarbeitet
    READY = "READY"
    FAILED = "FAILED"


class GpuState(enum.StrEnum):
    STARTING = "STARTING"
    READY = "READY"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"


# --- Konten -------------------------------------------------------------------


class Account(Base):
    __tablename__ = "account"

    id: Mapped[uuid.UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    language: Mapped[str] = mapped_column(String(2), nullable=False, server_default="de")
    created_at: Mapped[datetime] = _created()
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (CheckConstraint("email = lower(email)", name="account_email_lower"),)


class AccountRole(Base):
    __tablename__ = "account_role"

    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("account.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[Role] = mapped_column(_enum(Role, "role"), primary_key=True)


class Session(Base):
    """Serverseitige Sitzung. Gespeichert wird nur der Hash der Kennung."""

    __tablename__ = "session"

    id_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[uuid.UUID] = _fk("account.id")
    created_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LoginAttempt(Base):
    """Anmeldeversuch je Konto und Adresse, gespeichert nur als Hash."""

    __tablename__ = "login_attempt"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    attempted_at: Mapped[datetime] = _created()

    __table_args__ = (Index("login_attempt_key_time", "key_hash", "attempted_at"),)


class ApiKey(Base):
    """API-Schlüssel. Gespeichert wird nur der Hash, angezeigt nur das Präfix."""

    __tablename__ = "api_key"

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = _fk("account.id")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    scopes: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    project_ids: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, nullable=False, server_default="60")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class IdempotencyRecord(Base):
    """Antwort einer schreibenden Anfrage je Idempotenzschlüssel und Absender.

    Der Absender ist nur als Hash seines Schlüssels oder Sitzungscookies gespeichert.
    `project_ids` nennt die Projekte, deren Zugang die erste Anfrage geprüft hat. Bei
    `secret_withheld` steht in `body` statt der Antwort nur eine Bestätigung ohne Geheimnis."""

    __tablename__ = "idempotency_record"

    owner_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    method: Mapped[str] = mapped_column(String(8), nullable=False)
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    state: Mapped[str] = mapped_column(String(12), nullable=False)
    body_sha256: Mapped[str | None] = mapped_column(String(64))
    status_code: Mapped[int | None] = mapped_column(Integer)
    headers: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    body: Mapped[bytes | None] = mapped_column(LargeBinary)
    project_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    secret_withheld: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = _created()

    __table_args__ = (Index("idempotency_record_created", "created_at"),)


class Webhook(Base):
    """Ziel für Benachrichtigungen über fertige Aufträge eines Projekts."""

    __tablename__ = "webhook"

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = _fk("account.id")
    project_id: Mapped[uuid.UUID] = _fk("project.id")
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    events: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = _created()


class WebhookDelivery(Base):
    """Eine Benachrichtigung mit allen Versuchen. Der Inhalt enthält nur Kennungen."""

    __tablename__ = "webhook_delivery"

    id: Mapped[uuid.UUID] = _uuid_pk()
    webhook_id: Mapped[uuid.UUID] = _fk("webhook.id")
    event: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status_code: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(200))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()

    __table_args__ = (Index("webhook_delivery_hook_time", "webhook_id", "created_at"),)


# --- Projekte, Erhebungen, Probeflächen ----------------------------------------


class Project(Base):
    __tablename__ = "project"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    default_license: Mapped[str] = mapped_column(String(32), nullable=False)
    default_creator: Mapped[str | None] = mapped_column(String(200))
    prior_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    candidate_list_id: Mapped[uuid.UUID | None] = _fk(
        "candidate_list.id", nullable=True, ondelete="SET NULL"
    )
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class ProjectMember(Base):
    __tablename__ = "project_member"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("account.id", ondelete="CASCADE"), primary_key=True
    )
    added_at: Mapped[datetime] = _created()


class Survey(Base):
    """Erhebung mit Zeitraum, Gebiet, Methode und Stichprobenplan."""

    __tablename__ = "survey"

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = _fk("project.id")
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    area: Mapped[Any] = _geom("MULTIPOLYGON")
    method: Mapped[SurveyMethod] = mapped_column(_enum(SurveyMethod, "survey_method"))
    sampling_design: Mapped[SamplingDesign] = mapped_column(
        _enum(SamplingDesign, "sampling_design")
    )
    plot_size_m2: Mapped[float | None] = mapped_column(Float)
    total_area_m2: Mapped[float | None] = mapped_column(Float)
    observers: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    protocol: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    sampling_plan: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    status: Mapped[SurveyStatus] = mapped_column(
        _enum(SurveyStatus, "survey_status"), nullable=False, server_default="PLANNED"
    )
    created_at: Mapped[datetime] = _created()

    __table_args__ = (
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name="survey_period",
        ),
    )


class Plot(Base):
    """Probefläche mit Geometrie und Fläche in Quadratmetern (UTM 32N)."""

    __tablename__ = "plot"

    id: Mapped[uuid.UUID] = _uuid_pk()
    survey_id: Mapped[uuid.UUID] = _fk("survey.id")
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    geom: Mapped[Any] = _geom("POLYGON", nullable=False)
    area_m2: Mapped[float] = mapped_column(Float, nullable=False)
    origin: Mapped[PlotOrigin] = mapped_column(_enum(PlotOrigin, "plot_origin"), nullable=False)
    created_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("survey_id", "code", name="plot_code_unique"),)


# --- Fotos ----------------------------------------------------------------------


class Photo(Base):
    __tablename__ = "photo"

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = _fk("project.id")
    survey_id: Mapped[uuid.UUID | None] = _fk("survey.id", nullable=True, ondelete="SET NULL")
    plot_id: Mapped[uuid.UUID | None] = _fk("plot.id", nullable=True, ondelete="SET NULL")
    plot_source: Mapped[Provenance | None] = mapped_column(_enum(Provenance, "photo_plot_source"))
    plot_note: Mapped[str | None] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_key: Mapped[str] = mapped_column(String(200), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    media_type: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    exif: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    location: Mapped[Any] = _geom("POINT")
    location_source: Mapped[Provenance | None] = mapped_column(
        _enum(Provenance, "photo_location_source")
    )
    location_accuracy_m: Mapped[float | None] = mapped_column(Float)
    altitude_m: Mapped[float | None] = mapped_column(Float)
    capture_kind: Mapped[CaptureKind | None] = mapped_column(_enum(CaptureKind, "capture_kind"))
    capture_kind_confidence: Mapped[float | None] = mapped_column(Float)
    capture_kind_source: Mapped[Provenance | None] = mapped_column(
        _enum(Provenance, "photo_capture_source")
    )
    capture_kind_scores: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    quality_findings: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    license: Mapped[str] = mapped_column(String(32), nullable=False)
    creator: Mapped[str | None] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(500))
    phash: Mapped[str | None] = mapped_column(String(16), index=True)
    status: Mapped[PhotoStatus] = mapped_column(
        _enum(PhotoStatus, "photo_status"), nullable=False, server_default="UPLOADED"
    )
    geo: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    footprint: Mapped[Any] = _geom("POLYGON")
    has_tiles: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    uploaded_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("project_id", "sha256", name="photo_project_sha256"),)


# --- Warteschlange ---------------------------------------------------------------


class Job(Base):
    __tablename__ = "job"

    id: Mapped[uuid.UUID] = _uuid_pk()
    queue: Mapped[Queue] = mapped_column(_enum(Queue, "queue"), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default="100")
    status: Mapped[JobStatus] = mapped_column(
        _enum(JobStatus, "job_status"), nullable=False, server_default="QUEUED"
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    worker_id: Mapped[str | None] = mapped_column(String(120))
    progress: Mapped[float | None] = mapped_column(Float)
    seed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    model_versions: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    code_version: Mapped[str | None] = mapped_column(String(80))
    photo_id: Mapped[uuid.UUID | None] = _fk("photo.id", nullable=True)
    project_id: Mapped[uuid.UUID | None] = _fk("project.id", nullable=True)
    parent_id: Mapped[uuid.UUID | None] = _fk("job.id", nullable=True, ondelete="SET NULL")
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    result_digest: Mapped[str | None] = mapped_column(String(64))
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    error_class: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    gpu_seconds: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    cost_eur: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")

    __table_args__ = (
        Index("job_pending", "queue", "status", "priority", "run_after"),
        Index("job_lease", "status", "lease_until"),
    )


class Worker(Base):
    """Verbundener Analyse-Worker mit Fähigkeiten und letztem Herzschlag."""

    __tablename__ = "worker"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    queues: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    capabilities: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    device: Mapped[str | None] = mapped_column(String(120))
    code_version: Mapped[str | None] = mapped_column(String(80))
    first_seen_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    idle_reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Taxa -------------------------------------------------------------------------


class Taxon(Base):
    __tablename__ = "taxon"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    gbif_key: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    scientific_name: Mapped[str] = mapped_column(String(300), nullable=False)
    canonical_name: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    rank: Mapped[str] = mapped_column(String(20), nullable=False)
    kingdom: Mapped[str | None] = mapped_column(String(120))
    phylum: Mapped[str | None] = mapped_column(String(120))
    class_name: Mapped[str | None] = mapped_column(String(120))
    order_name: Mapped[str | None] = mapped_column(String(120))
    family: Mapped[str | None] = mapped_column(String(120), index=True)
    genus: Mapped[str | None] = mapped_column(String(120), index=True)
    name_de: Mapped[str | None] = mapped_column(String(300))
    name_en: Mapped[str | None] = mapped_column(String(300))
    iucn_category: Mapped[str | None] = mapped_column(String(4))
    sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    updated_at: Mapped[datetime] = _created()


class SensitiveTaxon(Base):
    """Eintrag der Liste sensibler Taxa einer Instanz, von Hand oder aus einer Datei.

    Für ein Taxon dieser Liste werden Koordinaten in öffentlichen Ansichten und Exporten auf ein
    Raster verallgemeinert. `taxon.sensitive` folgt der Liste."""

    __tablename__ = "sensitive_taxon"

    id: Mapped[uuid.UUID] = _uuid_pk()
    taxon_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("taxon.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    origin: Mapped[str] = mapped_column(String(10), nullable=False)
    source: Mapped[str] = mapped_column(String(300), nullable=False)
    license: Mapped[str | None] = mapped_column(String(40))
    note: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()


class TaxonSource(Base):
    """Zusammenfassung eines externen Dienstes zu einem Taxon mit Belegen."""

    __tablename__ = "taxon_source"

    id: Mapped[uuid.UUID] = _uuid_pk()
    taxon_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("taxon.id", ondelete="CASCADE"), nullable=False, index=True
    )
    service: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    evidence_ids: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("taxon_id", "service", name="taxon_source_unique"),)


class CandidateList(Base):
    __tablename__ = "candidate_list"

    id: Mapped[uuid.UUID] = _uuid_pk()
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    group: Mapped[str] = mapped_column(String(40), nullable=False)
    query: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    size: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    manifest_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()


class CandidateListTaxon(Base):
    __tablename__ = "candidate_list_taxon"

    list_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("candidate_list.id", ondelete="CASCADE"), primary_key=True
    )
    taxon_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("taxon.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    occurrence_count: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")


# --- Analyseergebnisse ------------------------------------------------------------


class SpeciesPrediction(Base):
    """Artbestimmung mit kalibrierten Wahrscheinlichkeiten und Vorhersagemenge."""

    __tablename__ = "species_prediction"

    id: Mapped[uuid.UUID] = _uuid_pk()
    photo_id: Mapped[uuid.UUID] = _fk("photo.id")
    job_id: Mapped[uuid.UUID | None] = _fk("job.id", nullable=True, ondelete="SET NULL")
    region: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    candidate_list_id: Mapped[uuid.UUID | None] = _fk(
        "candidate_list.id", nullable=True, ondelete="SET NULL"
    )
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    model_revision: Mapped[str] = mapped_column(String(80), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    seed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    code_version: Mapped[str] = mapped_column(String(80), nullable=False)
    candidates: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    candidates_without_prior: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    prediction_set: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    set_level: Mapped[float] = mapped_column(Float, nullable=False)
    temperature: Mapped[float] = mapped_column(Float, nullable=False)
    prior_used: Mapped[bool] = mapped_column(Boolean, nullable=False)
    prior_weight: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    top_taxon_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("taxon.id", ondelete="SET NULL"), index=True
    )
    top_probability: Mapped[float | None] = mapped_column(Float)
    higher_rank: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    hints: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False)
    review_reasons: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    review_priority: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    random_sample: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    status: Mapped[ResultStatus] = mapped_column(
        _enum(ResultStatus, "result_status"), nullable=False, server_default="PROPOSED"
    )
    final_taxon_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("taxon.id", ondelete="SET NULL")
    )
    final_rank: Mapped[str | None] = mapped_column(String(20))
    current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = _created()


class Detection(Base):
    """Erkennung im Bild (Blüte, Krone, Objekt) aus Modell oder Begutachtung."""

    __tablename__ = "detection"

    id: Mapped[uuid.UUID] = _uuid_pk()
    photo_id: Mapped[uuid.UUID] = _fk("photo.id")
    job_id: Mapped[uuid.UUID | None] = _fk("job.id", nullable=True, ondelete="SET NULL")
    kind: Mapped[DetectionKind] = mapped_column(
        _enum(DetectionKind, "detection_kind"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    object_set: Mapped[str | None] = mapped_column(String(40))
    group_name: Mapped[str | None] = mapped_column(String(40))
    score: Mapped[float | None] = mapped_column(Float)
    probability: Mapped[float | None] = mapped_column(Float)
    bbox: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    polygon: Mapped[list[Any] | None] = mapped_column(JSONB)
    geom: Mapped[Any] = _geom("POLYGON")
    area_m2: Mapped[float | None] = mapped_column(Float)
    origin: Mapped[Provenance] = mapped_column(_enum(Provenance, "provenance"), nullable=False)
    status: Mapped[ResultStatus] = mapped_column(
        _enum(ResultStatus, "result_status"), nullable=False, server_default="PROPOSED"
    )
    model: Mapped[str | None] = mapped_column(String(200))
    model_revision: Mapped[str | None] = mapped_column(String(80))
    created_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()


class CountResult(Base):
    """Automatische Zählung einer Gruppe mit Erwartungswert und Intervall."""

    __tablename__ = "count_result"

    id: Mapped[uuid.UUID] = _uuid_pk()
    photo_id: Mapped[uuid.UUID] = _fk("photo.id")
    job_id: Mapped[uuid.UUID | None] = _fk("job.id", nullable=True, ondelete="SET NULL")
    object_set: Mapped[str] = mapped_column(String(40), nullable=False)
    group_name: Mapped[str] = mapped_column(String(40), nullable=False)
    kind: Mapped[DetectionKind] = mapped_column(_enum(DetectionKind, "count_kind"), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    model_revision: Mapped[str] = mapped_column(String(80), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    seed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    code_version: Mapped[str] = mapped_column(String(80), nullable=False)
    detections: Mapped[int] = mapped_column(Integer, nullable=False)
    expected: Mapped[float] = mapped_column(Float, nullable=False)
    lower: Mapped[int] = mapped_column(Integer, nullable=False)
    upper: Mapped[int] = mapped_column(Integer, nullable=False)
    level: Mapped[float] = mapped_column(Float, nullable=False)
    method: Mapped[str] = mapped_column(String(10), nullable=False)
    display_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    above_threshold: Mapped[int] = mapped_column(Integer, nullable=False)
    calibrated: Mapped[bool] = mapped_column(Boolean, nullable=False)
    current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = _created()


class StructureProjection(Base):
    """Gemeinsame Projektion einer Erhebung, damit Farben vergleichbar sind."""

    __tablename__ = "structure_projection"

    id: Mapped[uuid.UUID] = _uuid_pk()
    survey_id: Mapped[uuid.UUID | None] = _fk("survey.id", nullable=True)
    encoder: Mapped[str] = mapped_column(String(200), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    file_key: Mapped[str] = mapped_column(String(200), nullable=False)
    source_photo_id: Mapped[uuid.UUID | None] = _fk("photo.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()


class DetectionTemplate(Base):
    """Vorlage für die Erkennung nach Beispielen. Fachleute markieren zwei bis fünf Beispiele in
    Fotos des Projekts, die Erkennung sucht ähnliche Objekte in weiteren Fotos."""

    __tablename__ = "detection_template"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = _fk("project.id")
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    # Je Beispiel das Foto und der Rahmen in Pixeln des Fotos in Aufnahmerichtung.
    examples: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    min_score: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.1")
    display_threshold: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.3")
    created_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()


class SurveyShare(Base):
    """Öffentliche Leseansicht einer Erhebung. Gespeichert ist nur der Hash des Zugangs."""

    __tablename__ = "survey_share"

    id: Mapped[uuid.UUID] = _uuid_pk()
    survey_id: Mapped[uuid.UUID] = _fk("survey.id")
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StructureResult(Base):
    __tablename__ = "structure_result"

    id: Mapped[uuid.UUID] = _uuid_pk()
    photo_id: Mapped[uuid.UUID] = _fk("photo.id")
    job_id: Mapped[uuid.UUID | None] = _fk("job.id", nullable=True, ondelete="SET NULL")
    projection_id: Mapped[uuid.UUID | None] = _fk(
        "structure_projection.id", nullable=True, ondelete="SET NULL"
    )
    encoder: Mapped[str] = mapped_column(String(200), nullable=False)
    encoder_revision: Mapped[str] = mapped_column(String(80), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    seed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    code_version: Mapped[str] = mapped_column(String(80), nullable=False)
    quality: Mapped[str] = mapped_column(String(10), nullable=False)
    device: Mapped[str] = mapped_column(String(80), nullable=False)
    runtime_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    files: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    diversity_index: Mapped[float | None] = mapped_column(Float)
    current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = _created()


class StructureCluster(Base):
    __tablename__ = "structure_cluster"

    id: Mapped[uuid.UUID] = _uuid_pk()
    result_id: Mapped[uuid.UUID] = _fk("structure_result.id")
    index: Mapped[int] = mapped_column(Integer, nullable=False)
    color: Mapped[str] = mapped_column(String(7), nullable=False)
    area_fraction: Mapped[float] = mapped_column(Float, nullable=False)
    suggestions: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    label: Mapped[str | None] = mapped_column(String(120))
    label_taxon_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("taxon.id", ondelete="SET NULL")
    )
    named_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    named_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("result_id", "index", name="structure_cluster_index"),)


class HabitatContext(Base):
    __tablename__ = "habitat_context"

    id: Mapped[uuid.UUID] = _uuid_pk()
    photo_id: Mapped[uuid.UUID | None] = _fk("photo.id", nullable=True)
    plot_id: Mapped[uuid.UUID | None] = _fk("plot.id", nullable=True)
    landcover_class: Mapped[str | None] = mapped_column(String(60))
    landcover_composition: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    protected_areas: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    nearest_protected_area: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    elevation_m: Mapped[float | None] = mapped_column(Float)
    habitat_suggestion: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    conflict: Mapped[str | None] = mapped_column(String(300))
    evidence_ids: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = _created()


class Evidence(Base):
    """Beleg mit Quelle, Zitierweise, Lizenz, Abrufzeit, Inhalt und Prüfsumme."""

    __tablename__ = "evidence"

    id: Mapped[uuid.UUID] = _uuid_pk()
    kind: Mapped[EvidenceKind] = mapped_column(_enum(EvidenceKind, "evidence_kind"), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    citation: Mapped[str] = mapped_column(Text, nullable=False)
    license: Mapped[str | None] = mapped_column(String(120))
    url: Mapped[str | None] = mapped_column(String(1000))
    retrieved_at: Mapped[datetime] = _created()
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    project_id: Mapped[uuid.UUID | None] = _fk("project.id", nullable=True)
    photo_id: Mapped[uuid.UUID | None] = _fk("photo.id", nullable=True)
    created_at: Mapped[datetime] = _created()


class Summary(Base):
    """Ökologische Beschreibung, versioniert und als automatisch erstellt gekennzeichnet."""

    __tablename__ = "summary"

    id: Mapped[uuid.UUID] = _uuid_pk()
    scope: Mapped[SummaryScope] = mapped_column(_enum(SummaryScope, "summary_scope"))
    scope_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(2), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    sentences: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    evidence_package: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    check_report: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    generated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    status: Mapped[SummaryStatus] = mapped_column(
        _enum(SummaryStatus, "summary_status"), nullable=False, server_default="DRAFT"
    )
    created_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    released_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()

    __table_args__ = (
        UniqueConstraint("scope", "scope_id", "language", "version", name="summary_version"),
    )


# --- Berichte -------------------------------------------------------------------------


class Report(Base):
    """Bericht als PDF mit Herkunft und Nutzungsrecht, etwa eine regionale Artenliste."""

    __tablename__ = "report"

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = _fk("project.id")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    origin: Mapped[str] = mapped_column(String(300), nullable=False)
    rights: Mapped[str] = mapped_column(String(300), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[ReportStatus] = mapped_column(
        _enum(ReportStatus, "report_status"), nullable=False, server_default="PENDING"
    )
    error_code: Mapped[str | None] = mapped_column(String(40))
    pages: Mapped[int | None] = mapped_column(Integer)
    sections: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    embedding_model: Mapped[str | None] = mapped_column(String(200))
    job_id: Mapped[uuid.UUID | None] = _fk("job.id", nullable=True, ondelete="SET NULL")
    uploaded_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    created_at: Mapped[datetime] = _created()
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("project_id", "sha256", name="report_project_sha256"),)


class ReportSection(Base):
    """Abschnitt eines Berichts auf genau einer Seite, mit Volltextindex und Einbettung.

    Die Einbettung hat keine feste Länge, weil sie vom eingestellten Modell abhängt. Die Suche
    vergleicht nur Einbettungen desselben Modells und derselben Länge."""

    __tablename__ = "report_section"

    id: Mapped[uuid.UUID] = _uuid_pk()
    report_id: Mapped[uuid.UUID] = _fk("report.id")
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    page: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    search: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple'::regconfig, content)", persisted=True)
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector())

    __table_args__ = (
        UniqueConstraint("report_id", "position", name="report_section_position"),
        Index("report_section_search", "search", postgresql_using="gin"),
    )


class Review(Base):
    """Begutachtung durch Fachleute mit Vorher, Nachher und Modellstand."""

    __tablename__ = "review"

    id: Mapped[uuid.UUID] = _uuid_pk()
    project_id: Mapped[uuid.UUID] = _fk("project.id")
    photo_id: Mapped[uuid.UUID] = _fk("photo.id")
    target: Mapped[ReviewTarget] = mapped_column(_enum(ReviewTarget, "review_target"))
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    before: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    after: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    comment: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    model_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    random_sample: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    reviewer_id: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    second_reviewer_id: Mapped[uuid.UUID | None] = _fk(
        "account.id", nullable=True, ondelete="SET NULL"
    )
    second_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[ReviewStatus] = mapped_column(
        _enum(ReviewStatus, "review_status"), nullable=False, server_default="FINAL"
    )
    created_at: Mapped[datetime] = _created()


# --- Validierung ------------------------------------------------------------------


class Dataset(Base):
    __tablename__ = "dataset"

    id: Mapped[uuid.UUID] = _uuid_pk()
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[DatasetKind] = mapped_column(_enum(DatasetKind, "dataset_kind"))
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    project_id: Mapped[uuid.UUID | None] = _fk("project.id", nullable=True)
    manifest_path: Mapped[str | None] = mapped_column(String(300))
    manifest_sha256: Mapped[str | None] = mapped_column(String(64))
    datasheet_path: Mapped[str | None] = mapped_column(String(300))
    item_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    licenses: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = _created()

    __table_args__ = (UniqueConstraint("slug", "version", name="dataset_slug_version"),)


class DatasetItem(Base):
    __tablename__ = "dataset_item"

    id: Mapped[uuid.UUID] = _uuid_pk()
    dataset_id: Mapped[uuid.UUID] = _fk("dataset.id")
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    media_url: Mapped[str | None] = mapped_column(String(1000))
    sha256: Mapped[str | None] = mapped_column(String(64))
    license: Mapped[str] = mapped_column(String(60), nullable=False)
    creator: Mapped[str | None] = mapped_column(String(300))
    source_dataset: Mapped[str | None] = mapped_column(String(300))
    labels: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    split: Mapped[Split] = mapped_column(_enum(Split, "split"), nullable=False)
    duplicate_group: Mapped[str | None] = mapped_column(String(80))
    photo_id: Mapped[uuid.UUID | None] = _fk("photo.id", nullable=True, ondelete="SET NULL")

    __table_args__ = (UniqueConstraint("dataset_id", "external_id", name="dataset_item_unique"),)


class ValidationRun(Base):
    __tablename__ = "validation_run"

    id: Mapped[uuid.UUID] = _uuid_pk()
    dataset_id: Mapped[uuid.UUID | None] = _fk("dataset.id", nullable=True, ondelete="SET NULL")
    workflow: Mapped[str] = mapped_column(String(40), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    config_version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[RunStatus] = mapped_column(
        _enum(RunStatus, "run_status"), nullable=False, server_default="QUEUED"
    )
    simulator: Mapped[bool] = mapped_column(Boolean, nullable=False)
    hardware: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    code_version: Mapped[str | None] = mapped_column(String(80))
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    report_path: Mapped[str | None] = mapped_column(String(300))
    progress: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    job_id: Mapped[uuid.UUID | None] = _fk("job.id", nullable=True, ondelete="SET NULL")
    created_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    # Anlass des Laufs, etwa ein Nachtest mit Stand der Modellkonfiguration und Vorgängerlauf.
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")


class ValidationResult(Base):
    __tablename__ = "validation_result"

    id: Mapped[uuid.UUID] = _uuid_pk()
    run_id: Mapped[uuid.UUID] = _fk("validation_run.id")
    item_id: Mapped[uuid.UUID | None] = _fk("dataset_item.id", nullable=True)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    expected: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    predicted: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    correct: Mapped[bool | None] = mapped_column(Boolean)
    runtime_ms: Mapped[float | None] = mapped_column(Float)


class TrlAssessment(Base):
    __tablename__ = "trl_assessment"

    id: Mapped[uuid.UUID] = _uuid_pk()
    workflow: Mapped[str] = mapped_column(String(40), nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    evidence: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    missing: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    risks: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    assessed_at: Mapped[datetime] = _created()
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    __table_args__ = (CheckConstraint("level BETWEEN 1 AND 9", name="trl_level_range"),)


# --- Betrieb ----------------------------------------------------------------------


class GpuSession(Base):
    __tablename__ = "gpu_session"

    id: Mapped[uuid.UUID] = _uuid_pk()
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    instance: Mapped[str] = mapped_column(String(200), nullable=False)
    state: Mapped[GpuState] = mapped_column(_enum(GpuState, "gpu_state"), nullable=False)
    reason: Mapped[str] = mapped_column(String(200), nullable=False)
    requested_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")
    requested_at: Mapped[datetime] = _created()
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stop_reason: Mapped[str | None] = mapped_column(String(200))
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_job_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    price_eur_hour: Mapped[float] = mapped_column(Float, nullable=False)
    cost_eur: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")

    __table_args__ = (
        Index(
            "gpu_session_one_active",
            "provider",
            unique=True,
            postgresql_where=text("state IN ('STARTING', 'READY', 'STOPPING')"),
        ),
    )


class AlertState(Base):
    """Zustand einer Regel der Überwachung, damit jede Störung einmal gemeldet wird."""

    __tablename__ = "alert_state"

    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")


class ModelRegistry(Base):
    """Modellregister mit aktiver Konfiguration (Temperatur, Schwellen, Niveau)."""

    __tablename__ = "model_registry"

    id: Mapped[uuid.UUID] = _uuid_pk()
    task: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(300), nullable=False)
    revision: Mapped[str] = mapped_column(String(80), nullable=False)
    license: Mapped[str] = mapped_column(String(60), nullable=False)
    files: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    config_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    reason: Mapped[str] = mapped_column(String(300), nullable=False, server_default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = _created()

    __table_args__ = (
        Index(
            "model_registry_one_active",
            "task",
            "name",
            unique=True,
            postgresql_where=text("active"),
        ),
    )


class InstanceSettingsRow(Base):
    """Fachliche Einstellungen als ein einziger Datensatz."""

    __tablename__ = "instance_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    values: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = _created()
    updated_by: Mapped[uuid.UUID | None] = _fk("account.id", nullable=True, ondelete="SET NULL")

    __table_args__ = (CheckConstraint("id = 1", name="instance_settings_single"),)


class ProtectedArea(Base):
    """Schutzgebiet aus einem Import, etwa den WFS-Daten des BfN."""

    __tablename__ = "protected_area"

    id: Mapped[uuid.UUID] = _uuid_pk()
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    category: Mapped[str] = mapped_column(String(10), nullable=False)
    source_id: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    geom: Mapped[Any] = _geom("MULTIPOLYGON", nullable=False)
    properties: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    imported_at: Mapped[datetime] = _created()

    __table_args__ = (
        UniqueConstraint("source", "category", "source_id", name="protected_area_source"),
    )


class ExternalCache(Base):
    """Zwischenspeicher externer Dienste, je Dienst und verallgemeinerter Abfrage."""

    __tablename__ = "external_cache"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    service: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    url: Mapped[str] = mapped_column(String(1000), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    retrieved_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditEvent(Base):
    """Unveränderliches Audit. Ein Trigger verhindert UPDATE, DELETE und TRUNCATE."""

    __tablename__ = "audit_event"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = _created()
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    actor_label: Mapped[str] = mapped_column(String(320), nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    object_type: Mapped[str] = mapped_column(String(60), nullable=False)
    object_id: Mapped[str | None] = mapped_column(String(80))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    request_id: Mapped[str | None] = mapped_column(String(40))
