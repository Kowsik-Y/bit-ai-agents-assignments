# Assignment 1: Intelligent Student Support Agent

Bannari Amman Institute of Technology (BIT), Sathyamangalam | Batch 1

| | |
|---|---|
| Release | Announced by your mentor |
| Submission | 3 days after release, 9:30 PM (proposed) |
| Level | Medium to hard |
| Expected effort | 2 to 3 days (about 14 to 20 focused hours for the core) |
| Focus | Prompting, RAG, voice AI, agent design, debugging |

## Your mission

It is two weeks before semester exams. A student has an incomplete lab record,
a fee question and a tight revision schedule, and the answers are scattered
across handbooks, timetables and portals.

You are joining the team that builds the **BIT Student Support Assistant**: a
text and voice agent that answers policy questions with citations, checks the
student's own records, plans next steps, and takes actions only after the
student approves.

The codebase in this folder already runs. It has an agent loop written directly
against the LLM APIs, ten tools, retrieval over campus documents, SQLite
memory, approvals, voice, JSON traces and tests. It also has **four bugs found
in a pilot** and **six features the team still needs**. Your job is to fix and
build them from the specifications in [`specs/`](specs/README.md), and to
explain every change in a live viva.

The whole assignment runs **offline**: no API key or model calls are needed.
The spec tests use a scripted model, and the agent runs on a built-in offline
model for your demos and traces.

The work is split into a **core** of six specs that everyone must finish, and
four **stretch** specs for extra credit. The stretch specs are independent, so
skipping them breaks nothing in the core.

| Spec | Task | Type | Level | Part |
|---|---|---|---|---|
| [SPEC-01](specs/SPEC-01-student-data-isolation.md) | A student can read another student's records | Bug | Medium | Core |
| [SPEC-02](specs/SPEC-02-chunking.md) | Chunking loses and mislabels policy text | Bug | Medium | Core |
| [SPEC-03](specs/SPEC-03-agent-loop.md) | Loop drops tool calls and crashes at the step limit | Bug | Hard | Core |
| [SPEC-04](specs/SPEC-04-approval.md) | Approval is misread and reused | Bug | Hard | Core |
| [SPEC-05](specs/SPEC-05-hybrid-retrieval.md) | Hybrid retrieval and grounded citations | Feature | Hard | Core |
| [SPEC-06](specs/SPEC-06-resilient-tools.md) | Validation, timeouts and retries for tools | Feature | Hard | Core |
| [SPEC-07](specs/SPEC-07-eligibility-workflow.md) | Deterministic exam eligibility workflow | Feature | Medium | Stretch |
| [SPEC-08](specs/SPEC-08-context-window.md) | Context window management | Feature | Hard | Stretch |
| [SPEC-09](specs/SPEC-09-voice-turn.md) | Robust voice turns | Feature | Medium | Stretch |
| [SPEC-10](specs/SPEC-10-routing.md) | Structured routing and escalation to humans | Feature | Medium | Stretch |

All data is mock data. The policy documents are written for this exercise and
are not official BIT rules.

## 1. Set up the project

You need Python 3.11 or newer and Git.

**Get the code**

```bash
git clone https://github.com/Soyamsidh/bit-ai-agents-assignments.git
cd bit-ai-agents-assignments/ai-agents/student-support-agent
```

Then create your own repository (for example, a private repository shared with
your mentor), set it as `origin` and push. Commit to it throughout the
assignment.

**Create a virtual environment and install**

macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Windows (PowerShell):

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

The core project has no runtime dependencies. Optional extras:
`pip install -e ".[voice]"` for Whisper, edge-tts and pyttsx3, and
`pip install -e ".[embeddings]"` for sentence-transformers.

**Configure**

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

Keep `LLM_PROVIDER=offline` in `.env`. The offline model is a keyword-based
stand-in that picks tools and summarises their results. It is enough to run the
agent, test your fixes end to end and record your traces. No API key is needed.
Never commit `.env`.

The Nexus API client (`src/support_agent/llm/nexus_client.py`) is still part of
the code base, and its offline tests must keep passing. Do not add other model
providers.

**Check the starting state**

```bash
pytest tests/test_existing_behavior.py     # 8 tests: all pass
pytest                                     # offline tests; most spec tests fail: that is your work
ruff check .                               # passes
```

**Try it**

```bash
python -m support_agent students
python -m support_agent chat --student BIT2023CS045
python -m support_agent search "hall ticket withheld fee dues"
python -m support_agent voice --student BIT2023CS045 samples/audio/attendance_question.wav
```

In the chat, try: *"When is my first exam?"*, *"I lost my lab record, please
raise a ticket"* and then *"No, don't book it"*. The last one shows a bug.

## 2. How the code is organised

```text
student-support-agent/
├── src/support_agent/
│   ├── agent_loop/     loop.py (the agent), router.py (SPEC-10)
│   ├── llm/            Nexus API client, offline and scripted stand-ins
│   ├── tools/          tool definitions, registry, executor (SPEC-06), fault injection
│   ├── rag/            chunker (SPEC-02), embedder, BM25 and retrievers (SPEC-05)
│   ├── memory/         session, SQLite store, context window (SPEC-08)
│   ├── guardrails/     access (SPEC-01), approval (SPEC-04), grounding (SPEC-05)
│   ├── workflows/      exam eligibility (SPEC-07)
│   ├── voice/          speech to text, text to speech, pipeline (SPEC-09)
│   ├── logs/           JSON execution traces
│   ├── app.py          wiring; cli.py: commands
│   └── messages.py     provider-neutral message types
├── prompts/            versioned prompts (system_v1, router_v1)
├── data/               mock students, timetable and policy documents
├── specs/              the ten task specifications
├── tests/              existing-behaviour tests and one test file per spec
├── docs/               architecture guide and DESIGN template
├── samples/audio/      offline voice inputs
├── logs/               your submitted traces
└── scripts/            check_traces.py (trace checker), submission packaging
```

Read [`docs/architecture.md`](docs/architecture.md) before you start.

## 3. Proposed 2 to 3-day plan

| Day | Work | Checkpoint |
|---|---|---|
| 1 | Set up, `DESIGN.md`, SPEC-01 to SPEC-04 | All four bugs fixed; their tests pass |
| 2 | SPEC-05, SPEC-06, four core traces, README notes | Core tests pass; `check_traces.py` passes |
| 3 (optional) | Stretch specs in any order (SPEC-07, SPEC-10, SPEC-09, SPEC-08), voice trace | Extra credit; submit by the deadline either way |

If you finish the core on Day 2, you may submit then. Day 3 is for stretch work
and buffer.

Run only the core tests while you work on the core:

```bash
pytest tests/test_existing_behavior.py tests/test_nexus_client.py tests/test_trace_checker.py tests/test_spec_01*.py tests/test_spec_02*.py tests/test_spec_03*.py tests/test_spec_04*.py tests/test_spec_05*.py tests/test_spec_06*.py
```

## 4. Rules

- **Specs first.** Plan each spec in `DESIGN.md` (copy
  [`docs/DESIGN_TEMPLATE.md`](docs/DESIGN_TEMPLATE.md)) before you code it.
- **No new model providers.** Run the agent offline. Do not add other model
  clients or call external APIs.
- **No black-box frameworks.** Do not add LangChain, LlamaIndex, CrewAI or
  similar. Keep the loop, retrieval and state management in your own code.
- **Do not weaken the tests.** Do not edit or delete the provided tests. Add
  your own.
- **Keep the public interface.** Keep the names, error codes and statuses the
  specs and tests use.
- **Small commits.** At least one commit per spec, with the spec id in the
  message.
- **Own your code.** You may use an AI assistant to learn, but in the viva
  mentors will break a tool, change a prompt or ask an out-of-scope question,
  and you must explain the trace and fix it **without** an AI assistant.
- **No secrets.** Never commit API keys, `.env`, `memory.db` or virtual environments.

## 5. Deliverables (due 3 days after release, 9:30 PM)

1. **Your repository**, with your commit history.
2. **`DESIGN.md`**, filled in from the template.
3. **Four core traces in `logs/`**, named as in [`logs/README.md`](logs/README.md):
   a cited policy query, a multi-step query, an approval and a simulated
   failure. A voice trace is extra credit with SPEC-09. Record them with
   `LLM_PROVIDER=offline` and check them with `python scripts/check_traces.py`.
4. **`README.md` notes:** add a short "My notes" section at the end of this
   file with sample commands and where your agent still fails.
5. **The submission package:**

   ```bash
   python scripts/package_submission.py <your-roll-number>
   ```

   It also runs the trace checker and records the result in the manifest. Upload `submission/submitted.zip` and
   `submission/submission-manifest.json`.

## 6. Definition of done

- The core tests pass: the existing-behaviour tests, the Nexus client tests
  and the tests for SPEC-01 to SPEC-06 (command in section 3).
- The tests pass for every stretch spec you claim. Unclaimed stretch tests may
  still fail.
- `ruff check .` passes.
- Each completed spec's acceptance criteria are met, including the `DESIGN.md` notes.
- `python scripts/check_traces.py` passes: the four core traces exist and each
  shows its scenario.
- You can explain and debug any part of the flow live.

Formal LLM evaluations are not part of this assignment. Keep your traces clean:
the next module evaluates this system from them.

## My notes

### Completed specs
- **Core (SPEC-01 to SPEC-06):** Implemented and verified with `pytest`, `ruff check .`, and the four core execution traces checked by `scripts/check_traces.py`.
- **Stretch (SPEC-07 to SPEC-10):** Implemented and verified with all automated spec tests (`test_spec_07_eligibility.py`, `test_spec_08_context_window.py`, `test_spec_09_voice.py`, `test_spec_10_routing.py`).

### Sample commands

```bash
python -m support_agent students
python -m support_agent search "hall ticket withheld fee dues"
python -m support_agent chat --student BIT2023CS045
python -m support_agent voice --student BIT2023CS045 samples/audio/attendance_question.wav
SUPPORT_AGENT_FAULTS="check_timetable:unavailable:1" python -m support_agent chat --student BIT2023CS045
python scripts/check_traces.py
```

### Where the agent still fails
- **Real STT/TTS voice trace (`02_voice_query.json`):** Voice pipeline logic and sidecar mode work offline, while live audio STT/TTS (`faster-whisper`, `edge-tts`/`pyttsx3`) requires installing optional `.[voice]` extras.
- **Ambiguous approval idioms:** Because refusal signals take precedence in `parse_decision`, replies like *"no problem, go ahead"* are treated as a denial rather than approval.
- **Offline keyword stand-in limitations:** `OfflineLLM` triggers tools by keyword presence rather than semantic intent and does not generate structured router JSON for `--router` mode.
