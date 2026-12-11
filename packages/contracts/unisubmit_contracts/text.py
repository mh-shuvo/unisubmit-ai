"""Text helpers both services used to keep their own copies of."""

import re
from collections.abc import Iterable
from typing import Any

Rule = dict[str, Any]


def semantic_norm(text: object) -> str:
    """A requirement's wording reduced to what identifies it, so "The abstract must
    be one page" and "The abstract shall be one page." are the same rule."""
    s = str(text or "").strip().lower()
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\b(should|shall|must|required to|needs to|need to)\b", "must", s)
    return re.sub(r"\s+", " ", s).strip()


def cited_pages(rule: Rule) -> set[int]:
    """Every page a rule cites. The model may give `source_pages` as a list, a
    single number or a string; a string is one page, not one per digit (DEF-044)."""
    cited = rule.get("source_pages")
    values = list(cited) if isinstance(cited, (list, tuple, set)) else [cited]
    values.append(rule.get("source_page"))
    pages = set()
    for value in values:
        if value is None:
            continue
        try:
            pages.add(int(value))
        except (TypeError, ValueError):
            continue
    return pages


def merge_semantic_duplicates(rules: Iterable[object]) -> list[Rule]:
    """Merge semantic requirements that state the same thing for the same section.

    Page-boundary duplicates (the same Abstract rule found on pages 1 and 2)
    become one rule citing both pages, with both pieces of evidence and a
    `merged_duplicate_count`. Entries that are not objects or have no
    requirement text are dropped.
    """
    merged: list[Rule] = []
    by_key: dict[tuple[str, str], Rule] = {}
    for raw in rules:
        if not isinstance(raw, dict) or not str(raw.get("requirement") or "").strip():
            continue
        rule = dict(raw)
        section = str(rule.get("target_section") or rule.get("source_section") or "").strip()
        key = (semantic_norm(rule["requirement"]), semantic_norm(section))
        base = by_key.get(key)
        if base is None:
            rule["source_pages"] = sorted(cited_pages(rule))
            if rule["source_pages"] and not rule.get("source_page"):
                rule["source_page"] = rule["source_pages"][0]
            rule["target_section"] = section
            by_key[key] = rule
            merged.append(rule)
            continue
        base["source_pages"] = sorted(set(base.get("source_pages") or []) | cited_pages(rule))
        if base["source_pages"]:
            base["source_page"] = base["source_pages"][0]
        # Keep evidence from both pages without repeating identical text.
        evidence: list[str] = []
        for text in (
            str(base.get("evidence") or "").strip(),
            str(rule.get("evidence") or "").strip(),
        ):
            if text and text not in evidence:
                evidence.append(text)
        if evidence:
            base["evidence"] = " | ".join(evidence)[:1600]
        base["merged_duplicate_count"] = int(base.get("merged_duplicate_count") or 0) + 1
    return merged
