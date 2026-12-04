"""Contract models (`unisubmit_contracts.validation`, `.profile`)."""

from unisubmit_contracts import GuidelineProfileResponse, ValidateRequest, ValidateResponse


def test_unknown_fields_survive_a_round_trip() -> None:
    sent = {"department": "d", "program": "p", "submission_type": "t", "template_version": "1"}
    request = ValidateRequest.model_validate({**sent, "student_text": "x", "added_later": 1})
    assert request.model_dump()["added_later"] == 1


def test_a_response_without_newer_fields_still_parses() -> None:
    response = ValidateResponse.model_validate({"status": "success", "response": "## OK"})
    assert (response.semantic_results, response.semantic_batches_failed) == ([], [])


def test_profile_response_keeps_extra_profile_keys() -> None:
    body = {"status": "success", "profile": {"cover_page": {"detected": False}, "model": "m"}}
    parsed = GuidelineProfileResponse.model_validate(body)
    assert parsed.profile.model_dump()["model"] == "m"
