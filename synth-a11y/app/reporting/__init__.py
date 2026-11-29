"""Checkpoint 7: evidence-grounded findings and comparative reporting."""
from .contracts import REPORT_GENERATION_VERSION, REPORT_SCHEMA_VERSION, ReportRequest
from .service import build_results_report

__all__ = [
    "REPORT_GENERATION_VERSION",
    "REPORT_SCHEMA_VERSION",
    "ReportRequest",
    "build_results_report",
]
