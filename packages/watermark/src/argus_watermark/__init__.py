"""ARGUS — watermark ẩn cho từng bản đề thi và truy vết lộ đề (R&D)."""

from argus_watermark.core import Extraction, embed, extract, payload_bits, scale_candidates, trace
from argus_watermark.registry import CopyRecord, Registry

__all__ = [
    "CopyRecord",
    "Extraction",
    "Registry",
    "embed",
    "extract",
    "payload_bits",
    "scale_candidates",
    "trace",
]
