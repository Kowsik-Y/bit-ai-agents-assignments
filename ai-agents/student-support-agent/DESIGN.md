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
- `alpha` and `min_score`, with three matching and two non-matching queries and their scores.

## 4. Per-spec plan

For each core spec, and each stretch spec you attempt, three to five lines:

| Spec | Cause (bugs) or approach (features) | Files changed | Edge cases handled |
|---|---|---|---|
| SPEC-01 | `resolve_student_id` trusted any `student_id` argument without checking against `ctx.student_id`, and `MemoryStore.recent_tickets` omitted `WHERE student_id = ?`. Enforce `req == ctx.student_id` in code (raising `AccessDenied` and logging a `guardrail` trace event) and filter `recent_tickets` by `student_id`. | `guardrails/access.py`, `memory/store.py` | Missing, empty/whitespace, and mixed-case own `student_id` allowed; another student's ID (including in `check_exam_eligibility`) blocked without leaking fields into result, history, or trace. |
| SPEC-02 | Heading changes didn't flush the previous buffer (mislabeling chunks with the next heading), the final buffer was never flushed (losing the last section), and overflow sliced `buffer[-overlap:]` mid-word. Parse `(heading, lines)` sections first, split via `split_sentences` (word-splitting only single sentences > `max_chars`), and pack chunks with whole-sentence overlap inside each section. | `rag/chunker.py` | Empty sections, text under `# Title`, final section flush, single sentence longer than `max_chars`, last sentence longer than `overlap` (zero overlap), and guaranteeing at least one new sentence per chunk. |
| SPEC-03 | `run_turn` only executed `response.tool_calls[0]` and tagged the tool message with `tool_calls[-1].id`, dropping calls and breaking Chat Completions history pairing; exhausting `max_steps` raised `RuntimeError`. Iterate all `response.tool_calls` in order using each call's own `call.id`, emit `SKIPPED_AWAITING_APPROVAL` tool messages for calls after an approval-gated call, and return `STEP_LIMIT_REPLY` with status `step_limit`. | `agent_loop/loop.py` | Multi-tool step with approval in the middle, unknown tool via executor (`UNKNOWN_TOOL`), and hitting `max_steps` cleanly recording assistant reply and `step_limit` trace status. |
| SPEC-04 | | | |
| SPEC-05 | | | |
| SPEC-06 | | | |
| SPEC-07 | | | |
| SPEC-08 | | | |
| SPEC-09 | | | |
| SPEC-10 | | | |

## 5. Voice flow

Which STT and TTS you used, how you measured confidence, and what happens on errors.

## 6. Failure and approval paths

What the student sees when a tool fails, when they decline an action, and when
their reply is unclear.

## 7. Known weaknesses

Where your agent still fails. Be specific; this list is the starting point for
the LLM Evals module.
