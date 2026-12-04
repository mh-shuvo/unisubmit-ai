"""Semantic validation: what the web app sends to `/v1/rag/validate` and gets back."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# Callers name the Qdrant collection explicitly, by template version id (DEF-032).
COLLECTION_PATTERN = r"^[A-Za-z0-9_]{1,128}$"
SEMANTIC_STATUSES = ("PASS", "FAIL", "WARNING", "NOT VERIFIED")


class OpenModel(BaseModel):
    """Keeps fields this version does not know, so a newer peer's data survives."""

    model_config = ConfigDict(extra="allow")


class ValidateRequest(OpenModel):
    collection: str | None = Field(default=None, pattern=COLLECTION_PATTERN)
    department: str
    program: str
    submission_type: str
    template_version: str
    student_text: str
    query: str = "What requirements are relevant to this part of the submission?"
    # None: the model the AI service is configured with.
    base_model: str | None = None
    limit: int = Field(default=6, ge=1, le=100)
    # Parsed semantic requirements as the guideline profile stores them.
    explicit_requirements: list[dict[str, Any]] = Field(default_factory=list, max_length=80)


class SemanticResult(OpenModel):
    """One semantic requirement's verdict, a row of the validation report."""

    category: str = "Semantic Compliance"
    semantic_id: str
    name: str
    requirement: str
    severity: str
    # One of SEMANTIC_STATUSES; the AI service coerces anything else to NOT VERIFIED.
    status: str
    message: str = ""
    detected: str = ""
    correction: str = ""
    source_page: Any = None
    source_pages: list[Any] = Field(default_factory=list)
    source_section: str = ""
    source_text: str = ""
    confidence: Any = None
    source_type: str = "Guideline-derived"
    affected_pages: list[Any] = Field(default_factory=list)
    occurrences: list[Any] = Field(default_factory=list)


class ValidateResponse(OpenModel):
    status: str = "success"
    run_id: str = ""
    collection: str = ""
    model: str = ""
    retrieved_sources: list[dict[str, Any]] = Field(default_factory=list)
    # The Markdown assessment the report shows under "AI suggestions".
    response: str = ""
    semantic_results: list[SemanticResult] = Field(default_factory=list)
    semantic_overall_status: str = ""
    semantic_batches: int = 0
    semantic_batches_failed: list[int] = Field(default_factory=list)
