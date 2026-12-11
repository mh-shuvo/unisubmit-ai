"""Guideline parsing: what `/v1/guideline/profile` returns."""

from typing import Any

from pydantic import Field

from .validation import OpenModel


class GuidelineProfile(OpenModel):
    """Rules parsed from a guideline. Rules stay plain objects: their keys vary
    by rule type, and admins' review fields are added to them later."""

    deterministic_rules: list[dict[str, Any]] = Field(default_factory=list)
    semantic_requirements: list[dict[str, Any]] = Field(default_factory=list)
    cover_page: dict[str, Any] = Field(default_factory=dict)


class GuidelineProfileResponse(OpenModel):
    status: str = "success"
    profile: GuidelineProfile
    counts: dict[str, Any] = Field(default_factory=dict)
