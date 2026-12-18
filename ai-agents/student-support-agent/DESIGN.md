# Design: <your name or team name>

Copy this file to `DESIGN.md` in the project folder and keep it to about two
pages. Write the plan for each spec **before** you code it, then update it with
what you actually did.

## 1. System overview

A diagram of the flow as you built it (Mermaid or an image), plus two or three
sentences on anything you changed from `docs/architecture.md`.

## 2. Prompts

- Prompt versions you created and why (for example, `system_v2`: what changed).
- One example where the prompt alone was not enough and you enforced a rule in code.

## 3. Retrieval

- Chunk size and overlap, and why they suit these documents: We keep `max_chars = 500` and `overlap = 80`. The four policy documents are concise (1.2 KB to 2.7 KB each), with most numbered sections (`## ...`) falling between 120 and 450 characters. A 500-character limit keeps nearly every section intact as a single self-contained chunk (`:0`), while longer sections split cleanly at sentence boundaries with an 80-character (~1 sentence) overlap so cross-sentence rules remain searchable without diluting cosine or BM25 scores.
- `alpha` and `min_score`, with three matching and two non-matching queries and their scores: We use `alpha = 0.5`, `bm25_scale = 4.0`, and `min_score = 0.15` (and switched the default `SUPPORT_AGENT_RETRIEVER` in `config.py` to `hybrid`). Equal weighting (`alpha = 0.5`) balances semantic overlap from `HashingEmbedder` with exact lexical matching from Okapi BM25 (critical for form IDs like `Form AC-7`). A `min_score = 0.15` threshold cleanly separates relevant policy passages from off-topic queries:
  - Matching: `"minimum attendance requirement"` -> `academic_regulations#2-attendance-requirements:0` (`0.3716`)
  - Matching: `"Form AC-7"` -> `academic_regulations#3-condonation-of-attendance:0` (`0.3056`)
  - Matching: `"hall ticket withheld fee dues"` -> `fee_policy#5-hall-ticket-withholding:0` (`0.6580`)
  - Non-matching: `"best biryani near Coimbatore bus stand"` -> top raw score `0.0241` (dropped, returns `[]`)
  - Non-matching: `"quantum physics textbook price"` -> top raw score `0.0303` (dropped, returns `[]`)

## 4. Per-spec plan

For each core spec, and each stretch spec you attempt, three to five lines:

| Spec | Cause (bugs) or approach (features) | Files changed | Edge cases handled |
|---|---|---|---|
| SPEC-01 | `resolve_student_id` trusted any `student_id` argument without checking against `ctx.student_id`, and `MemoryStore.recent_tickets` omitted `WHERE student_id = ?`. Enforce `req == ctx.student_id` in code (raising `AccessDenied` and logging a `guardrail` trace event) and filter `recent_tickets` by `student_id`. | `guardrails/access.py`, `memory/store.py` | Missing, empty/whitespace, and mixed-case own `student_id` allowed; another student's ID (including in `check_exam_eligibility`) blocked without leaking fields into result, history, or trace. |
| SPEC-02 | Heading changes didn't flush the previous buffer (mislabeling chunks with the next heading), the final buffer was never flushed (losing the last section), and overflow sliced `buffer[-overlap:]` mid-word. Parse `(heading, lines)` sections first, split via `split_sentences` (word-splitting only single sentences > `max_chars`), and pack chunks with whole-sentence overlap inside each section. | `rag/chunker.py` | Empty sections, text under `# Title`, final section flush, single sentence longer than `max_chars`, last sentence longer than `overlap` (zero overlap), and guaranteeing at least one new sentence per chunk. |
| SPEC-03 | `run_turn` only executed `response.tool_calls[0]` and tagged the tool message with `tool_calls[-1].id`, dropping calls and breaking Chat Completions history pairing; exhausting `max_steps` raised `RuntimeError`. Iterate all `response.tool_calls` in order using each call's own `call.id`, emit `SKIPPED_AWAITING_APPROVAL` tool messages for calls after an approval-gated call, and return `STEP_LIMIT_REPLY` with status `step_limit`. | `agent_loop/loop.py` | Multi-tool step with approval in the middle, unknown tool via executor (`UNKNOWN_TOOL`), and hitting `max_steps` cleanly recording assistant reply and `step_limit` trace status. |
| SPEC-04 | `parse_decision` used substring matching (`"ok"` in `"book"`) and checked approve before deny; `ApprovalGate` stored tool names globally across turns and sessions; `AgentResult.pending_action` aliased `session.pending_action`; and `unclear_replies` was never incremented. Switch to word-boundary regexes checking deny first, enforce per-action single approval without tool-level caching, deep-copy `PendingAction`, and cancel with `NO_CONFIRMATION` on the 3rd unclear reply. | `guardrails/approval.py`, `agent_loop/loop.py` | Word substrings (`book`, `yesterday`, `know`), mixed signals (`yes... actually no`), tampering with `AgentResult.pending_action`, cross-session isolation, and 3 consecutive unclear replies. Approve words: `yes, yeah, yep, ok, okay, sure, confirm, go ahead, proceed, approve, approved`. Deny words: `no, nope, nah, cancel, stop, don't, do not, decline, reject, never mind, nevermind, abort`. Still-ambiguous case: `"no problem"` or `"yes, cancel it later"` where negation or multi-clause phrasing carries opposite intent. |
| SPEC-05 | Implement Okapi BM25 (`BM25Index`), `HybridRetriever` blending `alpha * max(0, cosine) + (1 - alpha) * bm25 / (bm25 + bm25_scale)` with `min_score` cutoff and 1-chunk-per-section deduplication, `verify_citations` grounding check, and switch default retriever to `hybrid`. | `rag/bm25.py`, `rag/retriever.py`, `guardrails/grounding.py`, `agent_loop/loop.py`, `config.py` | Empty queries, zero-IDF/unseen terms, empty corpus, off-topic queries below `min_score`, multiple chunks from same section, and answers with mixed valid/invalid or exclusively fabricated citations. |
| SPEC-06 | `ToolExecutor.execute` ran handlers directly without schema checks, timeouts, retries, or catch-all exception handling. Add pre-call JSON-schema validation (`required`, strict `type` rejecting `bool` for `int`, `enum`, `minimum`, `maximum`), `ThreadPoolExecutor` timeout with non-blocking shutdown (`ToolTimeout`), bounded retries with backoff + `retry` events ending in `TOOL_UNAVAILABLE` + `fallback`, and `INTERNAL_ERROR` isolation for unexpected exceptions. | `tools/executor.py` | `True` rejected as integer, missing required args, permanent `ToolError`s not retried, `max_retries` backoff indexing clamped to last value, and `Exception` messages scrubbed from `ToolResult`. |
| SPEC-07 | | | |
| SPEC-08 | | | |
| SPEC-09 | | | |
| SPEC-10 | | | |

## 5. Voice flow

Which STT and TTS you used, how you measured confidence, and what happens on errors.

## 6. Failure and approval paths

What the student sees when a tool fails, when they decline an action, and when their reply is unclear:
- **Tool failure:** After retries are exhausted (`TOOL_UNAVAILABLE`), the executor returns a structured error with a `fallback` message telling the student the system is unavailable and what next step to take (for example, checking again later or contacting the department/Accounts Office), so the conversation never crashes.
- **Declined action:** The pending action is cleared and a `DECLINED_BY_STUDENT` tool error is returned to the model so it acknowledges the cancellation naturally and offers alternatives.
- **Unclear reply:** On the 1st and 2nd unclear replies, the agent re-prompts with `"Please reply yes or no."` without spending an LLM call; on the 3rd unclear reply in a row, it cancels the pending action with `NO_CONFIRMATION` and lets the model continue cleanly.

## 7. Known weaknesses

Where your agent still fails. Be specific; this list is the starting point for
the LLM Evals module.
