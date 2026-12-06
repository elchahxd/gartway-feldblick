"""Umsetzungen der Schnittstellen mit konkreten Modellen."""

from __future__ import annotations

from typing import Any

import torch


def pooled(output: Any) -> torch.Tensor:
    """Merkmalsvektor aus einer Modellausgabe, als Tensor oder mit `pooler_output`."""
    if isinstance(output, torch.Tensor):
        return output
    value = output.pooler_output
    assert isinstance(value, torch.Tensor)
    return value


def quiet_transformers() -> None:
    """Keine Fortschrittsbalken und nur Fehler aus transformers im Protokoll."""
    from transformers.utils import logging

    logging.set_verbosity_error()
    logging.disable_progress_bar()
