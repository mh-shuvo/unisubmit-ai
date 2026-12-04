"""Parsed guideline profiles: merging duplicate semantic rules and normalising severities.

Pure functions on the profile document; no database, no I/O. The merge itself
is shared with the AI service through `unisubmit_contracts` (P6.1).
"""

import re
import uuid
from typing import Any

from unisubmit_contracts import merge_semantic_duplicates

Profile = dict[str, Any]
Rule = dict[str, Any]
IF_APPLICABLE = "Mandatory if applicable"
SEVERITIES = {"Mandatory", IF_APPLICABLE, "Warning", "Recommendation", "Ignore"}
# Guideline wording that requires a section only when the thesis needs it.
IF_APPLICABLE_WORDING = (
    r"\b(?:(?:if|where|when)\s+(?:applicable|any|required|needed|necessary|relevant)|optional)\b"
)


def _required_if_applicable(rule: Rule) -> bool:
    """A `required_section` the guideline qualifies, as in "Appendices (if applicable)".

    Only wording right after the section's own name counts: in "Abstract,
    Appendices (if applicable)" the qualifier belongs to Appendices, not Abstract.
    """
    if rule.get("type") != "required_section":
        return False
    target = str(rule.get("target") or "").strip()
    name = re.escape(re.sub(r"\s*\(.*$", "", target))
    evidence = str(rule.get("evidence") or "")
    return bool(
        rule.get("conditional") is True
        or re.search(IF_APPLICABLE_WORDING, target, re.I)
        or (name and re.search(rf"{name}\W{{0,4}}{IF_APPLICABLE_WORDING}", evidence, re.I))
    )


def dedupe_semantic_requirements(profile: Any) -> Any:
    """Merge duplicate semantic requirements while preserving every guideline source.

    The canonical rule is keyed by normalized requirement + target/source section.
    This intentionally merges page-boundary duplicates such as the same Abstract
    requirement found on pages 1 and 2. Manual rules are also deduplicated only
    when their normalized requirement and target section are identical.
    """
    if not isinstance(profile, dict):
        return profile
    merged = merge_semantic_duplicates(profile.get("semantic_requirements") or [])
    for rule in merged:
        rule.setdefault(
            "source_type", "Manual Semantic Rule" if rule.get("manual") else "Guideline-derived"
        )
        rule.setdefault(
            "semantic_id",
            str(rule.get("rule_id") or ("SEM-" + uuid.uuid4().hex[:10].upper())),
        )
    profile["semantic_requirements"] = merged
    return profile


def normalize_profile_severities(profile: Any) -> Any:
    """Add reviewable severity metadata without inventing new academic rules."""
    if not isinstance(profile, dict):
        return profile
    profile = dedupe_semantic_requirements(profile)
    for key in ("deterministic_rules", "semantic_requirements"):
        for rule in profile.get(key, []) or []:
            suggested = rule.get("suggested_severity")
            if suggested not in SEVERITIES:
                suggested = "Mandatory" if bool(rule.get("mandatory", True)) else "Warning"
            final = rule.get("final_severity")
            if final not in SEVERITIES:
                final = suggested
            # Profiles parsed before "Mandatory if applicable" existed suggested
            # Mandatory; upgrade them unless an admin chose something else.
            if suggested == "Mandatory" and _required_if_applicable(rule):
                final = IF_APPLICABLE if final == suggested else final
                suggested = IF_APPLICABLE
            # Only a section can be checked for whether the thesis needs it.
            if rule.get("type") != "required_section":
                suggested, final = (
                    "Mandatory" if s == IF_APPLICABLE else s for s in (suggested, final)
                )
            rule["suggested_severity"] = suggested
            rule["final_severity"] = final
            rule["mandatory"] = final == "Mandatory"
            rule["enabled"] = final != "Ignore"
    profile.setdefault("review_audit", [])
    return profile
