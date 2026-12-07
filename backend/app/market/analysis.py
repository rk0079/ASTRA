"""Provider-neutral, evidence-bound contract for future AI research assistance."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class AnalysisContext:
    instrument: str
    data_source: str
    data_timestamp: datetime
    evidence: tuple[str, ...]


class AnalysisProvider(Protocol):
    name: str

    def status(self) -> dict: ...

    def explain(self, context: AnalysisContext) -> dict: ...


class UnconfiguredAnalysisProvider:
    """Safe default: never invents an explanation when no reviewed provider exists."""

    name = "unconfigured"

    def status(self) -> dict:
        return {
            "provider": self.name,
            "state": "unavailable",
            "reason": "analysis_provider_not_configured",
            "uses_timestamped_evidence": True,
        }

    def explain(self, context: AnalysisContext) -> dict:
        return {
            "available": False,
            "provider": self.name,
            "instrument": context.instrument,
            "data_source": context.data_source,
            "data_timestamp": context.data_timestamp.isoformat(),
            "analysis": None,
            "evidence": list(context.evidence),
            "reason": "analysis_provider_not_configured",
        }
