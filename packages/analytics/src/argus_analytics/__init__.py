"""ARGUS analytics — hậu kiểm thông đồng từ bài làm trắc nghiệm (Phần VI.9)."""

from argus_analytics.collusion import (
    CollusionResult,
    PairFinding,
    analyze_collusion,
    benjamini_hochberg,
    canonicalize,
    collusion_graph,
)

__all__ = [
    "CollusionResult",
    "PairFinding",
    "analyze_collusion",
    "benjamini_hochberg",
    "canonicalize",
    "collusion_graph",
]
