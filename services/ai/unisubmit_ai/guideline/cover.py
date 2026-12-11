"""The sample cover page a guideline shows, as positioned text blocks."""

import re
from typing import Any

import fitz  # PyMuPDF


def extract_cover_candidate(doc: fitz.Document) -> dict[str, Any]:
    """Infer a cover/title-page sample even when the page is not explicitly labelled.

    The guideline is expected to contain a standard textual template. We first look
    for explicit labels, then for a strong constellation of cover-page anchors.
    """
    candidate = None
    reason = ""
    explicit_markers = [
        "sample cover page",
        "sample title page",
        "cover page format",
        "title page format",
        "specimen title page",
    ]
    anchor_patterns = [
        r"prepared by",
        r"student id",
        r"supervised by",
        r"department of",
        r"university",
        r"month[, ]+year",
        r"partial fulfillment",
        r"title of the thesis",
    ]
    for idx, page in enumerate(doc):
        txt = (page.get_text("text") or "").lower()
        if any(k in txt for k in explicit_markers):
            candidate = idx
            reason = "explicit_label"
            break
        hits = sum(bool(re.search(p, txt, re.I)) for p in anchor_patterns)
        if hits >= 5:
            candidate = idx
            reason = f"template_pattern:{hits}_anchors"
            break
    if candidate is None:
        return {"detected": False, "detection_reason": "no_cover_pattern"}
    page = doc[candidate]
    rect = page.rect
    blocks = []
    for b in page.get_text("dict").get("blocks", []):
        for line in b.get("lines", []):
            spans = line.get("spans", [])
            text = " ".join((sp.get("text") or "").strip() for sp in spans).strip()
            if not text:
                continue
            x0, y0, x1, y1 = line.get("bbox", (0, 0, 0, 0))
            blocks.append(
                {
                    "text": text[:240],
                    "x0": round(x0 / rect.width, 4),
                    "y0": round(y0 / rect.height, 4),
                    "x1": round(x1 / rect.width, 4),
                    "y1": round(y1 / rect.height, 4),
                    "font_size": round(max([float(sp.get("size", 0)) for sp in spans] or [0]), 1),
                    "bold": any("bold" in str(sp.get("font", "")).lower() for sp in spans),
                }
            )
    page_text = (page.get_text("text") or "").lower()
    # A template embedded in setup instructions is useful for required cover fields
    # and ordering, but its page coordinates are not a true cover-page geometry sample.
    inline_markers = ("ms word setup", "font settings", "custom margins", "page break")
    is_inline_template = any(m in page_text for m in inline_markers)
    geometry_mode = "structure_only" if is_inline_template else "visual_layout"
    return {
        "detected": True,
        "guideline_page": candidate + 1,
        "blocks": blocks[:120],
        "detection_reason": reason,
        "geometry_mode": geometry_mode,
    }
