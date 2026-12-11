# UniSubmit AI v10.6

Guideline parsing keeps what the model has read when its time budget runs out,
and the budget is a setting (DEF-052). Branch `guideline-parse-budget`, on top
of v10.5. Both services stay compatible with each other's previous version.

## Upgrade steps

- Nothing to run: no migration.
- Optional new settings, with defaults that keep today's behaviour:
  - `UNISUBMIT_GUIDELINE_PARSE_BUDGET_S` (1,500): seconds the model may read
    a guideline. Set it from the measured seconds per page times the pages to
    cover; about 314 s per page for `qwen3:14b` on a 16 GB M1.
  - `GUIDELINE_PARSE_SECONDS` (1,500), on the AI service: the budget for a
    caller that sends none.
- `UNISUBMIT_JOB_TIMEOUT_S` must now exceed both the guideline budget plus
  300 s and `RAG_VALIDATE_TIMEOUT`; the app and worker refuse to start
  otherwise, naming the values. Raise them together.
- `compose.yaml` now passes `UNISUBMIT_GUIDELINE_PARSE_BUDGET_S` and
  `UNISUBMIT_JOB_TIMEOUT_S` to the containers. Before, a job timeout set in
  `.env` never reached them.

## Guideline parsing (DEF-052)

- The model pass checks its deadline between pieces instead of being cancelled
  as a whole. Pieces parsed before the deadline are kept; the rest of the
  guideline gets the text parser's rules. `parser_diagnostics` gains
  `qwen_chunks_skipped`, and `qwen_error` names the page the budget ran out at.
- The worker sends its budget with the request (form field `model_budget_s`)
  and waits the budget plus 300 s, so it no longer gives up just before the
  answer arrives.
- `RAG_VALIDATE_TIMEOUT` is read through the core's settings, under the same
  variable name.
- A re-parse that fails for good keeps the guideline's stored rules, including
  those an admin reviewed. Only a guideline with no rules yet is marked
  "Parsing Failed"; the queue page shows the error.

## Compatibility

- An AI service from v10.5 or earlier ignores `model_budget_s` and keeps its
  1,500 s; the worker waits 1,800 s, so it still receives that answer.
- A v10.5 worker sends no budget; the AI service uses
  `GUIDELINE_PARSE_SECONDS`.
