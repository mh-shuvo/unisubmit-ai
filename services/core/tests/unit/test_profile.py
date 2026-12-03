"""Merging parsed semantic rules (`guidelines/profile.py`).

DEF-044: the web app's copy misread `source_pages` given as a number or a string.
"""

from unisubmit.guidelines.profile import dedupe_semantic_requirements, normalize_profile_severities


def pages(source_pages: object) -> list[int]:
    profile = {"semantic_requirements": [{"requirement": "r", "source_pages": source_pages}]}
    return dedupe_semantic_requirements(profile)["semantic_requirements"][0]["source_pages"]


def test_a_number_is_one_page() -> None:
    assert pages(12) == [12]


def test_a_string_is_one_page_not_one_per_digit() -> None:
    assert pages("12") == [12]


def test_duplicates_on_two_pages_merge_and_cite_both() -> None:
    profile = {
        "semantic_requirements": [
            {"requirement": "The abstract must be one page", "source_pages": [1]},
            {"requirement": "The abstract shall be one page.", "source_page": 2},
        ]
    }

    merged = dedupe_semantic_requirements(profile)["semantic_requirements"]

    assert [(r["source_pages"], r["merged_duplicate_count"]) for r in merged] == [([1, 2], 1)]


def final_severity(rule: dict[str, object]) -> object:
    profile = normalize_profile_severities({"deterministic_rules": [rule]})
    return profile["deterministic_rules"][0]["final_severity"]


def test_if_applicable_section_is_required_only_if_needed() -> None:
    rule = {"type": "required_section", "target": "Appendices", "evidence": "Appendices (if any)"}
    assert final_severity(rule) == "Mandatory if applicable"


def test_another_sections_qualifier_does_not_make_a_section_conditional() -> None:
    evidence = "Title page, Abstract, Appendices (if applicable)"
    rule = {"type": "required_section", "target": "Abstract", "evidence": evidence}
    assert final_severity(rule) == "Mandatory"


def test_parser_flag_makes_a_section_conditional() -> None:
    rule = {"type": "required_section", "target": "Glossary", "conditional": True}
    assert final_severity(rule) == "Mandatory if applicable"


def test_admin_choice_is_kept_for_an_if_applicable_section() -> None:
    rule = {
        "type": "required_section",
        "target": "Appendices",
        "evidence": "Appendices (if applicable)",
        "suggested_severity": "Mandatory",
        "final_severity": "Ignore",
    }
    assert final_severity(rule) == "Ignore"


def test_only_a_section_can_be_required_only_if_needed() -> None:
    rule = {"type": "body_font", "value": "Times", "final_severity": "Mandatory if applicable"}
    assert final_severity(rule) == "Mandatory"
