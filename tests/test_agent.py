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
    content, store, _, _, log_path, _ = _run_agent_tool(
        tmp_path,
        "issue_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    )
    result = json.loads(content)

    assert result["ok"] is False
    assert store.list_refunds() == []
    events = _events(log_path)
    assert not any(event.get("event") == "approval" for event in events)

    direct = store.issue_refund("QB-1001", "F-102", "damaged")
    assert direct["ok"] is True
    assert direct["refund_id"] == "RF-0001"


def test_r24_g_issue_refund_ineligible_fail_closed(tmp_path: Path) -> None:
    content, store, _, _, _, _ = _run_agent_tool(
        tmp_path,
        "issue_refund",
        {"order_id": "QB-1005", "sku": "G-202", "reason": "damaged"},
    )

    assert json.loads(content)["ok"] is False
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
