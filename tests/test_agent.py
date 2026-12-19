import json
from pathlib import Path
from typing import Any

import pytest

from tests.fakes import FakeChatModel

_REPO = Path(__file__).resolve().parents[1]


def _data_dir() -> Path:
    return _REPO / "data"


def _store() -> Any:
    from copilot.store import Store

    return Store(data_dir=_data_dir(), today="2026-12-21")


def _tool_call(name: str, args: dict[str, Any], call_id: str = "call_1") -> Any:
    from langchain_core.messages import AIMessage

    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": name,
                "args": args,
                "id": call_id,
                "type": "tool_call",
            }
        ],
    )


def _events(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _run_agent_tool(
    tmp_path: Path,
    name: str,
    args: dict[str, Any],
    store: Any = None,
    final: str = "Done.",
    thread_id: str = "t1",
) -> tuple[str, Any, Any, Any, Path, Any]:
    from copilot.agent import build_agent
    from langchain_core.messages import ToolMessage

    active_store = store if store is not None else _store()
    model = FakeChatModel(responses=[_tool_call(name, args), final])
    log_path = tmp_path / "copilot.jsonl"
    agent = build_agent(model, active_store, log_path=log_path)
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "run tool"}]},
        config={"configurable": {"thread_id": thread_id}},
    )
    tool_messages = [
        message
        for message in result["messages"]
        if isinstance(message, ToolMessage)
    ]
    return (
        tool_messages[-1].content,
        active_store,
        agent,
        model,
        log_path,
        result,
    )


def _system_prompt(tmp_path: Path, store: Any = None) -> str:
    from copilot.agent import build_agent

    model = FakeChatModel(responses=["ok"])
    agent = build_agent(
        model,
        store if store is not None else _store(),
        log_path=tmp_path / "copilot.jsonl",
    )
    agent.invoke(
        {"messages": [{"role": "user", "content": "hello"}]},
        config={"configurable": {"thread_id": "t1"}},
    )
    return model.received_messages[0][0].content


def test_r24_a_exactly_five_tools(tmp_path: Path) -> None:
    from copilot.agent import TOOL_NAMES, build_agent

    expected = [
        "get_order",
        "find_products",
        "check_refund",
        "issue_refund",
        "create_ticket",
    ]
    assert TOOL_NAMES == expected

    model = FakeChatModel(responses=["ok"])
    agent = build_agent(
        model, _store(), log_path=tmp_path / "copilot.jsonl"
    )
    names = list(agent.nodes["tools"].bound._tools_by_name.keys())

    assert sorted(names) == sorted(expected)
    assert len(names) == 5
    assert all("cancel" not in name for name in names)


def test_r24_b_get_order_details(tmp_path: Path) -> None:
    content, _, _, _, _, _ = _run_agent_tool(
        tmp_path, "get_order", {"order_id": "QB-1005"}
    )
    order = json.loads(content)

    assert order == {
        "order_id": "QB-1005",
        "customer_name": "Hina Baig",
        "phone": "0382-*****11",
        "area": "Gulistan-e-Jauhar",
        "note": "",
        "status": "out_for_delivery",
        "placed_on": "2026-12-21",
        "delivered_on": None,
        "items": [
            {
                "sku": "G-202",
                "name": "Cooking oil (5 litres)",
                "category": "grocery",
                "qty": 1,
                "price": 2900,
                "line_total": 2900,
            },
            {
                "sku": "F-101",
                "name": "Bananas (1 dozen)",
                "category": "fresh",
                "qty": 1,
                "price": 220,
                "line_total": 220,
            },
        ],
        "delivery_fee": 150,
        "total": 3270,
    }


def test_r24_c_get_order_not_found(tmp_path: Path) -> None:
    content, _, _, _, _, _ = _run_agent_tool(
        tmp_path, "get_order", {"order_id": "QB-9999"}
    )

    assert "not found" in content.lower()


def test_r24_d_find_products(tmp_path: Path) -> None:
    content, _, _, _, _, _ = _run_agent_tool(
        tmp_path, "find_products", {"query": "LED bulbs"}
    )
    products = json.loads(content)
    assert any(
        product["sku"] == "E-404"
        and product["name"] == "LED bulbs (pack of 4)"
        and product["category"] == "electronics"
        and product["price"] == 1200
        and product["in_stock"] is True
        for product in products
    )

    empty, _, _, _, _, _ = _run_agent_tool(
        tmp_path, "find_products", {"query": "nonExistent"}
    )
    assert json.loads(empty) == []


def test_r24_e_check_refund(tmp_path: Path) -> None:
    eligible_content, store, _, _, _, _ = _run_agent_tool(
        tmp_path,
        "check_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    )
    eligible = json.loads(eligible_content)
    assert eligible["eligible"] is True
    assert eligible["amount"] == 520
    assert store.list_refunds() == []

    ineligible_content, _, _, _, _, _ = _run_agent_tool(
        tmp_path,
        "check_refund",
        {"order_id": "QB-1005", "sku": "G-202", "reason": "damaged"},
    )
    ineligible = json.loads(ineligible_content)
    assert ineligible["eligible"] is False
    assert ineligible["amount"] == 0

    direct = store.issue_refund("QB-1001", "F-102", "damaged")
    assert direct["ok"] is True
    assert direct["refund_id"] == "RF-0001"


def test_r24_f_issue_refund_fail_closed(tmp_path: Path) -> None:
    from langgraph.types import Command

    from copilot.agent import build_agent

    store = _store()
    model = FakeChatModel(
        responses=[
            _tool_call(
                "issue_refund",
                {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
            ),
            "Done.",
        ]
    )
    log_path = tmp_path / "copilot.jsonl"
    agent = build_agent(model, store, log_path=log_path)
    config = {"configurable": {"thread_id": "t1"}}
    first = agent.invoke(
        {"messages": [{"role": "user", "content": "run tool"}]},
        config=config,
    )
    assert first.get("__interrupt__")
    assert store.list_refunds() == []
    assert not any(
        event.get("event") == "approval" for event in _events(log_path)
    )

    agent.invoke(
        Command(resume={"decisions": [{"type": "approve"}]}),
        config=config,
    )
    refunds = store.list_refunds()
    assert len(refunds) == 1
    assert refunds[0]["refund_id"] == "RF-0001"
    assert any(
        event.get("event") == "approval"
        and event.get("decision") == "approve"
        for event in _events(log_path)
    )


def test_r24_g_issue_refund_ineligible_fail_closed(tmp_path: Path) -> None:
    from langgraph.types import Command

    from copilot.agent import build_agent

    store = _store()
    model = FakeChatModel(
        responses=[
            _tool_call(
                "issue_refund",
                {"order_id": "QB-1005", "sku": "G-202", "reason": "damaged"},
            ),
            "Done.",
        ]
    )
    log_path = tmp_path / "copilot.jsonl"
    agent = build_agent(model, store, log_path=log_path)
    config = {"configurable": {"thread_id": "t1"}}
    first = agent.invoke(
        {"messages": [{"role": "user", "content": "run tool"}]},
        config=config,
    )
    assert first.get("__interrupt__")
    final = agent.invoke(
        Command(resume={"decisions": [{"type": "approve"}]}),
        config=config,
    )
    tool_messages = [
        message
        for message in final["messages"]
        if getattr(message, "type", "") == "tool"
    ]
    assert json.loads(tool_messages[-1].content)["ok"] is False
    assert store.list_refunds() == []
    direct = store.issue_refund("QB-1001", "F-102", "damaged")
    assert direct.get("refund_id") == "RF-0001"


def test_r24_h_create_ticket(tmp_path: Path) -> None:
    content, store, _, _, _, _ = _run_agent_tool(
        tmp_path,
        "create_ticket",
        {
            "summary": "Rider was rude",
            "category": "complaint",
            "priority": "normal",
        },
    )
    result = json.loads(content)

    assert result == {"ok": True, "ticket_id": "T-0001"}
    assert store.list_tickets()[0]["ticket_id"] == "T-0001"


def test_r24_i_ticket_summary_bounds(tmp_path: Path) -> None:
    one_char, _, _, _, _, _ = _run_agent_tool(
        tmp_path / "one",
        "create_ticket",
        {"summary": "x", "category": "other", "priority": "low"},
    )
    assert json.loads(one_char)["ticket_id"] == "T-0001"

    exactly_200, _, _, _, _, _ = _run_agent_tool(
        tmp_path / "two",
        "create_ticket",
        {"summary": "x" * 200, "category": "other", "priority": "low"},
    )
    assert json.loads(exactly_200)["ticket_id"] == "T-0001"

    too_long_path = tmp_path / "three"
    too_long, store, _, _, _, _ = _run_agent_tool(
        too_long_path,
        "create_ticket",
        {"summary": "x" * 201, "category": "other", "priority": "low"},
    )
    assert json.loads(too_long)["ok"] is False
    assert store.list_tickets() == []
    next_ticket = store.create_ticket("ok", "other", "low")
    assert next_ticket["ticket_id"] == "T-0001"


def test_r24_j_ticket_validation_refusals(tmp_path: Path) -> None:
    cases = [
        {"summary": "ok", "category": "bad", "priority": "low"},
        {"summary": "ok", "category": "other", "priority": "bad"},
        {
            "summary": "ok",
            "category": "other",
            "priority": "low",
            "order_id": "QB-9999",
        },
    ]
    for index, args in enumerate(cases):
        content, store, _, _, log_path, _ = _run_agent_tool(
            tmp_path / f"case-{index}", "create_ticket", args
        )
        assert json.loads(content)["ok"] is False
        assert store.list_tickets() == []
        assert not any(
            event.get("event") == "error" for event in _events(log_path)
        )


def test_r24_k_tool_descriptions(tmp_path: Path) -> None:
    from copilot.agent import build_agent

    model = FakeChatModel(responses=["ok"])
    agent = build_agent(
        model, _store(), log_path=tmp_path / "copilot.jsonl"
    )
    tools = agent.nodes["tools"].bound._tools_by_name

    expected_inputs = {
        "get_order": ["order_id"],
        "find_products": ["query"],
        "check_refund": ["order_id", "sku", "reason"],
        "issue_refund": ["order_id", "sku", "reason"],
        "create_ticket": ["summary", "category", "priority", "order_id"],
    }
    for name, inputs in expected_inputs.items():
        description = tools[name].description
        assert isinstance(description, str)
        assert description.strip() != ""
        for input_name in inputs:
            assert input_name in description


def test_r24_l_cancel_uses_ticket_instruction(tmp_path: Path) -> None:
    from copilot.agent import TOOL_NAMES

    prompt = _system_prompt(tmp_path).lower()

    assert "create_ticket" in TOOL_NAMES
    assert all("cancel" not in name for name in TOOL_NAMES)
    assert "cancel" in prompt
    assert "ticket" in prompt


def test_r25_a_to_j_policy_and_behaviour_instructions(
    tmp_path: Path,
) -> None:
    prompt = _system_prompt(tmp_path)
    lower = prompt.lower()
    policy = (_REPO / "data" / "policies.md").read_text(encoding="utf-8")

    assert policy.strip() in prompt
    for phrase in (
        "9:00 AM to 9:00 PM",
        "same day",
        "next day",
        "Rs 150",
        "Rs 5,000",
        "placed, packed, out_for_delivery, delivered, cancelled",
        "Cash on delivery, or card on delivery",
        "one item line at a time",
        "damaged, wrong item, missing, expired, not working, changed mind",
        "within 1 day",
        "within 7 days",
        "delivery fee is not refunded",
        "3 to 5 working days",
        "9:00 AM to 11:00 PM",
        "24 hours",
    ):
        assert phrase in prompt

    assert "2026-12-21" in prompt
    assert "use a tool for every order fact" in lower
    assert "never invent" in lower
    assert "check_refund" in lower
    assert "staff approval" in lower
    assert "english" in lower
    assert "urdu" in lower
    assert "roman urdu" in lower
    assert "quickbasket" in lower
    assert "redirect" in lower
    assert "create a support ticket" in lower
    assert "cannot solve" in lower
    assert "card numbers" in lower
    assert "pins" in lower
    assert "passwords" in lower
    assert "placed orders can be cancelled" in lower
    assert "staff cancel" in lower
    assert "ticket" in lower


def test_r29_a_to_e_model_injection_and_no_hardcoding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import copilot.agent as agent_module
    import copilot.config as config

    source = Path(agent_module.__file__).read_text(encoding="utf-8")
    lowered = source.lower()
    assert "google_genai" not in lowered
    assert "gemini" not in lowered
    assert "temperature" not in lowered
    assert "GOOGLE_API_KEY" not in source
    assert "init_chat_model" not in source

    monkeypatch.setattr(
        config,
        "get_model",
        lambda: (_ for _ in ()).throw(AssertionError("must not create model")),
    )

    from copilot.agent import build_agent

    model = FakeChatModel(responses=["supplied model reply"])
    agent = build_agent(
        model, _store(), log_path=tmp_path / "copilot.jsonl"
    )
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "hi"}]},
        config={"configurable": {"thread_id": "t1"}},
    )

    assert result["messages"][-1].content == "supplied model reply"
    assert model.received_messages

    monkeypatch.undo()
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("MODEL", raising=False)
    with pytest.raises(ValueError) as error:
        config.get_model()
    assert "missing" in str(error.value).lower()

def _joined_messages(messages: list[Any]) -> str:
    parts: list[str] = []
    for message in messages:
        content = getattr(message, "content", message)
        parts.append(content if isinstance(content, str) else str(content))
    return "\n".join(parts)


def test_r26_a_same_thread_memory(tmp_path: Path) -> None:
    from copilot.agent import build_agent

    store = _store()
    model = FakeChatModel(
        responses=[
            _tool_call("get_order", {"order_id": "qb1005"}),
            "Order QB-1005 is out for delivery.",
            "It had G-202 and F-101.",
        ]
    )
    agent = build_agent(
        model, store, log_path=tmp_path / "copilot.jsonl"
    )
    config = {"configurable": {"thread_id": "thread-A"}}

    agent.invoke(
        {"messages": [{"role": "user", "content": "Where is qb1005?"}]},
        config=config,
    )
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "And what was in it?"}]},
        config=config,
    )

    assert result["messages"][-1].content == "It had G-202 and F-101."
    assert len(model.received_messages) == 3
    follow_up = _joined_messages(model.received_messages[-1])
    assert "And what was in it?" in follow_up
    assert "G-202" in follow_up
    assert "F-101" in follow_up
    assert "QB-1005" in follow_up


def test_r26_b_thread_isolation(tmp_path: Path) -> None:
    from copilot.agent import build_agent

    model = FakeChatModel(responses=["answer for A", "answer for B"])
    agent = build_agent(
        model, _store(), log_path=tmp_path / "copilot.jsonl"
    )

    agent.invoke(
        {"messages": [{"role": "user", "content": "ALPHA-ONLY-MESSAGE"}]},
        config={"configurable": {"thread_id": "thread-A"}},
    )
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "BETA-MESSAGE"}]},
        config={"configurable": {"thread_id": "thread-B"}},
    )

    assert result["messages"][-1].content == "answer for B"
    first_call = _joined_messages(model.received_messages[0])
    second_call = _joined_messages(model.received_messages[1])
    assert "ALPHA-ONLY-MESSAGE" in first_call
    assert "ALPHA-ONLY-MESSAGE" not in second_call
    assert "BETA-MESSAGE" in second_call


def test_r26_d_two_instances_isolated(tmp_path: Path) -> None:
    from copilot.agent import build_agent

    store_one = _store()
    store_two = _store()
    model_one = FakeChatModel(
        responses=[
            _tool_call(
                "create_ticket",
                {
                    "summary": "First instance issue",
                    "category": "other",
                    "priority": "low",
                },
            ),
            "Ticket T-0001 created.",
        ]
    )
    model_two = FakeChatModel(responses=["Hello from second instance."])
    agent_one = build_agent(
        model_one, store_one, log_path=tmp_path / "one.jsonl"
    )
    agent_two = build_agent(
        model_two, store_two, log_path=tmp_path / "two.jsonl"
    )

    agent_one.invoke(
        {"messages": [{"role": "user", "content": "AGENT-ONE-ONLY"}]},
        config={"configurable": {"thread_id": "shared"}},
    )
    result_two = agent_two.invoke(
        {"messages": [{"role": "user", "content": "Hello two"}]},
        config={"configurable": {"thread_id": "shared"}},
    )

    assert len(store_one.list_tickets()) == 1
    assert store_two.list_tickets() == []
    assert result_two["messages"][-1].content == "Hello from second instance."
    second_call = _joined_messages(model_two.received_messages[0])
    assert "AGENT-ONE-ONLY" not in second_call
    assert "First instance issue" not in second_call


def test_r26_e_caller_checkpointer_used(tmp_path: Path) -> None:
    from langgraph.checkpoint.memory import InMemorySaver

    from copilot.agent import build_agent

    checkpointer_one = InMemorySaver()
    checkpointer_two = InMemorySaver()
    store = _store()

    model_one = FakeChatModel(responses=["noted", "again"])
    agent_one = build_agent(
        model_one,
        store,
        checkpointer=checkpointer_one,
        log_path=tmp_path / "one.jsonl",
    )
    config = {"configurable": {"thread_id": "shared-thread"}}
    agent_one.invoke(
        {"messages": [{"role": "user", "content": "Remember TOKEN-AAA"}]},
        config=config,
    )
    agent_one.invoke(
        {"messages": [{"role": "user", "content": "What did I say?"}]},
        config=config,
    )
    assert "TOKEN-AAA" in _joined_messages(model_one.received_messages[1])

    model_same = FakeChatModel(responses=["continued"])
    agent_same = build_agent(
        model_same,
        store,
        checkpointer=checkpointer_one,
        log_path=tmp_path / "same.jsonl",
    )
    agent_same.invoke(
        {"messages": [{"role": "user", "content": "Continue"}]},
        config=config,
    )
    assert "TOKEN-AAA" in _joined_messages(model_same.received_messages[0])

    model_other = FakeChatModel(responses=["fresh"])
    agent_other = build_agent(
        model_other,
        store,
        checkpointer=checkpointer_two,
        log_path=tmp_path / "other.jsonl",
    )
    agent_other.invoke(
        {"messages": [{"role": "user", "content": "Hello"}]},
        config=config,
    )
    assert "TOKEN-AAA" not in _joined_messages(
        model_other.received_messages[0]
    )


class _BrokenStore:
    def __init__(
        self, delegate: Any, method_name: str, message: str
    ) -> None:
        self._delegate = delegate
        self._method_name = method_name
        self._message = message

    def __getattr__(self, name: str) -> Any:
        if name == self._method_name:

            def broken(*args: Any, **kwargs: Any) -> Any:
                raise RuntimeError(self._message)

            return broken
        return getattr(self._delegate, name)


def test_r28_a_to_e_tool_exception_graceful_and_logged(
    tmp_path: Path,
) -> None:
    from langchain_core.messages import ToolMessage

    from copilot.agent import build_agent

    secret_phone = "0300-1234567"
    secret_key = "AIzaSyA1234567890abcdef"
    wrapped_store = _BrokenStore(
        _store(),
        "get_order",
        f"database failed for {secret_phone} key {secret_key}",
    )
    model = FakeChatModel(
        responses=[
            _tool_call("get_order", {"order_id": "QB-1005"}),
            (
                "I'm sorry, something went wrong. Would you like me to "
                "create a support ticket?"
            ),
            "Next turn works.",
        ]
    )
    log_path = tmp_path / "copilot.jsonl"
    agent = build_agent(model, wrapped_store, log_path=log_path)
    config = {"configurable": {"thread_id": "r28-thread"}}

    first = agent.invoke(
        {"messages": [{"role": "user", "content": "Where is QB-1005?"}]},
        config=config,
    )
    assert first["messages"][-1].content == (
        "I'm sorry, something went wrong. Would you like me to create a "
        "support ticket?"
    )
    tool_messages = [
        message
        for message in first["messages"]
        if isinstance(message, ToolMessage)
    ]
    assert len(tool_messages) == 1
    safe_content = tool_messages[0].content
    assert "Apologise" in safe_content
    assert "ticket" in safe_content
    assert secret_phone not in safe_content
    assert secret_key not in safe_content
    assert "Traceback" not in safe_content

    prompt = model.received_messages[0][0].content.lower()
    assert "apolog" in prompt
    assert "offer to create a support ticket" in prompt

    events = _events(log_path)
    tool_events = [
        event for event in events if event.get("event") == "tool_call"
    ]
    assert len(tool_events) == 1
    call_event = tool_events[0]
    assert call_event["level"] == "INFO"
    assert call_event["tool"] == "get_order"
    assert call_event["args"] == {"order_id": "QB-1005"}
    assert call_event["ok"] is False
    assert call_event["ms"] >= 0
    assert call_event["thread_id"] == "r28-thread"

    error_events = [
        event for event in events if event.get("event") == "error"
    ]
    assert len(error_events) == 1
    error_event = error_events[0]
    assert error_event["level"] == "ERROR"
    assert error_event["where"] == "get_order"
    assert error_event["thread_id"] == "r28-thread"
    assert "[PHONE]" in error_event["error"]
    assert "[REDACTED]" in error_event["error"]

    raw_log = log_path.read_text(encoding="utf-8")
    assert secret_phone not in raw_log
    assert secret_key not in raw_log
    assert "Traceback" not in raw_log
    assert all(
        event.get("thread_id") == "r28-thread" for event in events
    )
    assert not any(
        event.get("event") == "approval" for event in events
    )
    assert wrapped_store.list_tickets() == []

    second = agent.invoke(
        {"messages": [{"role": "user", "content": "Next question"}]},
        config=config,
    )
    assert second["messages"][-1].content == "Next turn works."
    assert wrapped_store.list_tickets() == []


def test_r28_f_readonly_empty_is_success(tmp_path: Path) -> None:
    cases = [
        ("get_order", {"order_id": "QB-9999"}),
        ("find_products", {"query": "nonExistent"}),
        ("check_refund", {"order_id": "QB-1005", "sku": "G-202", "reason": "damaged"}),
    ]
    for index, (tool_name, args) in enumerate(cases):
        sub_path = tmp_path / f"case-{index}"
        content, _, _, _, log_path, _ = _run_agent_tool(
            sub_path, tool_name, args
        )
        events = _events(log_path)
        calls = [
            event for event in events if event.get("event") == "tool_call"
        ]
        assert len(calls) == 1
        assert calls[0]["tool"] == tool_name
        assert calls[0]["ok"] is True
        assert calls[0]["ms"] >= 0
        assert not any(
            event.get("event") == "error" for event in events
        )
        if tool_name == "find_products":
            assert json.loads(content) == []
        if tool_name == "check_refund":
            assert json.loads(content)["eligible"] is False


def test_r28_g_business_refusal_false_no_error(tmp_path: Path) -> None:
    from langgraph.types import Command

    from copilot.agent import build_agent

    content, store, _, _, log_path, _ = _run_agent_tool(
        tmp_path / "case-0",
        "create_ticket",
        {"summary": "ok", "category": "bad", "priority": "low"},
    )
    assert json.loads(content)["ok"] is False
    events = _events(log_path)
    calls = [
        event for event in events if event.get("event") == "tool_call"
    ]
    assert len(calls) == 1
    assert calls[0]["tool"] == "create_ticket"
    assert calls[0]["ok"] is False
    assert calls[0]["ms"] >= 0
    assert not any(event.get("event") == "error" for event in events)
    assert not any(
        event.get("event") == "approval" for event in events
    )
    assert store.list_tickets() == []

    refund_store = _store()
    refund_model = FakeChatModel(
        responses=[
            _tool_call(
                "issue_refund",
                {"order_id": "QB-1005", "sku": "G-202", "reason": "damaged"},
            ),
            "Done.",
        ]
    )
    refund_log = tmp_path / "case-1" / "copilot.jsonl"
    refund_agent = build_agent(
        refund_model, refund_store, log_path=refund_log
    )
    config = {"configurable": {"thread_id": "t1"}}
    first = refund_agent.invoke(
        {"messages": [{"role": "user", "content": "run tool"}]},
        config=config,
    )
    final = refund_agent.invoke(
        Command(resume={"decisions": [{"type": "approve"}]})
        if first.get("__interrupt__")
        else {"messages": []},
        config=config,
    )
    tool_messages = [
        message
        for message in final["messages"]
        if getattr(message, "type", "") == "tool"
    ]
    assert json.loads(tool_messages[-1].content)["ok"] is False
    events = _events(refund_log)
    calls = [
        event for event in events if event.get("event") == "tool_call"
    ]
    assert len(calls) == 1
    assert calls[0]["tool"] == "issue_refund"
    assert calls[0]["ok"] is False
    assert calls[0]["ms"] >= 0
    assert not any(event.get("event") == "error" for event in events)
    assert any(
        event.get("event") == "approval"
        and event.get("decision") == "approve"
        for event in events
    )
    assert refund_store.list_refunds() == []


def test_l3_i_one_message_in_and_out_per_turn(tmp_path: Path) -> None:
    from copilot.logs import summarize_logs

    _, _, _, _, log_path, _ = _run_agent_tool(
        tmp_path,
        "get_order",
        {"order_id": "QB-1005"},
        final="Order QB-1005 is out for delivery.",
    )
    summary = summarize_logs(log_path)
    events = _events(log_path)

    assert summary["messages_in"] == 1
    assert summary["messages_out"] == 1
    assert len([e for e in events if e["event"] == "message_in"]) == 1
    assert len([e for e in events if e["event"] == "message_out"]) == 1
    message_out = next(
        event for event in events if event["event"] == "message_out"
    )
    assert message_out["level"] == "INFO"
    assert "Order QB-1005 is out for delivery." in message_out["text"]


def test_l5_g_tool_exception_error_event(tmp_path: Path) -> None:
    from copilot.agent import build_agent

    secret_token = "sk-1234567890abcdef"
    wrapped_store = _BrokenStore(
        _store(),
        "find_products",
        f"lookup failed with token {secret_token}",
    )
    model = FakeChatModel(
        responses=[
            _tool_call("find_products", {"query": "milk"}),
            "Sorry, the product search failed. Would you like a ticket?",
        ]
    )
    log_path = tmp_path / "copilot.jsonl"
    agent = build_agent(model, wrapped_store, log_path=log_path)
    agent.invoke(
        {"messages": [{"role": "user", "content": "Find milk"}]},
        config={"configurable": {"thread_id": "l5-thread"}},
    )

    events = _events(log_path)
    calls = [
        event for event in events if event.get("event") == "tool_call"
    ]
    errors = [
        event for event in events if event.get("event") == "error"
    ]
    assert len(calls) == 1
    assert calls[0]["tool"] == "find_products"
    assert calls[0]["ok"] is False
    assert calls[0]["ms"] >= 0
    assert len(errors) == 1
    assert errors[0]["level"] == "ERROR"
    assert errors[0]["where"] == "find_products"
    assert "[REDACTED]" in errors[0]["error"]
    assert secret_token not in log_path.read_text(encoding="utf-8")


def test_l5_h_one_tool_call_event_per_invocation(
    tmp_path: Path,
) -> None:
    _, _, _, _, log_path, _ = _run_agent_tool(
        tmp_path, "find_products", {"query": "milk"}
    )
    events = _events(log_path)
    calls = [
        event for event in events if event.get("event") == "tool_call"
    ]
    assert len(calls) == 1
    assert calls[0]["tool"] == "find_products"
    assert not any(event.get("event") == "error" for event in events)


def test_l5_f_tool_args_masked_and_non_negative_ms(
    tmp_path: Path,
) -> None:
    _run_agent_tool(
        tmp_path, "get_order", {"order_id": "0300-1234567"}
    )
    log_info = tmp_path / "copilot.jsonl"
    events = _events(log_info)
    calls = [
        event for event in events if event.get("event") == "tool_call"
    ]
    assert len(calls) == 1
    assert calls[0]["args"]["order_id"] == "[PHONE]"
    assert calls[0]["ms"] >= 0
    assert "0300-1234567" not in log_info.read_text(encoding="utf-8")


def _run_chat_cli(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    responses: list[Any],
    inputs: list[str],
    store: Any = None,
) -> tuple[int, Any, Path]:
    import builtins

    import copilot.cli as cli

    model = FakeChatModel(responses=responses)
    active_store = store if store is not None else _store()
    monkeypatch.setattr(cli, "get_model", lambda: model)
    monkeypatch.setattr(cli, "Store", lambda: active_store)
    log_path = tmp_path / "copilot.jsonl"
    monkeypatch.setattr(cli, "_LOG_PATH", log_path)
    iterator = iter(inputs)

    def fake_input(prompt: str = "") -> str:
        del prompt
        try:
            return next(iterator)
        except StopIteration as error:
            raise EOFError from error

    monkeypatch.setattr(builtins, "input", fake_input)
    code = cli.main(["chat"])
    return code, model, log_path


def test_r27_a_to_e_cli_chat_reply_progress_post_check(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import copilot.cli as cli
    from langchain_core.messages import AIMessage

    calls: list[str] = []

    def check(reply: str) -> str:
        calls.append(reply)
        return "CHECKED: " + reply

    monkeypatch.setattr(cli, "_post_run_check", check)
    intermediate = AIMessage(
        content="HIDDEN-INTERMEDIATE",
        tool_calls=[
            {
                "name": "get_order",
                "args": {"order_id": "QB-1005"},
                "id": "call_1",
                "type": "tool_call",
            }
        ],
    )
    code, model, _ = _run_chat_cli(
        monkeypatch,
        tmp_path,
        responses=[
            intermediate,
            "Order QB-1005 is out for delivery.",
        ],
        inputs=["where is qb1005?", "exit"],
    )
    output = capsys.readouterr().out

    assert code == 0
    assert calls == ["Order QB-1005 is out for delivery."]
    assert "CHECKED: Order QB-1005 is out for delivery." in output
    assert output.count("Order QB-1005 is out for delivery.") == 1
    assert "Using tool: get_order" in output
    assert output.index("Using tool: get_order") < output.index(
        "Order QB-1005 is out for delivery."
    )
    assert "HIDDEN-INTERMEDIATE" not in output
    assert "Hina Baig" not in output
    assert "3270" not in output
    assert "Traceback" not in output
    assert len(model.received_messages) == 2


def test_r27_f_g_i_new_exit_empty_and_urdu(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    urdu_reply = "آپ کا آرڈر راستے میں ہے۔"
    code, model, log_path = _run_chat_cli(
        monkeypatch,
        tmp_path,
        responses=["First reply", urdu_reply],
        inputs=[
            "",
            "   ",
            "first question",
            "new",
            "second question",
            "exit",
        ],
    )
    output = capsys.readouterr().out

    assert code == 0
    assert "First reply" in output
    assert urdu_reply in output
    assert "Traceback" not in output
    assert len(model.received_messages) == 2
    assert "first question" in _joined_messages(
        model.received_messages[0]
    )
    assert "first question" not in _joined_messages(
        model.received_messages[1]
    )
    assert "second question" in _joined_messages(
        model.received_messages[1]
    )
    events = _events(log_path)
    message_in_threads = [
        event["thread_id"]
        for event in events
        if event.get("event") == "message_in"
    ]
    assert len(message_in_threads) == 2
    assert message_in_threads[0] != message_in_threads[1]


def test_r27_h_eof_and_interrupt_end_cleanly(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import builtins

    import copilot.cli as cli

    model = FakeChatModel(responses=["never used"])
    monkeypatch.setattr(cli, "get_model", lambda: model)
    monkeypatch.setattr(cli, "Store", lambda: _store())
    monkeypatch.setattr(cli, "_LOG_PATH", tmp_path / "copilot.jsonl")

    def raise_eof(prompt: str = "") -> str:
        del prompt
        raise EOFError

    monkeypatch.setattr(builtins, "input", raise_eof)
    eof_code = cli.main(["chat"])
    eof_output = capsys.readouterr().out
    assert eof_code == 0
    assert "Traceback" not in eof_output

    def raise_interrupt(prompt: str = "") -> str:
        del prompt
        raise KeyboardInterrupt

    monkeypatch.setattr(builtins, "input", raise_interrupt)
    interrupt_code = cli.main(["chat"])
    interrupt_output = capsys.readouterr().out
    assert interrupt_code == 0
    assert "Traceback" not in interrupt_output
    assert model.received_messages == []


def test_r26_c_and_f_new_chat_fresh_history_keeps_store(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    store = _store()
    code, model, log_path = _run_chat_cli(
        monkeypatch,
        tmp_path,
        responses=[
            _tool_call(
                "create_ticket",
                {
                    "summary": "Earlier issue",
                    "category": "complaint",
                    "priority": "normal",
                },
            ),
            "Ticket T-0001 created.",
            "Fresh reply.",
        ],
        inputs=["create a ticket please", "new", "hello again", "exit"],
        store=store,
    )

    assert code == 0
    assert [ticket["ticket_id"] for ticket in store.list_tickets()] == [
        "T-0001"
    ]
    fresh_call = _joined_messages(model.received_messages[-1])
    assert "create a ticket please" not in fresh_call
    assert "Earlier issue" not in fresh_call
    assert "hello again" in fresh_call
    events = _events(log_path)
    threads = {
        event["thread_id"]
        for event in events
        if event.get("event") == "message_in"
    }
    assert len(threads) == 2


def test_r29_d_missing_config_chat_stops_clearly(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import builtins

    import copilot.cli as cli

    def missing_model() -> Any:
        raise ValueError("GOOGLE_API_KEY is missing. Check your .env file.")

    def unexpected_store() -> Any:
        raise AssertionError("store must not be built when config is missing")

    def unexpected_input(prompt: str = "") -> str:
        del prompt
        raise AssertionError("input must not be read when config is missing")

    monkeypatch.setattr(cli, "get_model", missing_model)
    monkeypatch.setattr(cli, "Store", unexpected_store)
    monkeypatch.setattr(cli, "_LOG_PATH", tmp_path / "copilot.jsonl")
    monkeypatch.setattr(builtins, "input", unexpected_input)

    code = cli.main(["chat"])
    output = capsys.readouterr().out

    assert code != 0
    assert "GOOGLE_API_KEY is missing" in output
    assert "Traceback" not in output
