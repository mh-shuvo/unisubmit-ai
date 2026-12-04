"""Rule shapes the core accepts, and merging rule sets without duplicates."""

from typing import Any

from unisubmit_contracts import merge_semantic_duplicates


def normalize_rule_profile(profile: Any) -> dict[str, Any]:
    """Keep only safe, explicit rule shapes. Unknown rules remain semantic."""
    if not isinstance(profile, dict):
        return {
            "deterministic_rules": [],
            "semantic_requirements": [],
            "cover_page": {},
        }
    out: dict[str, Any] = {
        "deterministic_rules": [],
        "semantic_requirements": [],
        "cover_page": (
            profile.get("cover_page") if isinstance(profile.get("cover_page"), dict) else {}
        ),
    }
    allowed = {
        "page_size",
        "body_font",
        "body_font_size_pt",
        "margin_left_mm",
        "margin_right_mm",
        "margin_top_mm",
        "margin_bottom_mm",
        "line_spacing",
        "min_pages",
        "max_pages",
        "required_section",
        "section_max_words",
        "section_min_words",
        "page_numbering_required",
        "heading_alignment",
        "heading_font_size_pt",
        "heading_bold_required",
        "heading_case",
        "body_alignment",
        "body_regular_required",
        "figure_caption_position",
        "table_caption_position",
        "section_forbidden_element",
    }
    for r in profile.get("deterministic_rules", []) or []:
        if not isinstance(r, dict):
            continue
        rr = {
            "type": str(r.get("type", "")).strip(),
            "target": str(r.get("target", "")).strip(),
            "value": r.get("value"),
            "mandatory": bool(r.get("mandatory", True)),
            # Required only if the thesis needs it; the core checks for references.
            "conditional": r.get("conditional") is True,
            "source_page": r.get("source_page"),
            "source_section": str(r.get("source_section", "")).strip(),
            "evidence": str(r.get("evidence", "")).strip()[:500],
        }
        if rr["type"] in allowed:
            out["deterministic_rules"].append(rr)
        else:
            out["semantic_requirements"].append(
                {
                    "requirement": rr["evidence"]
                    or f"{rr['type']} {rr['target']} {rr['value']}".strip(),
                    "mandatory": rr["mandatory"],
                    "source_page": rr["source_page"],
                    "source_section": rr["source_section"],
                }
            )
    for r in profile.get("semantic_requirements", []) or []:
        if isinstance(r, dict) and str(r.get("requirement", "")).strip():
            out["semantic_requirements"].append(
                {
                    "requirement": str(r.get("requirement")).strip()[:1000],
                    "mandatory": bool(r.get("mandatory", True)),
                    "source_page": r.get("source_page"),
                    "source_section": str(r.get("source_section", "")).strip(),
                }
            )
    return out


def _rule_key(rule: dict[str, Any]) -> tuple[str, str]:
    return (
        str(rule.get("type", "")).strip().lower(),
        str(rule.get("target", "")).strip().lower(),
    )


def add_rule_unique(rules: list[dict[str, Any]], rule: dict[str, Any]) -> None:
    key = _rule_key(rule)
    if not key[0]:
        return
    for existing in rules:
        if _rule_key(existing) == key:
            return
    rules.append(rule)


def merge_profiles(primary: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    merged = normalize_rule_profile(primary or {})
    fb = normalize_rule_profile(fallback or {})
    for r in fb.get("deterministic_rules", []):
        add_rule_unique(merged["deterministic_rules"], r)
    merged["semantic_requirements"] = merge_semantic_duplicates(
        (merged.get("semantic_requirements") or []) + (fb.get("semantic_requirements") or [])
    )
    return merged
