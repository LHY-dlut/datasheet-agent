"""Shared datasheet discovery and intake rules for REST and MCP adapters."""

from .service import CandidateDocument, DatasheetIntakeResult, ingest_datasheet, resolve_datasheet

__all__ = [
    "CandidateDocument",
    "DatasheetIntakeResult",
    "ingest_datasheet",
    "resolve_datasheet",
]
