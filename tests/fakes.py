from typing import Any, Sequence

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field


class FakeChatModel(BaseChatModel):
    """Offline chat model with scripted responses."""

    responses: list[str | AIMessage] = Field(
        default_factory=list
    )

    received_messages: list[list[BaseMessage]] = Field(
        default_factory=list
    )

    @property
    def _llm_type(self) -> str:
        return "quickbasket-fake"

    def bind_tools(
        self,
        tools: Sequence[Any],
        **kwargs: Any,
    ) -> Any:
        """Allow the fake model to work with create_agent."""
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Return the next scripted response."""

        self.received_messages.append(list(messages))

        if not self.responses:
            raise RuntimeError(
                "No scripted fake model responses remaining."
            )

        response = self.responses.pop(0)

        if isinstance(response, str):
            response = AIMessage(content=response)

        return ChatResult(
            generations=[
                ChatGeneration(message=response)
            ]
        )