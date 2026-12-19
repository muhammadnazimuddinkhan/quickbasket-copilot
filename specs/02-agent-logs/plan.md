# Plan: Support Chat Agent and Logs

- Spec: specs/02-agent-logs/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Feature 2 adds three modules on top of the merged Feature 1 store: `copilot/logs.py` (JSONL event writing, recursive PII masking, secret redaction, truncation, summary), `copilot/agent.py` (five tools plus a `create_agent` agent with policy instructions, conversation memory, tool-error handling and logging middleware) and `copilot/cli.py` (interactive chat plus the `logs` and `logs --last` commands). `copilot/store.py`, `copilot/safety.py` and `copilot/config.py` are reused unchanged; `get_model()` is called only by the CLI, never inside the agent or logging modules. All work is test-driven: offline RED tests first with `tests/fakes.py`, then the minimum implementation, then the full regression suite.

**Dependencies (already installed, do not upgrade):** Python 3.13.5, `langchain` 1.7.0, `langgraph` 1.3.4, `langchain-core` 1.9.5, `langchain-google-genai` 4.6.0, `python-dotenv` 1.2.4, `pytest` 9.2.0. No new packages. No network and no API key are needed for tests.

**Fail-closed refund staging (from the spec):** `issue_refund` is registered with the exact contract but refuses every request in Feature 2 because the genuine staff-approval workflow is Feature 3. It returns a business refusal without calling `store.issue_refund`, so no refund record, refund number or `approval` event is created. Feature 3 replaces the refusal with `HumanInTheLoopMiddleware` plus the store call.

**Tool-error decision (student-approved):** a `wrap_tool_call` middleware catches exceptions, converts them to a safe `ToolMessage`, logs a false `tool_call` and an `error` event, and lets the run continue. The instructions require the model to apologise and offer a ticket; no ticket is created automatically.

**Malformed-line decision (student-approved):** `summarize_logs` skips malformed JSON lines and ignores them for counting; the last-lines view shows a safe unreadable-entry marker and never echoes the raw line.

**Middleware order (documented and tested):** the `middleware` list passed to `create_agent` is ordered outermost first:
1. `InputLoggingMiddleware` — `before_agent` logs exactly one `message_in` for the customer turn.
2. `ToolLoggingMiddleware` — `wrap_tool_call` times the call, logs `tool_call`, catches exceptions into a safe `ToolMessage`, and logs `error` only on exceptions.
3. `OutputLoggingMiddleware` — `after_agent` logs exactly one `message_out` for the final assistant text.

Feature 3 inserts its layers at fixed points: input guard and PII before the model (`before_agent`/`before_model`), leak check and PII output (`after_model`/`after_agent`), human approval before `issue_refund`, and model/tool call limits around the model and tool hooks. The plan keeps these seams explicit so Feature 3 does not need to reorder Feature 2's logging.

**Final-reply extension point:** the CLI buffers the final assistant text and passes it through `_post_run_check(reply) -> str`, which is a pass-through in Feature 2 and the insertion point for the Feature 3 G6/G7 checks. The CLI never streams raw model tokens.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/logs.py` | New | `log_event(path, event, level="INFO", **fields)` and `summarize_logs(path)` plus private helpers for recursive masking, secret redaction, truncation and safe JSONL reading. |
| `copilot/agent.py` | New | `TOOL_NAMES`, the five tool functions, `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")`, the system prompt built from `data/policies.md`, and the three logging/error middleware classes. |
| `copilot/cli.py` | New | `main(argv=None) -> int` with `chat`, `logs` and `logs --last N`. Only the CLI imports `get_model()`; `logs` never builds a model or store. |
| `tests/test_logs.py` | New | Offline tests for L1-L8 and the logging behaviour, using `tmp_path` and `capsys`. |
| `tests/test_agent.py` | New | Offline tests for R24-R29 and the agent-level L3/L5/L6 behaviour, using `tests/fakes.py`, a real `Store(data_dir=..., today="2026-12-21")` and `tmp_path` logs. |
| `tests/fakes.py` | Unchanged unless a test needs a small helper | Existing scripted `FakeChatModel` already supports `bind_tools`, tool calls and `received_messages`. |

No Feature 1 file, supplied data file, `pyproject.toml` or `uv.lock` is changed.

## 3. Data

**JSONL log line shape** (one object per line, UTF-8):

```python
{
    "time": "2026-12-21T14:05:09",
    "level": "INFO",
    "event": "tool_call",
    "thread_id": "3f2a...",
    "tool": "get_order",
    "args": {"order_id": "QB-1005"},
    "ok": True,
    "ms": 12,
}
```

**Event fields (exactly per TECH-REQUIREMENTS section 6):**

| Event | Level | Extra keys |
|---|---|---|
| `message_in` | `INFO` | `text` (masked, max 500), `chars` (original length) |
| `message_out` | `INFO` | `text` (masked, max 500) |
| `tool_call` | `INFO` | `tool`, `args` (masked), `ok`, `ms` |
| `approval` | `INFO` | `tool`, `decision`, `reason` (masked) |
| `guardrail_blocked` | `WARNING` | `rule`, `text` (masked, max 200) |
| `prompt_leak_blocked` | `WARNING` | — |
| `chat_flagged` | `WARNING` | `ticket_id` |
| `error` | `ERROR` | `where`, `error` (masked) |

`thread_id` is added by the agent middleware for every chat-related event and is omitted only for events with no chat.

**Log summary shape** (exactly these keys):

```python
{
    "messages_in": 0,
    "messages_out": 0,
    "tool_calls": 0,
    "tool_errors": 0,
    "blocked": 0,
    "refunds_approved": 0,
    "refunds_rejected": 0,
    "errors": 0,
}
```

**Conversation state:** LangGraph `AgentState` holds the `messages` history. `InMemorySaver` stores it per `{"configurable": {"thread_id": ...}}`. Feature 2 adds no custom state keys. Tickets and refunds stay in the injected `Store`, not in agent state.

## 4. Functions

### `copilot/logs.py`

| Function | Input | Output | Rules |
|---|---|---|---|
| `log_event(path, event, level="INFO", **fields)` | file path, event name, level, any details | the sanitized event dict that was written | L1-L5; creates the parent folder; masks recursively; redacts secrets; masks before truncating; does not mutate the caller's data |
| `summarize_logs(path)` | file path | the eight-key summary dict | L6-L7; missing/empty file returns all zeros; malformed lines and unknown shapes are ignored; `tool_call` without a boolean `ok` is ignored |

Private helpers (typed, not part of the contract):

| Function | Input | Output | Rules |
|---|---|---|---|
| `_mask_value(value)` | any nested value | masked deep copy | L4 recursive masking of strings, keys, dicts and lists |
| `_redact_secrets(value)` | any nested value | copy with credential values replaced by `[REDACTED]` | L4 secret protection |
| `_truncate(text, limit)` | text, limit | first `limit` characters, no ellipsis | L4 boundaries |
| `_read_events(path)` | path | valid event dicts, malformed lines skipped | L7/L8 |

### `copilot/agent.py`

| Function | Input | Output | Rules |
|---|---|---|---|
| `TOOL_NAMES` | — | `["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]` | R24 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | injected chat model, injected store, optional checkpointer, log path | agent from `create_agent` | R24-R29; `checkpointer=None` → `InMemorySaver()`; uses the supplied model/store only |
| `get_order(order_id: str) -> str` | order ID | order JSON text or `"not found"` | R24; calls `store.get_order` |
| `find_products(query: str) -> str` | query | up to five products as JSON text | R24; calls `store.find_products` |
| `check_refund(order_id: str, sku: str, reason: str) -> str` | order ID, SKU, reason | eligibility/amount/message as JSON text | R24; calls `store.check_refund` |
| `issue_refund(order_id: str, sku: str, reason: str) -> str` | order ID, SKU, reason | safe refusal text | R24; fail-closed, no store call |
| `create_ticket(summary: str, category: str, priority: str, order_id: str | None = None) -> str` | ticket fields | ticket number or error as JSON text | R24; calls `store.create_ticket` |

Each tool has a docstring stating what it does, when to use it and what each input means (R24-k). Tool closures receive `store` and `log_path` through `build_agent`; no module-level mutable state is used.

### `copilot/cli.py`

| Function | Input | Output | Rules |
|---|---|---|---|
| `main(argv=None)` | optional argument list | exit code | R27, L8 |
| `_run_chat() -> int` | — | exit code | R27; `get_model()` + `Store()` + `build_agent()`; unique `uuid4` thread per chat; `new`/`exit`/empty input; `KeyboardInterrupt`/`EOFError` handled |
| `_run_logs(last: int | None) -> int` | optional line count | exit code | L8; reads only the log file; no model or store |
| `_post_run_check(reply: str) -> str` | final reply | reply | R27-e pass-through extension point for Feature 3 |

## 5. Screens

The terminal chat prints a short banner, then a prompt. While a run is active it prints lines such as `Using tool: get_order` as tool calls appear. It prints the final reply once, after the run finishes and `_post_run_check` returns. `new` prints a fresh-chat notice; `exit`, EOF and Ctrl+C end cleanly. `logs` prints the eight summary counts; `logs --last N` prints the last N entries as readable `time | level | event | thread_id | details` lines, with a safe marker for malformed lines.

## 6. Test plan

All tests are offline, use `tests/fakes.py`, pass an explicit `Store(data_dir=<repo>/data, today="2026-12-21")`, and use `tmp_path` for log files. Test names carry requirement IDs.

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_l1_a_jsonl_one_object_per_line` | L1-a | `tests/test_logs.py` |
| `test_l1_b_creates_parent_folder` | L1-b | `tests/test_logs.py` |
| `test_l1_c_urdu_utf8_preserved` | L1-c, L4-g | `tests/test_logs.py` |
| `test_l1_d_returns_sanitized_event` | L1-d | `tests/test_logs.py` |
| `test_l2_a_chat_event_required_fields` | L2-a, L2-b | `tests/test_logs.py` |
| `test_l2_c_non_chat_event_may_omit_thread` | L2-c | `tests/test_logs.py` |
| `test_l3_a_message_in_masks_and_counts_chars` | L3-a | `tests/test_logs.py` |
| `test_l3_b_message_out_masks` | L3-b | `tests/test_logs.py` |
| `test_l3_c_tool_call_fields` | L3-c, L5-a | `tests/test_logs.py` |
| `test_l3_d_approval_fields` | L3-d, L6-f | `tests/test_logs.py` |
| `test_l3_e_guardrail_blocked_warning_and_truncation` | L3-e, L4-e | `tests/test_logs.py` |
| `test_l3_f_prompt_leak_blocked_warning` | L3-f | `tests/test_logs.py` |
| `test_l3_g_chat_flagged_ticket` | L3-g | `tests/test_logs.py` |
| `test_l3_h_error_event` | L3-h | `tests/test_logs.py` |
| `test_l4_a_all_pii_labels` | L4-a | `tests/test_logs.py` |
| `test_l4_b_nested_masking_recursive` | L4-b | `tests/test_logs.py` |
| `test_l4_c_secret_redacted` | L4-c | `tests/test_logs.py` |
| `test_l4_d_message_truncation_boundaries` | L4-d, L4-h | `tests/test_logs.py` |
| `test_l4_f_caller_data_unchanged` | L4-f | `tests/test_logs.py` |
| `test_l6_a_to_d_approval_summary_counting` | L6-a, L6-b, L6-c, L6-d | `tests/test_logs.py` |
| `test_l7_a_full_summary_counts` | L7-a | `tests/test_logs.py` |
| `test_l7_b_missing_file_zeros` | L7-b | `tests/test_logs.py` |
| `test_l7_c_empty_file_zeros` | L7-c | `tests/test_logs.py` |
| `test_l7_d_malformed_lines_ignored` | L7-d | `tests/test_logs.py` |
| `test_l7_e_tool_call_without_ok_ignored` | L7-e | `tests/test_logs.py` |
| `test_l7_f_error_counts_incomplete_line` | L7-f | `tests/test_logs.py` |
| `test_l8_a_summary_command_readable_without_model` | L8-a, L8-f | `tests/test_logs.py` |
| `test_l8_b_last_20_of_25` | L8-b | `tests/test_logs.py` |
| `test_l8_c_last_20_boundaries` | L8-c | `tests/test_logs.py` |
| `test_l8_d_missing_or_empty_log_safe` | L8-d | `tests/test_logs.py` |
| `test_l8_e_malformed_line_safe_marker` | L8-e | `tests/test_logs.py` |
| `test_l8_g_last_lines_stay_masked` | L8-g | `tests/test_logs.py` |
| `test_r24_a_exactly_five_tools` | R24-a | `tests/test_agent.py` |
| `test_r24_b_get_order_details` | R24-b | `tests/test_agent.py` |
| `test_r24_c_get_order_not_found` | R24-c | `tests/test_agent.py` |
| `test_r24_d_find_products` | R24-d | `tests/test_agent.py` |
| `test_r24_e_check_refund` | R24-e | `tests/test_agent.py` |
| `test_r24_f_issue_refund_fail_closed` | R24-f, L5-e, L6-e | `tests/test_agent.py` |
| `test_r24_g_issue_refund_ineligible_fail_closed` | R24-g | `tests/test_agent.py` |
| `test_r24_h_create_ticket` | R24-h | `tests/test_agent.py` |
| `test_r24_i_ticket_summary_bounds` | R24-i | `tests/test_agent.py` |
| `test_r24_j_ticket_validation_refusals` | R24-j, L5-d | `tests/test_agent.py` |
| `test_r24_k_tool_descriptions` | R24-k | `tests/test_agent.py` |
| `test_r24_l_cancel_uses_ticket_instruction` | R24-l | `tests/test_agent.py` |
| `test_r25_a_to_j_policy_and_behaviour_instructions` | R25-a to R25-j | `tests/test_agent.py` |
| `test_r26_a_same_thread_memory` | R26-a | `tests/test_agent.py` |
| `test_r26_b_thread_isolation` | R26-b | `tests/test_agent.py` |
| `test_r26_d_two_instances_isolated` | R26-d | `tests/test_agent.py` |
| `test_r26_e_caller_checkpointer_used` | R26-e | `tests/test_agent.py` |
| `test_r27_a_to_i_cli_chat_behaviour` | R27-a to R27-i | `tests/test_agent.py` |
| `test_r28_a_to_e_tool_exception_graceful_and_logged` | R28-a to R28-e | `tests/test_agent.py` |
| `test_r28_f_readonly_empty_is_success` | R28-f, L5-b, L5-c | `tests/test_agent.py` |
| `test_r28_g_business_refusal_false_no_error` | R28-g, L5-d, L5-e | `tests/test_agent.py` |
| `test_r29_a_to_e_model_injection_and_no_hardcoding` | R29-a to R29-e | `tests/test_agent.py` |
| `test_l3_i_one_message_in_and_out_per_turn` | L3-i | `tests/test_agent.py` |
| `test_l5_h_one_tool_call_event_per_invocation` | L5-h | `tests/test_agent.py` |
| `test_l5_g_tool_exception_error_event` | L5-g | `tests/test_agent.py` |

**Minimum count:** the agent and logging suites together contain well over the required eight combined tests.

## 7. Risks

- **Middleware order drift:** wrong ordering could double-log messages or miss tool exceptions. Mitigation: fixed order above, a dedicated L3-i/L5-h test for exactly one event per turn/call, and a plan-level record of the order.
- **LangChain API drift:** `create_agent`, middleware hooks and `InMemorySaver` must match the installed 1.7.0 / 1.3.4 APIs. Mitigation: use the documented `langchain.agents` and `langchain.agents.middleware` hooks, no legacy `AgentExecutor`/`initialize_agent`/`LLMChain`.
- **PII or secrets leaking through nested fields or error text:** mitigation: recursive masking, key-based secret redaction, and L4-b/L4-c/L4-f tests plus an error-text test.
- **Masking vs truncation order:** truncating before masking could split a phone/CNIC and leak digits. Mitigation: mask first, then truncate; L4-h boundary tests.
- **Fake model not exercising real tool calls:** mitigation: script `AIMessage(tool_calls=[...])` responses and assert `received_messages` for memory/isolation; keep `bind_tools` support.
- **Thread leakage:** reusing a checkpointer incorrectly or forgetting `thread_id` could mix chats. Mitigation: one `uuid4` thread per chat, same `thread_id` for follow-ups, R26-b/R26-e tests.
- **Fail-closed refund accidentally paying:** mitigation: `issue_refund` never calls `store.issue_refund` in Feature 2; R24-f/R24-g assert unchanged refund list and number, and L6-e asserts no `approval` event.
- **CLI logs accidentally building a model:** mitigation: `logs` path reads only the file; L8-f test runs with no API key and asserts no model/store construction.
- **Malformed log lines crashing or leaking:** mitigation: safe JSON parsing, skipped lines, safe marker in the last-lines view; L7-d/L8-e tests.
- **Buffered output regression:** streaming raw tokens would violate R27. Mitigation: CLI captures the final text and prints once; `_post_run_check` extension point; R27-c/R27-d tests.
- **Data/config modification:** mitigation: read `data/policies.md` only, never write supplied data, and run the full regression suite after each task.
- **Type-hint/style drift:** AGENTS.md requires type hints and small functions. Mitigation: annotate every function and review before each commit.
