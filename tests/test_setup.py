import json
from pathlib import Path

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from copilot.config import store_today
from tests.fakes import FakeChatModel


def test_S7_data_files_load() -> None:
    """Verify the provided store data."""

    data_dir = Path(__file__).resolve().parents[1] / "data"

    orders = json.loads(
        (data_dir / "orders.json").read_text(encoding="utf-8")
    )

    products = json.loads(
        (data_dir / "products.json").read_text(encoding="utf-8")
    )

    assert len(orders) == 25
    assert len(products) == 20


def test_S7_fake_model_calls_tool() -> None:
    """Verify that the fake model works inside an agent."""

    @tool
    def greet(name: str) -> str:
        """Return a greeting for the supplied name."""
        return f"Hello, {name}!"

    model = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "greet",
                        "args": {"name": "QuickBasket"},
                        "id": "call_1",
                        "type": "tool_call",
                    }
                ],
            ),
            "Greeting completed.",
        ]
    )

    agent = create_agent(
        model=model,
        tools=[greet],
    )

    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "Greet QuickBasket",
                }
            ]
        }
    )

    messages = result["messages"]

    assert any(
        isinstance(message, ToolMessage)
        and message.content == "Hello, QuickBasket!"
        for message in messages
    )

    assert messages[-1].content == "Greeting completed."
    assert len(model.received_messages) == 2


def test_S7_settings_from_environment(monkeypatch) -> None:
    """Verify that settings come from the environment."""

    monkeypatch.setenv("STORE_TODAY", "2026-12-25")

    assert store_today() == "2026-12-25"