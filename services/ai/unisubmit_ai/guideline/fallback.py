"""Rules read straight from the text of a standard university guideline.

Runs alongside the model, so a guideline still yields its explicit rules when
the model is slow, offline or returns unusable JSON.
"""

import re
from typing import Any

from unisubmit_contracts import merge_semantic_duplicates

from .rules import add_rule_unique


def standard_text_rule_fallback(page_items: list[dict[str, Any]]) -> dict[str, Any]:
    """Rule-oriented parser for standard textual university guidelines.

    Parses line/bullet style requirements and preserves page-level evidence. It is
    deliberately conservative: only explicit wording and obvious template headings
    are turned into rules.
    """
    rules: list[dict[str, Any]] = []
    semantics: list[dict[str, Any]] = []
    heading_names = set()

    def add(rule: dict[str, Any]) -> None:
        add_rule_unique(rules, rule)

    def clean(x: str | None) -> str:
        return re.sub(r"\s+", " ", x or "").strip()

    def mm(v: str, u: str | None) -> float:
        size = float(v)
        return round(size * 25.4 if (u or "").lower().startswith("in") else size, 2)

    for item in page_items:
        page = int(item.get("page") or 0) or None
        raw = item.get("text", "") or ""
        lines = [clean(x) for x in raw.splitlines() if clean(x)]
        text = " ".join(lines)
        # page size
        for page_size in re.finditer(
            r"(?i)(?:page|paper)\s*size\s*[:\-]?[^\n.;]{0,80}?\b(A4|letter)\b", text
        ):
            add(
                {
                    "type": "page_size",
                    "target": "document",
                    "value": page_size.group(1).upper(),
                    "mandatory": True,
                    "source_page": page,
                    "source_section": "Page Setup",
                    "evidence": page_size.group(0)[:500],
                }
            )
        # margins, supports "Left: 1.5 in" and "Right, Top, Bottom: 1.0 in"
        for ln in lines:
            ml = re.search(r"(?i)\bleft\s*:\s*(\d+(?:\.\d+)?)\s*(in(?:ch(?:es)?)?|mm)\b", ln)
            if ml:
                add(
                    {
                        "type": "margin_left_mm",
                        "target": "document",
                        "value": mm(ml.group(1), ml.group(2)),
                        "mandatory": True,
                        "source_page": page,
                        "source_section": "Margins",
                        "evidence": ln[:500],
                    }
                )
            multi = re.search(
                r"(?i)\b(right|top|bottom)(?:\s*,\s*(right|top|bottom))*[^:]*:\s*(\d+(?:\.\d+)?)\s*(in(?:ch(?:es)?)?|mm)\b",
                ln,
            )
            if multi:
                value = mm(multi.group(3), multi.group(4))
                names = [
                    x for x in re.findall(r"(?i)\b(left|right|top|bottom)\b", ln.split(":", 1)[0])
                ]
                for side in names:
                    add(
                        {
                            "type": f"margin_{side.lower()}_mm",
                            "target": "document",
                            "value": value,
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Margins",
                            "evidence": ln[:500],
                        }
                    )
            for side in ["left", "right", "top", "bottom"]:
                m = re.search(
                    rf"(?i)\b{side}\s+margin\b[^.;]{{0,50}}?(\d+(?:\.\d+)?)\s*(in(?:ch(?:es)?)?|mm)\b",
                    ln,
                )
                if m:
                    add(
                        {
                            "type": f"margin_{side}_mm",
                            "target": "document",
                            "value": mm(m.group(1), m.group(2)),
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Margins",
                            "evidence": ln[:500],
                        }
                    )
        # typography bullets
        for ln in lines:
            m = re.search(
                r"(?i)\b(chapter\s+title|heading\s*1|heading\s*2|body\s+text)(?:\s*\([^)]*\))?\s*:\s*(.+)$",
                ln,
            )
            if not m:
                continue
            label = m.group(1).strip()
            spec = m.group(2).strip()
            low = spec.lower()
            target = {
                "chapter title": "Chapter Title",
                "heading 1": "Heading 1",
                "heading 2": "Heading 2",
                "body text": "body_text",
            }[label.lower()]
            size = re.search(r"(\d+(?:\.\d+)?)\s*(?:pt|point)", spec, re.I)
            font = re.search(r"(?i)\b(Times\s+New\s+Roman|Arial|Calibri|Cambria)\b", spec)
            if label.lower() == "body text":
                if size:
                    add(
                        {
                            "type": "body_font_size_pt",
                            "target": "body_text",
                            "value": (
                                float(size.group(1)) if "." in size.group(1) else int(size.group(1))
                            ),
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
                if font:
                    add(
                        {
                            "type": "body_font",
                            "target": "body_text",
                            "value": clean(font.group(1)),
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
                if "justified" in low or "justify" in low:
                    add(
                        {
                            "type": "body_alignment",
                            "target": "body_text",
                            "value": "justified",
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
                if "regular" in low:
                    add(
                        {
                            "type": "body_regular_required",
                            "target": "body_text",
                            "value": True,
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
                ls = re.search(r"(\d(?:\.\d+)?)\s*line\s*spacing", spec, re.I)
                if ls:
                    add(
                        {
                            "type": "line_spacing",
                            "target": "body_text",
                            "value": float(ls.group(1)),
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
            else:
                if size:
                    add(
                        {
                            "type": "heading_font_size_pt",
                            "target": target,
                            "value": (
                                float(size.group(1)) if "." in size.group(1) else int(size.group(1))
                            ),
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
                if "bold" in low:
                    add(
                        {
                            "type": "heading_bold_required",
                            "target": target,
                            "value": True,
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
                if "center" in low:
                    add(
                        {
                            "type": "heading_alignment",
                            "target": target,
                            "value": "center",
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
                elif re.search(r"\bleft\b", low):
                    add(
                        {
                            "type": "heading_alignment",
                            "target": target,
                            "value": "left",
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
                if "all caps" in low:
                    add(
                        {
                            "type": "heading_case",
                            "target": target,
                            "value": "ALL CAPS",
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
                elif "title case" in low:
                    add(
                        {
                            "type": "heading_case",
                            "target": target,
                            "value": "Title Case",
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Font Settings",
                            "evidence": ln[:500],
                        }
                    )
        # abstract word range and content / exclusions
        if re.search(r"(?i)\babstract\b", text):
            m = re.search(
                r"(?i)abstract.{0,500}?(?:between\s+)?(\d+)\s*(?:[\u2013\u2014\u2212-]|to|and)\s*(\d+)\s+words?\b",
                text,
                re.S,
            )
            if m:
                add(
                    {
                        "type": "section_min_words",
                        "target": "Abstract",
                        "value": int(m.group(1)),
                        "mandatory": True,
                        "source_page": page,
                        "source_section": "Abstract",
                        "evidence": m.group(0)[:500],
                    }
                )
                add(
                    {
                        "type": "section_max_words",
                        "target": "Abstract",
                        "value": int(m.group(2)),
                        "mandatory": True,
                        "source_page": page,
                        "source_section": "Abstract",
                        "evidence": m.group(0)[:500],
                    }
                )
            for phrase in [
                "background and motivation",
                "core problem statement",
                "methodology used",
                "key experimental results",
                "major conclusions",
            ]:
                if phrase in text.lower():
                    semantics.append(
                        {
                            "requirement": f"Abstract must include {phrase}.",
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Abstract",
                        }
                    )
            for elem in ["figures", "tables", "citations"]:
                if re.search(rf"(?i)do\s+not\s+include[^.]*\b{elem}\b", text):
                    add(
                        {
                            "type": "section_forbidden_element",
                            "target": "Abstract",
                            "value": elem,
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "Abstract",
                            "evidence": f"Do not include {elem} in the abstract.",
                        }
                    )
        # explicit template headings imply required document structure
        for ln in lines:
            if re.fullmatch(r"(?i)(ABSTRACT|ACKNOWLEDGMENTS?|TABLE OF CONTENTS|REFERENCES)", ln):
                heading_names.add(ln.title())
            if re.match(r"(?i)^CHAPTER\s+\d+\s*:\s*.+", ln):
                heading_names.add(re.sub(r"(?i)^CHAPTER\s+\d+\s*:\s*", "", ln).strip().title())
        # figure/table caption placement instructions
        if re.search(r"(?i)(figure|image|diagram).{0,100}caption.{0,100}(below|under)", text):
            add(
                {
                    "type": "figure_caption_position",
                    "target": "Figure captions",
                    "value": "below",
                    "mandatory": True,
                    "source_page": page,
                    "source_section": "Figures",
                    "evidence": "Figure/image caption must be below the figure.",
                }
            )
        if re.search(r"(?i)table.{0,100}caption.{0,100}(above|over|top)", text):
            add(
                {
                    "type": "table_caption_position",
                    "target": "Table captions",
                    "value": "above",
                    "mandatory": True,
                    "source_page": page,
                    "source_section": "Tables",
                    "evidence": "Table caption must be above the table.",
                }
            )
        # semantic instructional statements
        semantic_patterns = [
            (
                "methodology",
                r"(?i)methodology[^.]{0,220}(?:describe|explain|include)[^.]+",
            ),
            (
                "literature review",
                r"(?i)(?:literature review|related works)[^.]{0,220}(?:review|discuss|highlight)[^.]+",
            ),
            ("research gap", r"(?i)research gap[^.]{0,220}(?:explain|summarize)[^.]+"),
            (
                "discussion",
                r"(?i)discuss[^.]{0,220}(?:implications|findings|results)[^.]+",
            ),
            (
                "conclusion",
                r"(?i)conclusion[^.]{0,220}(?:summarize|contributions)[^.]+",
            ),
        ]
        for _, pat in semantic_patterns:
            for m in re.finditer(pat, text):
                req = clean(m.group(0))[:900]
                if req and not any(x.get("requirement") == req for x in semantics):
                    semantics.append(
                        {
                            "requirement": req,
                            "mandatory": True,
                            "source_page": page,
                            "source_section": "",
                        }
                    )
    for sec in sorted(heading_names):
        add(
            {
                "type": "required_section",
                "target": sec,
                "value": True,
                "mandatory": True,
                "source_page": 1,
                "source_section": "Template Structure",
                "evidence": f"The approved template contains a required {sec} section.",
            }
        )
    return {
        "deterministic_rules": rules,
        "semantic_requirements": merge_semantic_duplicates(semantics),
    }
