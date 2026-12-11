import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import fitz
import httpx

from unisubmit_ai import config
from unisubmit_ai import main as service
from unisubmit_ai.guideline import fallback, parse, rules
from unisubmit_ai.llm import ollama


class GuidelineFixTests(unittest.TestCase):
    def result(self, page=1):
        return json.dumps(
            {
                "deterministic_rules": [
                    dict(
                        type="section_max_words",
                        target="Abstract",
                        value=300,
                        mandatory=True,
                        source_page=999,
                    )
                ],
                "semantic_requirements": [
                    dict(requirement="Explain the background.", source_section="Abstract")
                ],
            }
        )

    def test_long_document_not_truncated_and_page_provenance(self):
        pages = [dict(page=i, text=("guideline content " * 210)) for i in range(1, 23)]
        with patch.object(ollama, "call_ollama", new=AsyncMock(return_value=self.result())) as llm:
            result, diag = asyncio.run(
                parse.parse_guideline_chunks(pages, "qwen", "$guideline_text")
            )
        self.assertEqual(diag["total"], diag["succeeded"])
        self.assertGreater(diag["total"], 22)
        self.assertTrue(any("[GUIDELINE PAGE 22]" in call.args[1] for call in llm.call_args_list))
        self.assertNotIn(999, result["semantic_requirements"][0]["source_pages"])
        self.assertIn(22, result["semantic_requirements"][0]["source_pages"])

    def test_truncated_response_splits_source(self):
        with patch.object(
            ollama,
            "call_ollama",
            new=AsyncMock(
                side_effect=[
                    ollama.IncompleteOllamaResponse("length"),
                    self.result(),
                    self.result(),
                ]
            ),
        ) as llm:
            result, diag = asyncio.run(
                parse.parse_guideline_chunks(
                    [dict(page=3, text="text " * 250)], "qwen", "$guideline_text"
                )
            )
        self.assertEqual(llm.await_count, 3)
        self.assertEqual(diag["succeeded"], 1)
        self.assertEqual(result["deterministic_rules"][0]["source_page"], 3)

    def test_malformed_schema_gets_repaired(self):
        with patch.object(
            ollama,
            "call_ollama",
            new=AsyncMock(side_effect=['{"deterministic_rules":{}}', self.result()]),
        ) as llm:
            result, diag = asyncio.run(
                parse.parse_guideline_chunks(
                    [dict(page=1, text="short text")], "qwen", "$guideline_text"
                )
            )
        self.assertEqual(llm.await_count, 2)
        self.assertEqual(diag["succeeded"], 1)

    def test_partial_success_retained_and_reported(self):
        with patch.object(
            ollama,
            "call_ollama",
            new=AsyncMock(side_effect=[self.result(), RuntimeError("Ollama offline")]),
        ):
            result, diag = asyncio.run(
                parse.parse_guideline_chunks(
                    [dict(page=1, text="first page"), dict(page=2, text="second page")],
                    "qwen",
                    "$guideline_text",
                )
            )
        self.assertEqual(diag["succeeded"], 1)
        self.assertEqual(diag["total"], 2)
        self.assertIn("Page 2", diag["errors"][0])
        self.assertTrue(result["deterministic_rules"])

    def test_abstract_word_range_fallback(self):
        for text in [
            "Abstract\nWrite between 250 and 300 words.",
            "ABSTRACT\nLength: 250—300 words.",
            "Abstract: 250 to 300 words.",
        ]:
            rules = fallback.standard_text_rule_fallback([dict(page=2, text=text)])[
                "deterministic_rules"
            ]
            self.assertEqual(
                {r["type"]: r["value"] for r in rules if r["type"].startswith("section_")},
                {"section_min_words": 250, "section_max_words": 300},
            )

    def test_if_applicable_flag_survives_normalisation(self):
        rule = dict(type="required_section", target="Appendices", value=True, conditional=True)
        profile = rules.normalize_rule_profile({"deterministic_rules": [rule]})
        self.assertIs(profile["deterministic_rules"][0]["conditional"], True)

    def test_ollama_request_budget_and_truncation(self):
        captured = []

        def handle(request):
            captured.append(json.loads(request.content))
            return httpx.Response(
                200, json={"response": self.result(), "done": True, "done_reason": "length"}
            )

        original = httpx.AsyncClient
        with (
            patch.object(
                httpx,
                "AsyncClient",
                side_effect=lambda **kw: original(transport=httpx.MockTransport(handle), **kw),
            ),
            self.assertRaises(ollama.IncompleteOllamaResponse),
        ):
            asyncio.run(ollama.call_ollama("qwen", "prompt", json_mode=True))
        self.assertFalse(captured[0]["think"])
        self.assertGreaterEqual(captured[0]["options"]["num_ctx"], 8192)
        self.assertGreaterEqual(captured[0]["options"]["num_predict"], 4096)

    def test_pdf_endpoint_diagnostics(self):
        doc = fitz.open()
        doc.new_page().insert_text((72, 72), "Abstract: 250 to 300 words.")
        pdf = doc.tobytes()
        doc.close()

        async def send():
            # The service requires its shared token (DEF-029).
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=service.app),
                base_url="http://test",
                headers={"Authorization": "Bearer " + "k" * 40},
            ) as c:
                return await c.post(
                    "/guideline/profile",
                    data=dict(
                        department="CSE",
                        program="BSc",
                        submission_type="Thesis",
                        template_version="1",
                    ),
                    files={"pdf": ("guideline.pdf", pdf, "application/pdf")},
                )

        with (
            patch.object(ollama, "call_ollama", new=AsyncMock(return_value=self.result())),
            patch.object(config, "AI_SERVICE_TOKEN", "k" * 40),
        ):
            response = asyncio.run(send())
        self.assertEqual(response.status_code, 200, response.text)
        diag = response.json()["profile"]["parser_diagnostics"]
        self.assertTrue(diag["qwen_json_parsed"])
        self.assertEqual(diag["qwen_chunks_succeeded"], 1)
        self.assertTrue(diag["coverage_ok"])


class ModelBudgetTests(unittest.TestCase):
    """The model's time budget keeps the pages it finished; the rest falls back."""

    def setUp(self):
        self.rule = GuidelineFixTests().result()

    async def answer(self, model, prompt, json_mode=False):
        if "[GUIDELINE PAGE 2]" in prompt:
            await asyncio.sleep(10)  # a page the model is still writing when time runs out
        return self.rule

    def test_pieces_parsed_before_the_budget_are_kept(self):
        pages = [dict(page=n, text=f"page {n} rules") for n in (1, 2, 3)]
        with patch.object(ollama, "call_ollama", new=self.answer):
            result, diag = asyncio.run(
                parse.parse_guideline_chunks(pages, "qwen", "$guideline_text", budget_s=0.3)
            )
        self.assertEqual(
            (
                diag["succeeded"],
                diag["skipped"],
                [r["source_page"] for r in result["deterministic_rules"]],
            ),
            (1, 2, [1]),
        )

    def test_the_callers_budget_reaches_the_model_pass(self):
        doc = fitz.open()
        for text in ("Abstract: 250 to 300 words.", "Margins: 25 mm on every side."):
            doc.new_page().insert_text((72, 72), text)
        pdf = doc.tobytes()
        doc.close()

        async def send():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=service.app),
                base_url="http://test",
                headers={"Authorization": "Bearer " + "k" * 40},
            ) as c:
                return await c.post(
                    "/v1/guideline/profile",
                    data=dict(
                        department="CSE",
                        program="BSc",
                        submission_type="Thesis",
                        template_version="1",
                        model_budget_s="0.3",
                    ),
                    files={"pdf": ("guideline.pdf", pdf, "application/pdf")},
                )

        with (
            patch.object(ollama, "call_ollama", new=self.answer),
            patch.object(config, "AI_SERVICE_TOKEN", "k" * 40),
        ):
            diag = asyncio.run(send()).json()["profile"]["parser_diagnostics"]
        self.assertEqual((diag["qwen_chunks_succeeded"], diag["qwen_chunks_skipped"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
