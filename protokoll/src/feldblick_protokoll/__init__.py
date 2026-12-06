"""Gemeinsame Schemata für Anwendung und Analyse-Worker.

Anwendung und Analyse-Worker teilen nur dieses Paket. Der Worker braucht keinen
Zugang zur Datenbank, er spricht ausschließlich HTTPS mit der Anwendung.
"""

from feldblick_protokoll.messages import (
    PROTOKOLL_VERSION,
    Capabilities,
    ClaimedJob,
    ClaimRequest,
    Failure,
    Heartbeat,
    HeartbeatReply,
    IdleReport,
    InputFile,
    ModelRef,
    ResultEnvelope,
    SubmitReply,
)
from feldblick_protokoll.payloads import (
    ANALYSIS_KINDS,
    HABITATS,
    AnalysisPayload,
    CaptureKindPayload,
    CrownPayload,
    DetectionPayload,
    HabitatPayload,
    ImageDescriptionPayload,
    SpeciesPayload,
    StructurePayload,
)

__all__ = [
    "ANALYSIS_KINDS",
    "HABITATS",
    "PROTOKOLL_VERSION",
    "AnalysisPayload",
    "Capabilities",
    "CaptureKindPayload",
    "ClaimRequest",
    "ClaimedJob",
    "CrownPayload",
    "DetectionPayload",
    "Failure",
    "HabitatPayload",
    "Heartbeat",
    "HeartbeatReply",
    "IdleReport",
    "ImageDescriptionPayload",
    "InputFile",
    "ModelRef",
    "ResultEnvelope",
    "SpeciesPayload",
    "StructurePayload",
    "SubmitReply",
]
