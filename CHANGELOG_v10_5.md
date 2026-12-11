# UniSubmit AI v10.5

Phase 6 of the restructuring plan: the AI service split into modules, a
versioned API and a typed client in the core. Branch `ai-service-restructure`,
on top of Phase 5 and the conditional required sections (pull request #4).
Both services stay compatible with each other's previous version, so they can
be upgraded in either order.

## Upgrade steps

- Nothing to run: no migration, no new setting. Start the AI service as
  before: `uv run uvicorn unisubmit_ai.main:app --host 127.0.0.1 --port 8001`.
- `uv sync` installs the new workspace package `unisubmit-contracts`; both
  Docker images copy it.

## Shared contracts (P6.1)

- `packages/contracts` (`unisubmit_contracts`) holds `ValidateRequest`,
  `ValidateResponse`, `SemanticResult`, `GuidelineProfile` and the semantic
  rule helpers (`semantic_norm`, `cited_pages`, `merge_semantic_duplicates`).
  The core and the AI service each had their own copy of the merge.
- The models keep fields they do not know (`extra="allow"`), so a newer peer's
  data passes through an older one.
- An import contract stops the package importing either service.

## AI service layout (P6.2, P6.3, P6.7)

- `main.py` only builds the app. Routes are in `routers/` (system, rag,
  validation, guideline); `rag/` reads PDFs, chunks, embeds and searches
  Qdrant; `llm/` calls Ollama, repairs JSON and loads prompts; `guideline/`
  parses guidelines (model pass, text fallback, cover page, audits);
  `semantic.py` validates; `config.py`, `auth.py`, `logs.py` and `runtime.py`
  hold settings, the token check, the request-ID logger and the loaded models.
- The Qdrant client and embedding model are created in FastAPI's `lifespan`,
  replacing the deprecated start-up event; start-up still exits when a
  pre-flight check fails.
- PDFs are read from memory in a worker thread: no temporary files, and the
  guideline's page parsing and text fallback no longer run on the event loop
  (the remainder of `DEF-033`).
- The five prompts are text files in `llm/prompts/`, with `$name`
  placeholders. Editing a prompt needs no code change.
- Every endpoint was recorded before and after the split with fake Ollama,
  Qdrant and embedder: identical responses. The semantic prompt is
  byte-identical; the guideline and format prompts lost one final newline.
- The whole AI service is checked by strict mypy. Ruff's legacy exemptions
  shrank from 18 rules on `main.py` to a few per moved legacy module; a new
  import-linter `layers` contract orders the service's modules.

## Versioned API (P6.4)

- Every route is also served under `/v1`; the OpenAPI schema documents only
  `/v1`. The unversioned paths stay as undocumented aliases, so a core from
  before this release keeps working. The plan removes them once every core
  calls `/v1`.
- `/v1/` and `/v1/health` answer without the token, like `/` and `/health`.

## Typed client (P6.5, P6.6)

- `AiServiceClient` in the core calls `/v1` and retries the unversioned path
  when FastAPI answers "Not Found", so a new core works with an older AI
  service. Checked live: the new client against the running v10.4 service
  falls back from `/v1/health` to `/health`.
- The worker sends a `ValidateRequest`. Unset fields are left out of the body,
  because services before P6.1 reject a null model.
- The validation answer stays a plain dict in the core: the worker confines
  the model's rows itself (P4.9) instead of failing a whole run on one
  malformed row.
- `rag_validate`, `health`, `index_template`, `parse_guideline_profile` and
  `extract_format_profile` remain as the call sites.
- `tests/contract/` runs the real AI app in-process behind the core's client,
  with only the model and the vector search faked: the request the worker
  builds is accepted and both answers parse as the contract models.

## Behaviour changes

- `/rag/validate` accepts `base_model: null` (the configured model) and keeps
  unknown fields instead of ignoring them.
- A guideline parse that overruns its model budget reports the real budget,
  1500 seconds; the message said 540.
- A failed formatting-context query is logged instead of silently skipped.

## Defects

- `DEF-033`: the last synchronous PDF parsing in an `async` route moved to a
  thread.
- `DEF-044`: the duplicated merge is gone; both services use the contracts
  package.

## Tests

- New: `unit/test_ai_service_client.py`, `contract/test_ai_contract.py`,
  `packages/contracts/tests/`, and `/v1` tests in the AI service's hardening
  suite. The AI tests patch the new modules instead of `main`.
- Result: 275 passed, 1 expected failure (`DEF-021`).

## Not in this phase

- The worker's handlers stay `async`, so the plan's "sync client in the
  worker" was not needed.
- Guideline uploads still send their form fields as a dict.
- The unversioned AI routes remain until a later release.
