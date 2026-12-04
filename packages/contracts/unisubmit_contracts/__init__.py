"""The contract between the UniSubmit web app and its AI service (P6.1).

Both services import these models, so a field cannot change on one side only.
Every model accepts unknown fields: an older or newer peer may send more than
this version knows, and dropping them would lose data rather than fail loudly.
"""

from .profile import GuidelineProfile, GuidelineProfileResponse
from .text import cited_pages, merge_semantic_duplicates, semantic_norm
from .validation import SemanticResult, ValidateRequest, ValidateResponse

__all__ = [
    "GuidelineProfile",
    "GuidelineProfileResponse",
    "SemanticResult",
    "ValidateRequest",
    "ValidateResponse",
    "cited_pages",
    "merge_semantic_duplicates",
    "semantic_norm",
]
