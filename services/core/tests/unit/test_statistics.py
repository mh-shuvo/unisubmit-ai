"""Validation statistics (`validation/semantic.py`)."""

from unisubmit.validation.semantic import profile_rule_stats


def test_not_applicable_rows_are_counted_but_left_out_of_the_compliance_rate() -> None:
    rows = [
        {"category": "Formatting Compliance", "status": "PASS"},
        {"category": "Formatting Compliance", "status": "NOT APPLICABLE"},
    ]
    stats = profile_rule_stats({}, rows, [])
    assert (stats["compliance_rate"], stats["not_applicable"]) == (100.0, 1)
