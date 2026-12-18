# Plan: Store Tools

- Spec: specs/01-store-tools/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Feature 1 is a pure-Python library layer with no AI, CLI, logging or persistence. `copilot/store.py` owns data loading, order lookup, product search, refund validation/issuance, ticket validation/creation and per-instance counters; `copilot/safety.py` owns `mask_pii()` for now. All money and refund rules stay in plain Python inside `store.py`; the model is never created or called, and `check_input()` is deferred to Feature 3. Every function and method, public and private, has type hints.

**Dependencies:** Existing Python 3.13 + `uv` environment with `pytest` installed. New code uses only the standard library (`copy`, `re`, `json`, `pathlib`, `datetime`) plus the existing `copilot.config.store_today`. Read-only input is the existing `data/orders.json` (25 orders) and `data/products.json` (20 products). No packages added, no `.env`/API key needed, no network calls. `config.py`, data files, `tests/test_setup.py` and `tests/fakes.py` stay unchanged.

**Shared refund validation:** One private method `_evaluate_refund(order_id, sku, reason)` is the single source of truth for R7-R13. `check_refund` calls it and translates the decision into the contract response without mutating state; `issue_refund` calls the same evaluator again (R14) and only appends a refund/increments the counter when eligible. No rule logic is duplicated between the two methods.

**Independent state and defensive returns:** All orders, products, tickets, refunds and counters live on the `Store` instance; there is no module-level mutable state. Every returned dictionary/list (including nested `items`, search result dictionaries, ticket/refund lists) is a fresh copy (`copy.deepcopy`) so callers cannot mutate internal store state.

**Unambiguous test naming and focused selection:** All tests in `tests/test_store.py` use fixed-width lowercase requirement tokens in the form `test_rNN_<description>` (for example `test_r01_a_...`, `test_r10_...`, `test_r18_...`), where `NN` is always two digits. Focused `-k` expressions must use the complete zero-padded token with its trailing underscore (`-k "r01_"`, `-k "r01_ or r05_"`, `-k "r10_"`) or explicit pytest node IDs; never use `-k R1` or other unpadded forms because pytest `-k` is substring-based and `R1` also matches R10-R18.

**RED collection and local imports:** `tests/test_store.py` must not import `copilot.safety` or `copilot.store` at module top level. Each test or fixture imports the new module/public function locally inside its function body (for example inside the test after arranging mocks, or in a fixture body with duck-typed/`Any` annotations). A missing module or public function therefore fails only that individual test during execution and never stops pytest from collecting or running unrelated focused tests.

**Existing `store_today()` review:** `store_today()` calls `load_dotenv()` and then returns `os.getenv("STORE_TODAY", "2026-12-21")`. It does not read `GOOGLE_API_KEY`, does not create a model and needs no credentials; with no `.env` file it returns the fallback `"2026-12-21"`. Feature 1 tests do not rely on `.env`: store fixtures pass an explicit `today` date, and the dedicated default-date test `test_r11_default_date_uses_mocked_store_today` explicitly mocks `copilot.config.load_dotenv` (for example `monkeypatch.setattr(copilot.config, "load_dotenv", lambda: None)`) in addition to setting `STORE_TODAY` via `monkeypatch.setenv`, so `.env` is never read. Tests never import/call `get_model()` or `config.main()`.

**TDD workflow (RED-GREEN), with approval at each stage:**
1. Complete and commit `tasks.md` before writing feature code (AGENTS.md order).
2. Write all required failing Feature 1 tests first in `tests/test_store.py`, using local imports inside test/fixture bodies so every test is collected even while the new modules/functions do not exist.
3. Run `uv run pytest tests/test_store.py -q` and confirm all tests are collected and the expected RED failures occur inside test bodies due to missing modules/functions/behaviour; distinguish those from unexpected environment, configuration, import or fixture errors.
4. Commit the RED tests separately before any implementation code.
5. Implement one task at a time, running that task's explicit focused verification command from `tasks.md`.
6. Only tests whose implementation prerequisites exist are required to pass in that task; tests depending on later tasks must remain expected RED until their own tasks and must never be forced green early.
7. After each task, run its focused verification command and commit the completed implementation task individually.
8. After all tasks are complete, run the full suite (`uv run pytest`), perform manual in-process verification, then follow the feature merge workflow; never skip ahead or weaken a test to hide a bug.
9. Wait for explicit approval at each stage; start no further task until the current one is approved.

**Provisional implementation decisions for unresolved spec §7 questions (NOT confirmed client requirements):**
- **Whitespace-only ticket summary:** provisionally follow R15 literally as written, using only the 1-200 character length check (no trim and no extra whitespace-only rejection rule). No test asserts acceptance or rejection of a whitespace-only summary. This is provisional; ask the client to confirm.
- **Order-ID variants beyond the documented examples:** provisionally accept only the documented R1 forms case-insensitively (optional `#` prefix, `QB`, optional single space or dash separator, exactly four digits, whole-string match) and reject other separators/prefixes such as `QB_1001`. No test asserts behaviour for undocumented separators. This is provisional; ask the client to confirm.
- If the client answers either question, update the spec first, then update implementation and tests.

**Verification commands:**
- Focused examples (padded tokens with trailing underscore; unambiguous against substring matching): `uv run pytest tests/test_store.py -q -k "r01_"`, `uv run pytest tests/test_store.py -q -k "r01_ or r05_"`, `uv run pytest tests/test_store.py -q -k "r10_ or r11_ or r12_"`, or an explicit node ID such as `uv run pytest tests/test_store.py::test_r01_a_normalize_lowercase_no_separator -q`. Never use unpadded selectors such as `-k R1`.
- Full suite: `uv run pytest`
- `uv run python -m copilot.config` is not part of Feature 1 verification (it makes a real model call and needs a key).

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/safety.py` | New | Provides `mask_pii(text)` for R5: replaces `[PHONE]` (all four listed formats, spaces/dashes between groups allowed), `[CNIC]`, `[EMAIL]` and `[CARD]` (16 digits, optional groups of four with spaces or dashes); leaves order IDs, prices and other text unchanged. `check_input()` is not added in Feature 1. |
| `copilot/store.py` | New | Provides `normalize_order_id()`, the `Store` class and its public methods: data loading, order lookup with phone masking and note sanitising, product search, shared refund evaluation, refund checking/issuing, ticket validation/creation, ticket/refund listings, per-instance counters and defensive copies of returned data. |
| `tests/test_store.py` | New | Offline pytest tests for all acceptance criteria R1-R18, including boundary cases, rejected operations, PII masking and defensive-copy checks. Uses explicit `data_dir` and `today`; no `.env`, network or model. |

No other files are changed. `copilot/__init__.py` can remain empty.

## 3. Data

At `Store` construction, the instance reads the provided data folder: `orders.json` (25 orders) and `products.json` (20 products). `data/policies.md` is not parsed by Feature 1 (it is policy text for later instructions). Internal data is never returned by reference; returned dictionaries and lists (including nested items) are deep copies.

Example per-instance state (each new `Store` starts empty):

```python
# loaded read-only at Store init
# orders: 25 records from data/orders.json
# products: 20 records from data/products.json

# mutable per-instance state
tickets = []
refunds = []
next_ticket_number = 1
next_refund_number = 1
```

Example returned order (`get_order("QB-1001")`, today 2026-12-21):

```python
{
    "order_id": "QB-1001",
    "customer_name": "Ayesha Siddiqui",
    "phone": "0300-*****67",
    "area": "Gulshan-e-Iqbal",
    "note": "",
    "status": "delivered",
    "placed_on": "2026-12-19",
    "delivered_on": "2026-12-20",
    "items": [
        {"sku": "F-102", "name": "Fresh milk (1 litre)", "category": "fresh",
         "qty": 2, "price": 260, "line_total": 520},
        {"sku": "G-201", "name": "Basmati rice (5 kg)", "category": "grocery",
         "qty": 1, "price": 2350, "line_total": 2350},
    ],
    "delivery_fee": 150,
    "total": 3020,
}
```

Example stored records:

```python
tickets = [{"ticket_id": "T-0001", "summary": "Where is my order?",
            "category": "order_status", "priority": "normal",
            "order_id": "QB-1001"}]
refunds = [{"refund_id": "RF-0001", "order_id": "QB-1001",
            "sku": "F-102", "reason": "damaged", "amount": 520}]
```

Internal shared refund decision returned by `_evaluate_refund` (not part of the public contract):

```python
{"eligible": True, "amount": 520, "message": "...",
 "order_id": "QB-1001", "sku": "F-102", "reason": "damaged"}
```

Rule constants kept in `store.py`: allowed reasons and the exact R10 category matrix; valid categories/priorities (R16); fresh limit 1 day, other limit 7 days (R11); search cap 5 (R6).

## 4. Functions

Public contract interfaces (TECH-REQUIREMENTS.md section 4):

| Function | Input | Output | Rules |
|---|---|---|---|
| `mask_pii(text)` | text | same text with `[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]` replacements | R4, R5 |
| `normalize_order_id(text)` | text | `"QB-1001"` or `None` | R1 |
| `Store(data_dir="data", today=None)` | data folder; date like `"2026-12-21"` (`None` = `store_today()`) | new store with its own empty tickets, refunds and counters | R18, R14, R17 |
| `store.get_order(order_id)` | order ID in any accepted form | dict with `order_id`, `customer_name`, `phone`, `area`, `note`, `status`, `placed_on`, `delivered_on`, `items` (each: `sku`, `name`, `category`, `qty`, `price`, `line_total`), `delivery_fee`, `total`; or `None` | R1-R4 |
| `store.find_products(query)` | text | list (at most 5) of dicts with `sku`, `name`, `category`, `price`, `in_stock`; empty query → `[]` | R6 |
| `store.check_refund(order_id, sku, reason)` | order ID, SKU, reason | `{"eligible": bool, "amount": int, "message": str}`; `amount` 0 when ineligible; no state change | R7-R13 |
| `store.issue_refund(order_id, sku, reason)` | order ID, SKU, reason | `{"ok": True, "refund_id": "RF-0001", "amount": int}` or `{"ok": False, "error": str}`; re-validates all rules; appends refund and increments number only on success | R7-R14 |
| `store.create_ticket(summary, category, priority, order_id=None)` | summary, category, priority, optional order ID | `{"ok": True, "ticket_id": "T-0001"}` or `{"ok": False, "error": str}`; validates R15-R16; optional order must exist; increments number only on success | R15-R17, R18 |
| `store.list_tickets()` | — | list of dicts with `ticket_id`, `summary`, `category`, `priority`, `order_id` | R15, R17, R18 |
| `store.list_refunds()` | — | list of dicts with `refund_id`, `order_id`, `sku`, `reason`, `amount` | R14, R18 |

Internal helpers in `store.py` (not part of the contract; all typed):

| Function | Input | Output | Rules |
|---|---|---|---|
| `_evaluate_refund(order_id, sku, reason)` | order ID, SKU, reason | internal decision dict (`eligible`, `amount`, `message`, canonical `order_id`, `sku`, `reason`) | R7-R13 |
| `_mask_phone(phone)` | raw phone string | `XXXX-*****XX` display mask with exactly five asterisks | R3 |
| `_format_order(order)` | raw order record | public order dict with enriched items, masked phone, sanitised note | R2-R4 |
| `_load_json(path)` | data file path | parsed JSON list | data loading |
| `_normalize_reason(reason)` | raw reason text | reason with lowercase and spaces/dashes → underscores | R9 |

**Contract conformance check:** every name, input and output shape above matches TECH-REQUIREMENTS.md section 4. `mask_pii` lives in `copilot/safety.py`; `normalize_order_id` and `Store` live in `copilot/store.py`. `check_input`, `triage`, `logs`, `agent` and `cli` interfaces are not implemented in Feature 1. No function creates a model, reads API keys or logs personal data.

**Implementation notes:**
- Every function/method has type hints on all parameters and the return type, following AGENTS.md.
- `mask_pii`: apply replacements with digit boundaries to avoid partial matches; handle card formats before phone so a card cannot partially match a phone pattern. Preserve all non-PII text exactly. Accept phone formats `03XX-XXXXXXX`, `03XXXXXXXXX`, `+92 3XX XXXXXXX`, `+923XXXXXXXXX` (spaces or dashes between groups allowed), CNIC `12345-1234567-1`, email `name@example.com`-style addresses, and 16-digit cards with optional four-digit grouping by spaces or dashes.
- `normalize_order_id`: match documented R1 variants case-insensitively, whole-string, and return uppercase canonical `QB-<4 digits>`. Reject invalid, short, empty and extra-text inputs.
- `_mask_phone`: extract digits, return first 4 digits + `-*****` + last 2 digits. Tests verify `0300-1234567` → `0300-*****67`, `0346-1456789` → `0346-*****89`, `0319-1567900` → `0319-*****00`, `0373-1345678` → `0373-*****78`.
- `_evaluate_refund`: normalize order ID → find order → R7 delivered → R8 SKU present case-insensitively → R9 normalise/validate reason → R10 matrix → R13 duplicate refund check for the same canonical order ID and SKU → R11 delivered date present and day count within limit (`0 <= (today - delivered_on).days <= 1` for fresh, `<= 7` otherwise) → R12 amount = qty × price. Returns a descriptive non-empty message. `check_refund` translates this without mutation; `issue_refund` re-runs it and only on eligible records `RF-{n:04d}` and increments the refund counter.
- `_format_order`: build fresh dict and nested items with product name/category lookup and `line_total = qty * price`; apply `_mask_phone` and `mask_pii(note)`. Return deep copy.
- `Store`: per-instance ticket/refund lists and counters starting at 1; ticket IDs `T-{n:04d}`. Rejected attempts never advance counters. Ticket `order_id` is canonical when provided, otherwise `None`. Returned order, product lists and ticket/refund lists are deep copies (`copy.deepcopy`).
- `Store(today=None)` calls `store_today()` once at construction; tests pass explicit `today` for deterministic scenarios. `test_r18_constructor_starts_empty_with_explicit_data_and_today` and `test_r18_empty_state_lists_are_independent_and_defensive` verify constructor/empty-state behavior in task 9; `test_r11_default_date_uses_mocked_store_today` verifies the default-date path through refund eligibility in task 13 (written with the RED suite in task 5).
- Messages/errors are descriptive non-empty strings; tests do not assert exact wording unless the contract requires it (the contract does not fix message text).

## 5. Screens

None in Feature 1. The feature is a library used in-process; the staff terminal chat/CLI (R27) is deferred to Feature 2. No user-visible screen exists yet.

## 6. Test plan

All tests are offline, use `Store(data_dir=<repo>/data, today=...)`, and live in `tests/test_store.py`. Tests import new Feature 1 modules only locally inside test/fixture bodies, never at module top level. Parameterised cases carry their criterion ID as the pytest parameter id. Every R1-R18 criterion is covered, including boundary cases, rejected operations and defensive-copy checks. Test names use fixed-width lowercase `test_rNN_` tokens for unambiguous focused selection.

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_r01_a_normalize_lowercase_no_separator` | R1-a | `tests/test_store.py` |
| `test_r01_b_normalize_space_separator` | R1-b | `tests/test_store.py` |
| `test_r01_c_normalize_hash_prefix` | R1-c | `tests/test_store.py` |
| `test_r01_d_normalize_canonical` | R1-d | `tests/test_store.py` |
| `test_r01_e_normalize_mixed_case` | R1-e | `tests/test_store.py` |
| `test_r01_f_to_i_invalid_order_id_returns_none` | R1-f, R1-g, R1-h, R1-i | `tests/test_store.py` |
| `test_r02_a_full_order_lookup` | R2-a | `tests/test_store.py` |
| `test_r02_b_phone_masked_on_lookup` | R2-b | `tests/test_store.py` |
| `test_r02_c_unknown_order_returns_none` | R2-c | `tests/test_store.py` |
| `test_r02_d_cancelled_order_lookup` | R2-d | `tests/test_store.py` |
| `test_r02_returned_order_is_defensive_copy` | R2 defensive-copy requirement | `tests/test_store.py` |
| `test_r03_a_to_d_phone_masking_examples` | R3-a, R3-b, R3-c, R3-d | `tests/test_store.py` |
| `test_r04_a_to_d_notes_sanitized_on_lookup` | R4-a, R4-b, R4-c, R4-d | `tests/test_store.py` |
| `test_r05_a_to_d_phone_patterns_masked` | R5-a, R5-b, R5-c, R5-d | `tests/test_store.py` |
| `test_r05_e_cnic_masked` | R5-e | `tests/test_store.py` |
| `test_r05_f_email_masked` | R5-f | `tests/test_store.py` |
| `test_r05_g_to_i_card_formats_masked` | R5-g, R5-h, R5-i (space-grouped, dash-grouped, ungrouped) | `tests/test_store.py` |
| `test_r05_j_non_pii_unchanged` | R5-j | `tests/test_store.py` |
| `test_r05_k_mixed_pii_masked` | R5-k | `tests/test_store.py` |
| `test_r06_a_search_by_name` | R6-a | `tests/test_store.py` |
| `test_r06_b_search_by_sku` | R6-b | `tests/test_store.py` |
| `test_r06_c_case_insensitive_search` | R6-c | `tests/test_store.py` |
| `test_r06_d_search_unknown_returns_empty` | R6-d | `tests/test_store.py` |
| `test_r06_e_empty_query_returns_empty` | R6-e | `tests/test_store.py` |
| `test_r06_f_result_cap_exactly_five` | R6-f (`F-` matches six, returns exactly 5) | `tests/test_store.py` |
| `test_r06_returned_search_results_are_defensive_copies` | R6 defensive-copy requirement | `tests/test_store.py` |
| `test_r07_delivered_only_refundable` | R7-a, R7-b, R7-c | `tests/test_store.py` |
| `test_r08_sku_in_order_case_insensitive` | R8-a, R8-b, R8-c | `tests/test_store.py` |
| `test_r09_reason_normalization` | R9-a to R9-f | `tests/test_store.py` |
| `test_r10_reason_category_matrix` | R10-a to R10-x (24 parameterised cases from the brief matrix) | `tests/test_store.py` |
| `test_r11_time_limits` | R11-a to R11-f (day 0, 1, 2, 7, 8 boundaries) | `tests/test_store.py` |
| `test_r11_default_date_uses_mocked_store_today` | R11 default-date behaviour through `Store(today=None)` with `copilot.config.load_dotenv` mocked and `STORE_TODAY` set (written task 5; passes task 13) | `tests/test_store.py` |
| `test_r12_refund_amount` | R12-a to R12-d | `tests/test_store.py` |
| `test_r13_a_check_refund_does_not_create_refund` | R13-a (written task 5; passes task 13) | `tests/test_store.py` |
| `test_r13_b_repeated_checks_do_not_consume_numbers` | R13-b (issue-dependent; passes task 14) | `tests/test_store.py` |
| `test_r13_c_check_after_refund_ineligible` | R13-c (issue-dependent; passes task 14) | `tests/test_store.py` |
| `test_r13_d_second_issue_refused` | R13-d (issue-dependent; passes task 14) | `tests/test_store.py` |
| `test_r14_a_issue_refund_returns_first_number_and_amount` | R14-a | `tests/test_store.py` |
| `test_r14_b_refused_issue_does_not_consume_number` | R14-b | `tests/test_store.py` |
| `test_r14_c_second_line_gets_next_number` | R14-c | `tests/test_store.py` |
| `test_r15_a_ticket_with_existing_order` | R15-a | `tests/test_store.py` |
| `test_r15_b_ticket_without_order_id` | R15-b | `tests/test_store.py` |
| `test_r15_c_to_f_summary_length_bounds` | R15-c, R15-d, R15-e, R15-f (1, 200, 201, 0 chars) | `tests/test_store.py` |
| `test_r15_g_nonexistent_order_rejected` | R15-g | `tests/test_store.py` |
| `test_r15_h_invalid_category_rejected` | R15-h | `tests/test_store.py` |
| `test_r15_i_invalid_priority_rejected` | R15-i | `tests/test_store.py` |
| `test_r16_a_to_f_all_categories_accepted` | R16-a to R16-f | `tests/test_store.py` |
| `test_r16_g_to_j_all_priorities_accepted` | R16-g to R16-j | `tests/test_store.py` |
| `test_r16_k_invalid_category_rejected` | R16-k | `tests/test_store.py` |
| `test_r16_l_invalid_priority_rejected` | R16-l | `tests/test_store.py` |
| `test_r17_a_first_ticket_t0001` | R17-a | `tests/test_store.py` |
| `test_r17_b_third_ticket_t0003` | R17-b | `tests/test_store.py` |
| `test_r17_c_rejected_attempt_does_not_consume_number` | R17-c | `tests/test_store.py` |
| `test_r17_list_tickets_returns_defensive_copies` | R17/R18 defensive-copy requirement (passes task 15) | `tests/test_store.py` |
| `test_r18_constructor_starts_empty_with_explicit_data_and_today` | R18 constructor/empty state with explicit `data_dir` and `today` (written task 5; passes task 9) | `tests/test_store.py` |
| `test_r18_empty_state_lists_are_independent_and_defensive` | R18 empty-state ticket/refund listings and defensive copies (written task 5; passes task 9) | `tests/test_store.py` |
| `test_r18_a_stores_do_not_share_tickets` | R18-a (passes task 16) | `tests/test_store.py` |
| `test_r18_b_stores_do_not_share_refunds` | R18-b (passes task 16) | `tests/test_store.py` |
| `test_r18_c_stores_start_numbering_independently` | R18-c (passes task 16) | `tests/test_store.py` |
| `test_r18_list_refunds_returns_defensive_copies` | R18 defensive-copy requirement (written task 5; passes task 16) | `tests/test_store.py` |

**Dependency and task mapping for focused runs:**
- Task 9 focuses only `r18_constructor_` and `r18_empty_state_`; actual loading of the 25 orders and 20 products is verified by R2 lookup and R6 search tests in tasks 10-11.
- Task 13 focuses `r11_`, `r12_`, and `r13_a_`; R13-b, R13-c and R13-d depend on `issue_refund` from task 14 and remain expected RED until task 14.
- Task 14 runs all `r13_` and `r14_`; task 15 runs `r15_`, `r16_`, `r17_`; task 16 runs all `r18_` after tickets and refunds exist.

**Test-data mapping (from the committed spec):**
- R10 matrix uses `QB-1001`/`F-102` (fresh), `QB-1001`/`G-201` (grocery), `QB-1014`/`H-302` (household), `QB-1008`/`E-404` (electronics), all with today `2026-12-21`.
- R11 day-boundary cases use `QB-1001`/`F-102` (delivered 2026-12-20; day 1 today 2026-12-21, day 2 today 2026-12-22), `QB-1003`/`E-401` (delivered 2026-12-14; day 7 today 2026-12-21, day 8 today 2026-12-22), `QB-1002`/`G-203` (delivered 2026-12-19; day 2), `QB-1008`/`E-404` (delivered 2026-12-21; day 0).
- Tests pass explicit `today` values, except `test_r11_default_date_uses_mocked_store_today`, which sets a distinct `STORE_TODAY` (2026-12-22) and explicitly mocks `copilot.config.load_dotenv` (for example `monkeypatch.setattr(copilot.config, "load_dotenv", lambda: None)`) in addition to `monkeypatch.setenv`; this proves `Store(today=None)` uses the mocked environment date without `.env` ever being read. No test reads `.env` or performs network access.

## 7. Risks

- **Off-by-one date counting:** Day 0/1/2/7/8 boundaries could be misread. Mitigation: explicit `Store(today=...)` for each boundary and parameterised R11 tests using the exact committed dates.
- **PII regex over-matching / under-matching:** Ungrouped 16-digit cards can contain digit runs resembling phones; CNIC/card formats can partially overlap. Mitigation: match cards before phones, use digit boundaries, and test all four R5 labels including every listed phone pattern (`R5-a` to `R5-k`).
- **Refund rule drift between check and issue:** Duplicating checks could let `issue_refund` accept something `check_refund` rejects or vice versa. Mitigation: single `_evaluate_refund` called by both; R13/R14 tests exercise shared decisions and numbering.
- **Shared/global state leaking between stores:** Module-level lists or counters would make R18 fail and cause test-order dependence. Mitigation: all state on instances; fresh store per scenario; R18 tests cover separate tickets, refunds and counters.
- **Returned nested data mutating internal state:** Callers modifying returned order items, product dicts or ticket/refund dicts could corrupt subsequent reads. Mitigation: return `copy.deepcopy` for all dicts/lists; dedicated defensive-copy tests for order, products, tickets and refunds.
- **Unresolved spec questions:** Whitespace-only summaries and undocumented order-ID separators are not decided by the client/spec. Mitigation: use the provisional implementation decisions in Section 1 (clearly marked provisional, not client-confirmed), add no tests asserting them, and raise the two §7 questions before changing behaviour.
- **Pytest `-k` substring collisions:** Unpadded selectors such as `-k R1` also match R10-R18, causing focused runs to require later-task tests. Mitigation: fixed-width lowercase names `test_rNN_...`; use padded tokens with trailing underscores (`-k "r01_"`, `-k "r13_a_"`) or explicit node IDs. Review each task command to confirm it selects no unintended requirement group.
- **Collection failures masking RED baseline:** Top-level imports of missing `copilot.safety`/`copilot.store` modules or functions would stop unrelated tests from being collected. Mitigation: local imports inside every test/fixture body; run focused commands and confirm collection succeeds and failures occur only inside test bodies.
- **Task-order test dependencies:** Constructor/empty-state tests pass in task 9; check-side R13-a, R11 and R12 pass in task 13; issue-dependent R13-b/c/d and R14 pass in task 14; R17 copies pass in task 15; full R18 passes in task 16. Mitigation: each task runs only its explicit focused selector and leaves later-task-dependent tests expected RED rather than marking them green early.
- **Accidental real model/env dependency in tests:** Tests must run without API key or `.env`. Mitigation: explicit `data_dir`/`today`, no `get_model()` or model imports, no network; `test_r11_default_date_uses_mocked_store_today` explicitly mocks `copilot.config.load_dotenv` with `lambda: None` and sets `STORE_TODAY` via `monkeypatch.setenv`, so `.env` is never read.
- **Error-message brittleness:** Exact error strings are not fixed by the contract. Mitigation: assert only `ok`/`eligible`/`amount`/IDs and that error/message is a non-empty string.
- **Accidental data/config modification:** Data files are provided and must not change. Mitigation: only read `orders.json`/`products.json`; create only the three listed files; run full `uv run pytest` to confirm existing setup tests stay green.
- **Type-hint/style drift:** AGENTS.md requires type hints on every function and small clear functions. Mitigation: annotate every public and private function/method, keep helpers small, and review code before each task commit.
