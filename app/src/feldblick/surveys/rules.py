"""Regeln für Erhebungen, die mehrere Routen teilen."""

from __future__ import annotations

from feldblick.db.models import Survey, SurveyStatus
from feldblick.errors import SurveyClosedError


def ensure_open(survey: Survey) -> None:
    """Schreibschutz abgeschlossener Erhebungen. Die Begutachtung prüft das nicht."""
    if survey.status is SurveyStatus.CLOSED:
        raise SurveyClosedError()
