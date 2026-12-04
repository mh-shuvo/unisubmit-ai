"""Shared text helpers (`unisubmit_contracts.text`)."""

from unisubmit_contracts import cited_pages, merge_semantic_duplicates, semantic_norm


def test_modal_wording_does_not_make_a_new_rule() -> None:
    assert semantic_norm("The abstract shall be one page.") == semantic_norm(
        "The abstract must be one page"
    )


def test_a_string_page_is_one_page_not_one_per_digit() -> None:
    assert cited_pages({"source_pages": "12"}) == {12}


def test_duplicates_merge_into_one_rule_citing_both_pages() -> None:
    rules = [
        {"requirement": "The abstract must be one page", "source_page": 1, "evidence": "a"},
        {"requirement": "The abstract shall be one page.", "source_page": 2, "evidence": "b"},
    ]
    [merged] = merge_semantic_duplicates(rules)
    assert (merged["source_pages"], merged["evidence"], merged["merged_duplicate_count"]) == (
        [1, 2],
        "a | b",
        1,
    )


def test_entries_without_requirement_text_are_dropped() -> None:
    assert merge_semantic_duplicates([{"requirement": " "}, "not a rule"]) == []
