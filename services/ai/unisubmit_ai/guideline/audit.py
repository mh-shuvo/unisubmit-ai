"""Checks on a parsed guideline: does it fit the program, did the parse cover it."""

import re
from typing import Any


def program_guideline_consistency(program: str, page_items: list[dict[str, Any]]) -> dict[str, Any]:
    text = " ".join(x.get("text", "") for x in page_items).lower()
    program_low = (program or "").lower()
    detected = []
    patterns = [
        ("Bachelor of Science", r"bachelor\s+of\s+science"),
        ("Master of Science", r"master\s+of\s+science"),
        ("M.Sc.", r"\bm\.?\s*sc\.?\b"),
        ("B.Sc.", r"\bb\.?\s*sc\.?\b"),
        ("Master's", r"\bmaster(?:['’]s|s)?\b"),
        ("Bachelor's", r"\bbachelor(?:['’]s|s)?\b"),
        ("Doctor of Philosophy", r"doctor\s+of\s+philosophy"),
        ("Ph.D.", r"\bph\.?\s*d\.?\b"),
        ("Doctoral", r"\bdoctoral\b"),
    ]
    for label, pat in patterns:
        if re.search(pat, text, re.I):
            detected.append(label)
    text_levels = {
        "bachelor": any(x.startswith(("Bachelor", "B.Sc")) for x in detected),
        "master": any(x.startswith(("Master", "M.Sc")) for x in detected),
        "doctoral": any(x.startswith(("Doctor", "Ph.D")) for x in detected),
    }

    def _program_level(name: str) -> str:
        if re.search(r"doctoral|doctor|\bph\.?\s*d\.?\b", name):
            return "doctoral"
        if re.search(r"master|\bm\.?\s*sc\.?\b", name):
            return "master"
        if re.search(r"bachelor|\bb\.?\s*sc\.?\b", name):
            return "bachelor"
        return ""

    mismatch = False
    note = ""
    level = _program_level(program_low)
    # A guideline naming several levels serves them all; only a guideline
    # whose degree statements exclude the configured level is a mismatch.
    if level and any(text_levels.values()) and not text_levels[level]:
        mismatch = True
        others = " and ".join(k for k, v in text_levels.items() if v)
        note = (
            f"Configured program appears to be a {level}-level program, "
            f"while the guideline text contains only {others}-level degree statements."
        )
    return {"mismatch": mismatch, "detected_degree_markers": detected, "note": note}


def coverage_audit(page_items: list[dict[str, Any]], profile: dict[str, Any]) -> dict[str, Any]:
    text = " ".join(x.get("text", "") for x in page_items).lower()
    types = {r.get("type") for r in profile.get("deterministic_rules", [])}
    checks = [
        (
            "margins",
            "margin" in text,
            {"margin_left_mm", "margin_right_mm", "margin_top_mm", "margin_bottom_mm"} & types,
        ),
        ("line spacing", "line spacing" in text, {"line_spacing"} & types),
        (
            "chapter/heading styles",
            ("heading 1" in text or "chapter title" in text),
            {"heading_font_size_pt", "heading_alignment", "heading_bold_required"} & types,
        ),
        (
            "abstract word limit",
            ("abstract" in text and "word" in text),
            {"section_min_words", "section_max_words"} & types,
        ),
        (
            "figure caption",
            ("figure" in text and "caption" in text),
            {"figure_caption_position"} & types,
        ),
        (
            "table caption",
            ("table" in text and "caption" in text),
            {"table_caption_position"} & types,
        ),
    ]
    missing = [name for name, present, found in checks if present and not found]
    return {
        "missing_categories": missing,
        "coverage_ok": not missing,
        "checked_categories": [name for name, present, _ in checks if present],
    }
