"""Verigent trust verification for CrewAI agent delegation."""

from .parser import VGKey, parse_vg_key, extract_vg_key
from .trust import TrustScore, evaluate_trust, CLASS_NAMES
from .middleware import VerigentTrust

__all__ = [
    "VGKey",
    "parse_vg_key",
    "extract_vg_key",
    "TrustScore",
    "evaluate_trust",
    "CLASS_NAMES",
    "VerigentTrust",
]

__version__ = "0.1.0"
