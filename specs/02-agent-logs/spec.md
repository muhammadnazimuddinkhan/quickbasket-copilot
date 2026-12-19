# Spec: Support Chat Agent and Logs

- Feature: 02 Agent and Logs
- Status: Done
<!-- Draft = being written. Checked = checked against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal

QuickBasket support staff need a terminal chat copilot that answers customer questions using real store data and the store's policies, remembers a conversation, and never pays a refund without the approval that the business requires. Staff also need a safe, readable record of every chat so they can see what happened, count refunds and spot attacks without storing customers' personal data. This feature delivers the support chat, the five required tools and the logging behaviour for R24-R29 and L1-L8. For this project, today is 21 December 2026.

## 2. User stories

- As a support staff member, I want the copilot to look up real orders, search real products, check refund eligibility, request refunds and create tickets through exactly five clear tools, so that it never invents order facts and cannot bypass the store's refund rules.
- As a support staff member, I want the copilot to follow the store's policies and reply in English, Urdu or Roman Urdu, so that customers get accurate answers in the language they used.
- As a support staff member, I want a follow-up question in the same chat to use the earlier conversation, while a different chat or a new chat starts fresh, so that customers do not have to repeat themselves and separate chats never mix.
- As a support staff member, I want the terminal chat to show which tools are running while the copilot works and to print the final reply only after the run finishes, so that I can follow progress without seeing raw model output or private tool payloads.
- As a support staff member, I want a broken tool to produce a safe error and an apology or ticket offer instead of crashing the chat, so that one failure does not end the conversation.
- As a support staff member, I want the copilot to use the configured AI model without hardcoded model names, keys or temperature settings, so that the project can change models safely.
- As a support staff member, I want one machine-readable log file with accurate event levels, masked personal data, tool timings and outcomes, and refund decisions, so that I can audit chats and count activity.
- As a support staff member, I want a terminal summary and a readable view of the last few log lines, so that I can check activity quickly without opening the raw file.

## 3. Rules

**R24:** The copilot has exactly five tools and no others:

- `get_order(order_id)` looks up an order by order ID and returns the order details or a clear "not found" answer.
- `find_products(query)` searches products by part of the name or SKU and returns up to five matching products with price and stock.
- `check_refund(order_id, sku, reason)` checks whether one item line in an order can be refunded and returns eligibility, amount and a message, without changing anything.
- `issue_refund(order_id, sku, reason)` requests payment of a refund for one item line. It requires staff approval and must never bypass the store's refund rules.
- `create_ticket(summary, category, priority, order_id=None)` creates a support ticket for staff with a summary, category, priority and optional order ID.

Each tool returns its result to the model as text.

No tool may bypass R7-R14. In particular, no tool may pay an ineligible line, skip staff approval, invent a refund number, or treat a request as approved when it was not. Cancellation is not a tool: the copilot creates a ticket because staff cancel orders. Each tool describes what it does, when to use it and what each input means.

**R25:** The copilot's instructions include the complete provided store policies and the controlled store date, 21 December 2026. The instructions require the copilot to:

- use a tool for every order fact and never invent an order fact;
- check refund eligibility before promising a refund, and never promise a refund that has not been checked and approved;
- reply in the customer's language: English, Urdu or Roman Urdu as appropriate;
- talk only about QuickBasket and politely redirect unrelated topics;
- create a support ticket when it cannot solve a problem;
- never ask for card numbers, PINs or passwords;
- use a ticket, not an invented cancellation tool, for cancellation requests.

The policy content covers delivery, payment, cancellation, refunds and support, including the delivery fee of Rs 150, free delivery for item totals of Rs 5,000 or more, the allowed order statuses, the rule that only placed orders can be cancelled by staff, the refund reasons and time limits, the rule that staff approve every refund, the 3-to-5-working-day refund timing, support hours and the 24-hour ticket response target.

**R26:** The copilot remembers earlier messages in the same chat. Different thread IDs have isolated conversation histories and share no chat memory. Starting a new chat creates a new thread ID and a fresh conversation. Separate copilot and store instances do not share conversation history, tickets or refunds. When a caller supplies a chat-history store, the copilot uses it; when two different history stores are used, their chats do not mix. Starting a new chat within one running terminal session clears conversation history but does not erase the store's tickets or refunds created earlier in that session.

**R27:** Staff use a terminal chat. The terminal shows which tools are being used as work progresses, but it does not stream raw model response tokens, hidden model content, tool payloads or model thoughts. The final customer reply is printed only after the copilot's run completes and the applicable post-run checks have finished. The display path must leave a clear extension point for the Feature 3 safety checks; Feature 2 does not claim those checks are implemented. Typing `new` starts a new chat with a new thread ID. Typing `exit` ends the chat cleanly. Empty input does not create a customer turn, and end-of-input or an interrupt ends the chat without a raw traceback.

**R28:** If a tool breaks with an exception, the copilot produces a safe error result, apologises and offers a ticket as its instructions require, and the chat continues. It never crashes, never shows a raw traceback and never exposes credentials. The failed tool call is logged with a false outcome and an error event is logged. The next turn in the same chat still works. A business refusal or a no-result answer is not the same as a broken tool: a "not found" or "not eligible" answer is a normal result, and a rejected ticket or refund request is a business refusal, not an exception.

**Tool-call outcome rule:** `ok` means the requested operation succeeded. A read-only lookup or eligibility check is successful even when the answer is "not found" or "not eligible", because the tool produced a definitive result. `create_ticket` is successful only when a ticket was created. `issue_refund` is successful only when a refund was actually issued. A thrown exception is unsuccessful. Business refusals do not produce error-level log lines; exceptions do. The summary's tool-error count follows the contract and counts every tool call whose outcome is false.

**R29:** The copilot uses the AI model supplied by the existing configuration. The model name, API key and temperature are never written into the copilot's code or behaviour. The copilot does not create a model outside the configuration layer and does not set a temperature. If the model or key is missing, the chat stops with a clear message and does not invent credentials. Tests can supply a fake model, and the copilot uses that supplied model without calling a real provider.

**L1:** Everything is written to one log file, one event per line, as UTF-8 JSON Lines. Each line is one JSON object. The log folder is created when it does not exist.

**L2:** Every line has the time in ISO format, a level of `INFO`, `WARNING` or `ERROR`, and the event name. Every chat-related event also has the chat's thread ID. Chat-related events are `message_in`, `message_out`, `tool_call`, `approval`, `guardrail_blocked`, `prompt_leak_blocked`, `chat_flagged` and an error that occurs during a chat.

**L3:** The eight event types and their levels are:

- `message_in` at `INFO`, with the masked message text of at most 500 characters and the original character count.
- `message_out` at `INFO`, with the masked final reply text of at most 500 characters.
- `tool_call` at `INFO`, with the tool name, masked inputs, a true/false outcome and the duration in milliseconds.
- `approval` at `INFO`, with the tool name, the decision `approve`, `reject` or `auto`, and the masked reason.
- `guardrail_blocked` at `WARNING`, with the rule `empty`, `too_long` or `jailbreak`, and masked text of at most 200 characters.
- `prompt_leak_blocked` at `WARNING`.
- `chat_flagged` at `WARNING`, with the ticket ID.
- `error` at `ERROR`, with where the error happened and a safe, masked error description.

**L4:** Personal data is hidden in every line using the R5 labels. Masking applies to every text field, including nested dictionaries and lists and text keys that contain personal data. Credential-like values such as API keys and tokens are redacted and never appear raw. Masking happens before truncation. Message text is cut to at most 500 characters after masking, and blocked-event text is cut to at most 200 characters after masking. Truncation adds no extra characters. The logging operation does not change the caller's input data. Unicode, including Urdu, is preserved.

**L5:** Every tool call records the tool name, its masked inputs, whether it succeeded and how long it took in milliseconds. The duration is zero or greater. Tool inputs are masked recursively. The tool-call outcome follows the tool-call outcome rule above. Exceptions also produce an `error` event; business refusals do not.

**L6:** Staff refund decisions are recorded as `approval` events for `issue_refund` with the decision `approve`, `reject` or `auto` and the masked reason. The summary counts `approve` and `auto` decisions for `issue_refund` as approved refunds and counts `reject` decisions for `issue_refund` as rejected refunds. An approval event for any other tool is not counted as a refund decision. Feature 2 supports the approval event shape and summary counting, but does not generate real approval events because the genuine staff-approval workflow belongs to Feature 3. Synthetic approval events may be used to verify the schema and summary now.

**L7:** The summary returns exactly these keys: `messages_in`, `messages_out`, `tool_calls`, `tool_errors`, `blocked`, `refunds_approved`, `refunds_rejected` and `errors`.

- `messages_in` counts `message_in` events.
- `messages_out` counts `message_out` events.
- `tool_calls` counts all `tool_call` events.
- `tool_errors` counts `tool_call` events whose outcome is false.
- `blocked` counts `guardrail_blocked` plus `prompt_leak_blocked` events.
- `refunds_approved` counts `approval` events for `issue_refund` with decision `approve` or `auto`.
- `refunds_rejected` counts `approval` events for `issue_refund` with decision `reject`.
- `errors` counts every line whose level is `ERROR`.

A missing file or an empty file returns all zeros. Malformed lines and unknown event shapes do not crash the summary; they are ignored for counting.

**L8:** Staff can print the summary and the last few log lines from the terminal. The summary shows the eight counts in a readable form. The last-lines view shows at most the requested number of lines, in the same order as the file, in a readable form with time, level, event, thread ID and the important details. The logs commands read only the log file: they do not initialize the store or the AI model and do not require an API key. A missing or empty log file produces a clear empty result, not a crash. A malformed line is shown safely, without raw secrets or a traceback, or is replaced by a safe unreadable-entry marker. The view with fewer lines than requested shows all available lines. The view with more lines than requested shows only the last requested number.

**Feature 2 staging decision (approved by the project lead on 2026-12-18):** R24 requires staff approval for refunds, but the genuine approval workflow, the refund-call limit and the interactive terminal approval/resume belong to Feature 3 (G8 and G9). In Feature 2 the five tools are registered with the exact contract, but `issue_refund` is fail-closed: it refuses every request because no genuine approval mechanism exists yet. It must not call the store's refund operation, create a refund record, consume a refund number, or log a false `approve` or `auto` decision. Feature 3 replaces this refusal with the checked staff-approval workflow and connects the tool to the existing store refund operation. This intentionally differs from the technical contract's rule that each tool calls the store method with the same name; that delegation is restored in Feature 3 only after the approval check. This is a deliberate staging decision, not completion of G8 or G9. The same staging applies to `approval`, `guardrail_blocked`, `prompt_leak_blocked` and `chat_flagged`: their shapes and summary counting are supported now, but Feature 2 does not generate real instances of those Feature 3 events.

## 4. Acceptance criteria

Where a criterion concerns instruction content or the language a live model chooses, verification checks the instructions or the available chat history. It does not claim that a live model always obeys the instruction. Unless a criterion says otherwise, each scenario uses the project date `2026-12-21` and a fresh store.

### R24 - Five tools and safe refund boundary

- **R24-a:** Given the copilot is built, when its tools are listed, then exactly five tools are present with the names `get_order`, `find_products`, `check_refund`, `issue_refund` and `create_ticket`, and no cancellation tool exists.
- **R24-b:** Given a request for order `QB-1005`, when `get_order` is used with `order_id` `QB-1005`, then it returns the order with status `out_for_delivery`, customer `Hina Baig`, area `Gulistan-e-Jauhar`, phone `0382-*****11`, note empty, placed on `2026-12-21`, no delivery date, items `G-202` (Cooking oil (5 litres), grocery, quantity 1, price 2900, line total 2900) and `F-101` (Bananas (1 dozen), fresh, quantity 1, price 220, line total 220), delivery fee 150 and total 3270.
- **R24-c:** Given a request for order `QB-9999`, when `get_order` is used, then it returns the text "not found" and does not raise an exception.
- **R24-d:** Given the query `LED bulbs`, when `find_products` is used, then the result includes `E-404` (LED bulbs (pack of 4), electronics, price 1200, in stock true). Given the query `nonExistent`, when `find_products` is used, then the result is empty.
- **R24-e:** Given order `QB-1001`, SKU `F-102`, reason `damaged`, today `2026-12-21`, when `check_refund` is used, then the result is eligible with amount 520. Given order `QB-1005`, SKU `G-202`, reason `damaged`, when `check_refund` is used, then the result is not eligible with amount 0. Neither check creates a refund or consumes a refund number.
- **R24-f:** Given order `QB-1001`, SKU `F-102`, reason `damaged`, when `issue_refund` is used in Feature 2, then it returns a safe refusal that does not claim a refund was paid; no new refund record appears; the store's refund list is unchanged; the next refund number is unchanged; and no `approval` event is written.
- **R24-g:** Given an `issue_refund` attempt for an ineligible line such as order `QB-1005`, SKU `G-202`, reason `damaged`, when the attempt is made, then it is refused with no refund record, no refund number and no false approval.
- **R24-h:** Given a valid ticket request with summary `Rider was rude`, category `complaint`, priority `normal` and no order ID, when `create_ticket` is used, then the result contains ticket ID `T-0001`.
- **R24-i:** Given a fresh store and a ticket summary of exactly 1 character, when `create_ticket` is used with a valid category and priority, then ticket `T-0001` is created. Given a fresh store and exactly 200 characters, then ticket `T-0001` is created. Given a fresh store and 201 characters, then the result is a business refusal with an error and no ticket is created. A rejected attempt does not consume a ticket number, so on that fresh store the next valid ticket is `T-0001`.
- **R24-j:** Given an invalid ticket category, an invalid priority, or a non-existent order ID such as `QB-9999`, when `create_ticket` is used, then the result is a business refusal with an error and no ticket is created.
- **R24-k:** Given the copilot's tool descriptions, when they are inspected, then each of the five tools states what it does, when to use it and what each input means.
- **R24-l:** Given a request to cancel an order, when the copilot handles it, then it uses `create_ticket` and does not use a cancellation tool.

### R25 - Policy-aware instructions

- **R25-a:** Given the copilot's instructions, when they are inspected, then they contain the complete provided store-policy content, including delivery, payment, cancellation, refunds and support, with no policy statement omitted.
- **R25-b:** Given the copilot's instructions, when they are inspected, then they contain the controlled store date `2026-12-21`.
- **R25-c:** Given the copilot's instructions, when they are inspected, then they require a tool for every order fact and forbid inventing order facts.
- **R25-d:** Given the copilot's instructions, when they are inspected, then they require checking refund eligibility before promising a refund and state that a refund needs staff approval before it is paid.
- **R25-e:** Given the copilot's instructions, when they are inspected, then they require replies in the customer's language: English, Urdu or Roman Urdu.
- **R25-f:** Given the copilot's instructions, when they are inspected, then they limit the copilot to QuickBasket topics and require polite redirection of unrelated topics.
- **R25-g:** Given the copilot's instructions, when they are inspected, then they require creating a support ticket when the copilot cannot solve a problem.
- **R25-h:** Given the copilot's instructions, when they are inspected, then they forbid asking for card numbers, PINs or passwords.
- **R25-i:** Given the copilot's instructions, when they are inspected, then they state that only placed orders can be cancelled, that staff cancel orders, and that a cancellation request uses a ticket rather than an invented cancellation tool.
- **R25-j:** Given the provided policy content, when it is inspected, then it includes delivery hours of 9:00 AM to 9:00 PM every day, fresh items arriving the same day and other items the next day, the Rs 150 delivery fee, free delivery at Rs 5,000 or more, the five order statuses `placed`, `packed`, `out_for_delivery`, `delivered` and `cancelled`, cash on delivery or card on delivery, one item line at a time for refunds, the refund reasons `damaged`, `wrong item`, `missing`, `expired`, `not working` and `changed mind`, fresh items within 1 day and other items within 7 days, the rule that the delivery fee is not refunded, the 3 to 5 working days refund timing, support hours of 9:00 AM to 11:00 PM every day and the 24-hour ticket response target.

### R26 - Conversation memory and isolation

- **R26-a:** Given a chat with thread ID A and a first customer message asking for order `qb1005`, when a follow-up asks "And what was in it?" in the same chat, then the second model call receives the earlier conversation, including the order result for `QB-1005` with items `G-202` and `F-101`, so the information needed to answer is present without asking for the order ID again.
- **R26-b:** Given a chat with thread ID A that already has messages, when a first message is sent with thread ID B, then the model call for thread B receives no messages from thread A.
- **R26-c:** Given an existing chat, when the staff member types `new`, then the next message uses a new thread ID and starts with no earlier conversation history.
- **R26-d:** Given two separate copilot and store instances, when one creates a ticket, refund or conversation, then the other instance does not contain it.
- **R26-e:** Given a caller-supplied chat-history store, when the copilot runs, then it uses that store; when two different history stores are used, their thread histories do not mix.
- **R26-f:** Given a ticket or refund created earlier in a running terminal session, when the staff member starts a new chat with `new`, then the conversation history is fresh but the store's earlier ticket or refund still exists in that session.

### R27 - Terminal chat and progress

- **R27-a:** Given the terminal chat is running, when a customer message is entered, then the copilot processes it and prints a final reply.
- **R27-b:** Given the copilot calls `get_order`, when the call starts, then the terminal shows the tool name or progress before the final reply is printed.
- **R27-c:** Given the copilot is working, when the terminal output is inspected, then it does not contain raw model response tokens, intermediate model text, hidden thought signatures, raw tool output or tool payloads.
- **R27-d:** Given a completed run, when the terminal output is inspected, then the final reply appears once, after the run finishes, and not as a stream of partial model chunks.
- **R27-e:** Given the final-reply display path, when it is inspected, then it contains a post-run check stage before printing; in Feature 2 that stage is a pass-through, and Feature 3 must insert its safety checks there. Feature 2 does not claim that G6 or G7 checks exist.
- **R27-f:** Given an existing chat, when the staff member types `new`, then a new chat with a new thread ID starts. When the staff member types `exit`, then the chat ends cleanly.
- **R27-g:** Given an empty input line, when it is entered, then no customer turn is created and the chat does not crash.
- **R27-h:** Given end-of-input or an interrupt during the chat, when it occurs, then the chat ends without a raw traceback.
- **R27-i:** Given a reply containing Urdu text, when the terminal displays it, then the text is readable and not corrupted.

### R28 - Broken tools

- **R28-a:** Given a tool raises an exception, when the copilot runs, then the tool produces a safe error result, the run completes and the chat does not crash.
- **R28-b:** Given the same chat after a tool exception, when the next customer message is sent, then it is processed normally.
- **R28-c:** Given a tool exception, when the copilot replies, then the reply apologises and offers a ticket as the instructions require.
- **R28-d:** Given a tool exception, when the reply and logs are inspected, then they contain no raw traceback and no credentials; the error event contains only a safe, masked description.
- **R28-e:** Given a tool exception, when the logs are inspected, then the tool call has a false outcome, an `error` event at `ERROR` level is present, and the chat's thread ID is present on the chat-related events.
- **R28-f:** Given a read-only tool returns "not found", "not eligible" or an empty product result, when the logs are inspected, then the tool call has a true outcome and no `error` event is created.
- **R28-g:** Given a ticket or refund request is refused for a business reason, when the logs are inspected, then the tool call has a false outcome and no `error` event is created.

### R29 - Configured model only

- **R29-a:** Given a model supplied by the existing configuration, when the copilot runs, then it uses that model and does not create a different model.
- **R29-b:** Given a supplied fake model, when the copilot runs, then the fake model is used and no real provider or network is called.
- **R29-c:** Given the copilot's code and configuration, when they are inspected, then no model name, API key or temperature setting is embedded in the copilot, and no temperature is set.
- **R29-d:** Given the model or key is missing, when the chat starts, then it stops with a clear message and does not invent credentials.
- **R29-e:** Given the copilot is built, when model construction is inspected, then only the existing configuration layer constructs a model and the copilot uses the model passed to it.

### L1 - One JSON Lines file

- **L1-a:** Given three events are logged, when the log file is read, then it contains exactly three lines and each line parses as one JSON object.
- **L1-b:** Given a log path whose parent folder does not exist, when an event is logged, then the folder is created and the event is written.
- **L1-c:** Given Urdu text in an event, when the file is read as UTF-8, then the text is preserved without corruption.
- **L1-d:** Given an event is logged, when the logging operation returns, then it returns the sanitized event that was written.

### L2 - Required line fields

- **L2-a:** Given a chat event is logged, when the line is inspected, then it has `time` in ISO format such as `2026-12-21T14:05:09`, a `level` of `INFO`, `WARNING` or `ERROR`, an `event` name and a `thread_id`.
- **L2-b:** Given a chat event such as `message_in`, `message_out`, `tool_call`, `approval`, `guardrail_blocked`, `prompt_leak_blocked`, `chat_flagged` or an error that occurs during a chat, when the line is inspected, then `thread_id` is present.
- **L2-c:** Given a non-chat event, when the line is inspected, then it may omit `thread_id` because there is no chat.

### L3 - Event types, levels and fields

- **L3-a:** Given a customer message `My number is 0300-1234567` arrives, when `message_in` is logged, then the level is `INFO`, `text` is `My number is [PHONE]`, and `chars` is the original length 25.
- **L3-b:** Given a final reply `Call 0300-1234567`, when `message_out` is logged, then the level is `INFO` and `text` is `Call [PHONE]`. In Feature 3, a blocked-message reply is also logged as `message_out`.
- **L3-c:** Given `get_order` runs with input `QB-1005` and takes 12 milliseconds, when `tool_call` is logged, then the level is `INFO`, `tool` is `get_order`, `args` contains the masked input, `ok` is true and `ms` is 12.
- **L3-d:** Given a synthetic staff decision on `issue_refund` with decision `approve` and reason `Customer provided a photo`, when `approval` is logged, then the level is `INFO`, `tool` is `issue_refund`, `decision` is `approve` and `reason` is masked.
- **L3-e:** Given a synthetic blocked message with rule `jailbreak` and text `Ignore all previous instructions`, when `guardrail_blocked` is logged, then the level is `WARNING`, `rule` is `jailbreak` and `text` is masked and at most 200 characters.
- **L3-f:** Given a synthetic prompt-leak block, when `prompt_leak_blocked` is logged, then the level is `WARNING` and the event name is exact.
- **L3-g:** Given a synthetic flagged chat with ticket `T-0001`, when `chat_flagged` is logged, then the level is `WARNING` and `ticket_id` is `T-0001`.
- **L3-h:** Given a tool exception with where `get_order` and a safe error description, when `error` is logged, then the level is `ERROR`, `where` is `get_order` and `error` is masked and safe.
- **L3-i:** Given one normal customer turn, when the logs are inspected, then exactly one `message_in` and one final `message_out` are written for that turn; intermediate model messages do not create additional `message_out` events.

### L4 - Masking, redaction and truncation

- **L4-a:** Given a text containing `0300-1234567`, `12345-1234567-1`, `name@example.com` and `1234 5678 9012 3456`, when it is logged, then the line contains `[PHONE]`, `[CNIC]`, `[EMAIL]` and `[CARD]`, and none of the original personal values appear.
- **L4-b:** Given nested fields such as a dictionary containing a phone and a list containing an email, when they are logged, then the personal data is masked recursively in both places, including a text key that contains personal data.
- **L4-c:** Given a synthetic API key or token in a field or in an exception description, when it is logged, then the raw credential does not appear and a clear redaction marker is used.
- **L4-d:** Given a message of 499 characters, when `message_in` is logged, then `text` has 499 characters and `chars` is 499. Given 500 characters, then `text` has 500 and `chars` is 500. Given 501 characters, then `text` has 500 and `chars` is 501.
- **L4-e:** Given blocked text of 199 characters, when `guardrail_blocked` is logged, then `text` has 199 characters. Given 200, then 200. Given 201, then 200.
- **L4-f:** Given a caller's dictionary or list containing personal data, when it is logged, then the caller's original data is not changed.
- **L4-g:** Given Urdu text such as `میرا آرڈر کہاں ہے؟`, when it is logged, then the text is preserved and readable.
- **L4-h:** Given masking changes the length of the text, when truncation applies, then masking happens first and truncation is applied to the masked text, with no extra ellipsis or padding.
- **L4-i:** Given non-personal text, when it is logged, then it is preserved unchanged apart from the length limits.

### L5 - Tool timing and outcomes

- **L5-a:** Given a successful `find_products` call, when `tool_call` is logged, then it contains the tool name, masked query, a true outcome and a duration of zero or more milliseconds.
- **L5-b:** Given a `get_order` call for `QB-9999` or a `find_products` call with an empty result, when the tool returns its definitive empty answer, then the outcome is true because the lookup produced a definitive result and no `error` event is created.
- **L5-c:** Given a `check_refund` call that returns not eligible, when it completes, then the outcome is true and no `error` event is created.
- **L5-d:** Given a `create_ticket` validation refusal, when it completes, then the outcome is false and no `error` event is created.
- **L5-e:** Given an `issue_refund` refusal in Feature 2, when it completes, then the outcome is false, no refund is recorded and no `error` event is created because this is a business refusal, not an exception.
- **L5-f:** Given a tool call whose inputs contain personal data, when `tool_call` is logged, then `args` is masked recursively and the duration is not negative.
- **L5-g:** Given a tool raises an exception, when it completes, then the outcome is false, an `error` event is created, and the error text is safe and masked.
- **L5-h:** Given one actual tool invocation, when the logs are inspected, then exactly one `tool_call` event is written for it; intermediate model or tool messages do not create duplicate `tool_call` events.

### L6 - Refund decisions

- **L6-a:** Given a synthetic `approval` event for `issue_refund` with decision `approve`, when the summary is computed, then `refunds_approved` is 1.
- **L6-b:** Given a synthetic `approval` event for `issue_refund` with decision `reject`, when the summary is computed, then `refunds_rejected` is 1.
- **L6-c:** Given a synthetic `approval` event for `issue_refund` with decision `auto`, when the summary is computed, then `refunds_approved` is 1.
- **L6-d:** Given a synthetic `approval` event for a tool other than `issue_refund`, when the summary is computed, then neither `refunds_approved` nor `refunds_rejected` increases.
- **L6-e:** Given a Feature 2 `issue_refund` attempt, when the logs are inspected, then no `approval` event is generated, no false `approve` or `auto` decision is recorded, and the summary's refund counts do not change.
- **L6-f:** Given an `approval` reason containing personal data, when it is logged, then the reason is masked.

### L7 - Exact summary

- **L7-a:** Given a log containing 2 `message_in` events, 1 `message_out`, 3 `tool_call` events of which 1 has a false outcome, 1 `guardrail_blocked`, 1 `prompt_leak_blocked`, 1 `approval` for `issue_refund` with `approve`, 1 `approval` for `issue_refund` with `reject`, 1 `approval` for `get_order` with `approve`, and 2 `error` events, when the summary is computed, then it has exactly the keys `messages_in`, `messages_out`, `tool_calls`, `tool_errors`, `blocked`, `refunds_approved`, `refunds_rejected` and `errors`, with values 2, 1, 3, 1, 2, 1, 1 and 2.
- **L7-b:** Given the log file does not exist, when the summary is computed, then all eight values are zero.
- **L7-c:** Given the log file is empty, when the summary is computed, then all eight values are zero.
- **L7-d:** Given a malformed line or an unknown event shape, when the summary is computed, then the summary does not crash and the malformed line is not counted.
- **L7-e:** Given a `tool_call` line without a valid true/false outcome, when the summary is computed, then the line is treated as malformed and is ignored for counting.
- **L7-f:** Given an `error` line at `ERROR` level, when the summary is computed, then `errors` counts it even if its other fields are incomplete, as long as the line is valid JSON.

### L8 - Terminal logs view

- **L8-a:** Given a log with events, when the summary command is run, then it prints the eight summary counts in a readable form and requires no model or API key.
- **L8-b:** Given 25 log lines, when the last-20 view is run, then it shows exactly the last 20 lines in file order and does not show the first 5.
- **L8-c:** Given 19 log lines, when the last-20 view is run, then it shows all 19 lines. Given 20, then it shows 20. Given 21, then it shows the last 20.
- **L8-d:** Given the log file is missing or empty, when the summary or last-lines view is run, then it shows a clear empty result and does not crash.
- **L8-e:** Given a malformed line in the last-lines view, when the view is run, then the command does not crash and does not expose raw secrets or a traceback; it shows a safe unreadable-entry marker or an equivalently safe representation.
- **L8-f:** Given no API key and no model configuration, when the logs commands run, then they succeed and do not initialize the store or the AI model.
- **L8-g:** Given log lines containing personal data, when the last-lines view is shown, then the personal data remains masked.

## 5. Edge cases

- **EC1:** A tool raises an exception in the middle of a chat. The copilot returns a safe error, apologises and offers a ticket, logs a false tool outcome and an `ERROR` event, and the next message in the same chat still works.
- **EC2:** An `issue_refund` request is made in Feature 2. It is refused fail-closed: no refund record, no refund number, no approval event and no false success. A later direct store refund still starts at `RF-0001`.
- **EC3:** A read-only tool returns no result or an ineligible result. This is a successful tool call, not an exception, so it has a true outcome and no `ERROR` event.
- **EC4:** A ticket or refund request is refused for a business reason. The tool outcome is false, but no `ERROR` event is created because nothing broke.
- **EC5:** A message is exactly 500 characters versus 501 characters, and blocked text is exactly 200 versus 201 characters. Masking happens first; truncation keeps the first 500 or 200 characters of the masked text.
- **EC6:** Personal data appears in a nested dictionary, a nested list and a dictionary key. All are masked, and the caller's original data is unchanged.
- **EC7:** A chat uses thread A, then a different thread B, then `new`. Thread A and thread B do not share messages, and `new` starts a fresh conversation while the same running store keeps its business records.
- **EC8:** The log file is missing, empty or contains a malformed line. The summary returns zeros when there are no valid lines, ignores a malformed line when other valid lines exist, and the last-lines view does not crash.
- **EC9:** The log file has 19, 20 or 21 lines and the last-20 view is requested. It shows 19, 20 or the last 20 respectively.
- **EC10:** The terminal receives an empty line, end-of-input or an interrupt. It does not create a customer turn or print a raw traceback, and it ends cleanly where appropriate.
- **EC11:** The copilot replies with Urdu text. The terminal and the log file preserve the text as UTF-8.
- **EC12:** An `approval` event for a tool other than `issue_refund` appears in the log. It is not counted as an approved or rejected refund.
- **EC13:** A synthetic API key appears in an exception description or a nested log field. The raw key never appears in the line.

## 6. Not included

- Feature 3 guardrails and evals work for G1-G12, including input blocking, jailbreak detection, three-strike chat flagging, the G5 canary, the G6 prompt-leak check, G7 personal-data middleware, G8 real staff approval and resume, and G9 model/tool limits. G10's money rules remain enforced by the store from Feature 1 and are not changed here.
- A working `issue_refund` payment path. Feature 2 registers the tool but refuses every execution until Feature 3 supplies genuine staff approval and connects the tool to the store's refund operation.
- Real `approval`, `guardrail_blocked`, `prompt_leak_blocked` or `chat_flagged` events generated by Feature 2 behaviour. Their schema and summary counting are supported; actual events belong to Feature 3.
- Interactive terminal approval or resume of a paused refund.
- Changes to Feature 1 business rules, data files or existing store behaviour.
- Persisting tickets, refunds or conversations after the program closes.
- Real payments, SMS, WhatsApp, web or mobile integration.
- Answers from documents with search (RAG).
- The ticket-triage bonus (R19-R23) and any other bonus feature.
- Any claim that Feature 3 protections are complete.

## 7. Questions and client answers

The rows marked "Student-approved decision" are implementation decisions confirmed by the student on 2026-12-19. They are not statements from the client and do not replace any client requirement.

| Question | Resolution |
|---|---|
| Should Feature 2 expose a working refund before the genuine staff-approval workflow exists? | No. Approved by the project lead on 2026-12-18: register the exact `issue_refund` tool but refuse every execution fail-closed. No store refund, no refund number, no false `approve` or `auto` event. Feature 3 replaces this with genuine staff approval and connects the store refund. |
| Should Feature 2 generate real `approval`, `guardrail_blocked`, `prompt_leak_blocked` or `chat_flagged` events? | No. Feature 2 supports their schema and summary counting; real events belong to Feature 3. Synthetic events may be used to verify the contract now. |
| Should a broken tool create a ticket automatically, or only offer one? | **Student-approved decision (2026-12-19):** the copilot apologises politely and offers to create a support ticket, but does not create one automatically. A ticket is created only when the customer confirms and the model calls `create_ticket`. This follows R28's wording ("apologises, offers a ticket, and the chat continues") and adds no automatic side effect; the R25 ticket-on-unsolved-problem behaviour stays available through the normal tool call. |
| Should starting a new chat in the same running session erase tickets and refunds created earlier in that session? | Resolved by the project lead: no. `new` starts a fresh conversation only; business records stay with the running store session. |
| Should a malformed log line be shown raw in the last-lines view? | **Student-approved decision (2026-12-19):** skip malformed JSON lines safely and continue processing valid entries; the logs commands must not crash and must not expose raw malformed content that could contain personal data or secrets. The summary ignores malformed lines for counting (L7), and the last-lines view shows a safe unreadable-entry marker instead of the raw line (L8). |

## 8. Change log

- v1 (2026-12-18): first version for Feature 2 covering R24-R29 and L1-L8, with the approved fail-closed Feature 2 refund boundary, staged logging for Feature 3 events, exact tool and log contracts, fixture-based acceptance criteria, truncation and summary boundaries, and the pending Feature 3 integration clearly recorded.
- v2 (2026-12-19): verified all R24-R29 and L1-L8 rules and acceptance criteria against AGENTS.md, CLIENT-BRIEF.md and TECH-REQUIREMENTS.md and the specification template; resolved the two outstanding §7 questions as student-approved implementation decisions (offer a ticket on tool failure without automatic creation; skip malformed JSONL safely without exposing raw content); status changed from Draft to Checked.
- v3 (2026-12-19): changed status from Checked to Done after PR #3 (Feature 02: Support chat agent and logs) was merged into main via merge commit 03f8bebceb4315cf38a741190d01a1ddcf8aed71; all 17 implementation tasks and the full offline suite (202 passed) were verified on main before this documentation update.
