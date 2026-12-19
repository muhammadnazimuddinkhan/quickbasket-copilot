import argparse
import json
from pathlib import Path
from typing import Any, Sequence
from uuid import uuid4

from langchain_core.messages import AIMessage

from copilot.agent import _message_text, build_agent
from copilot.config import get_model
from copilot.logs import _sanitize_value, summarize_logs
from copilot.store import Store

_LOG_PATH = Path("logs") / "copilot.jsonl"
_SUMMARY_ORDER: tuple[str, ...] = (
    "messages_in",
    "messages_out",
    "tool_calls",
    "tool_errors",
    "blocked",
    "refunds_approved",
    "refunds_rejected",
    "errors",
)
_DETAIL_KEYS: tuple[str, ...] = (
    "tool",
    "decision",
    "rule",
    "ticket_id",
    "where",
    "error",
    "reason",
    "ok",
    "ms",
    "chars",
)


def _positive_int(value: str) -> int:
    """Parse a positive integer argument."""
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "must be a positive integer"
        ) from error
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def _read_lines(path: Path) -> list[str]:
    """Return non-empty raw log lines, or an empty list when missing."""
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as handle:
        return [line.rstrip("\n") for line in handle if line.strip()]


def _format_event(event: dict[str, Any]) -> str:
    """Format one masked log event for terminal display."""
    parts = [
        str(event.get("time", "?")),
        str(event.get("level", "?")),
        str(event.get("event", "?")),
        f"thread={event.get('thread_id', '-')}",
    ]
    details: list[str] = []
    if "text" in event:
        details.append(f"text={event['text']}")
    for key in _DETAIL_KEYS:
        if key in event:
            details.append(f"{key}={event[key]}")
    if "args" in event:
        args_text = json.dumps(event["args"], ensure_ascii=False)
        details.append(f"args={args_text}")
    if details:
        parts.append(" ".join(details))
    return " | ".join(parts)


def _run_logs(last: int | None) -> int:
    """Show the log summary or the last requested log lines."""
    if last is None:
        summary = summarize_logs(_LOG_PATH)
        if not _LOG_PATH.exists():
            print("No log file found. Showing zero counts.")
        print("Log summary:")
        for key in _SUMMARY_ORDER:
            print(f"  {key}: {summary[key]}")
        return 0

    lines = _read_lines(_LOG_PATH)
    if not lines:
        print("No log entries found.")
        return 0

    for raw in lines[-last:]:
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            print("[unreadable entry]")
            continue
        if not isinstance(data, dict):
            print("[unreadable entry]")
            continue
        print(_format_event(_sanitize_value(data)))
    return 0


def _post_run_check(reply: str) -> str:
    """Run post-run checks on the final reply before displaying it."""
    return reply


def _collect_turn(agent: Any, message: str, thread_id: str) -> str | None:
    """Run one chat turn, print tool names and return the final reply."""
    reply: str | None = None
    config = {"configurable": {"thread_id": thread_id}}
    for chunk in agent.stream(
        {"messages": [{"role": "user", "content": message}]},
        config=config,
        stream_mode="updates",
    ):
        if not isinstance(chunk, dict):
            continue
        for update in chunk.values():
            if not isinstance(update, dict):
                continue
            messages = update.get("messages")
            if not isinstance(messages, list):
                continue
            for item in messages:
                if not isinstance(item, AIMessage):
                    continue
                tool_calls = getattr(item, "tool_calls", []) or []
                if tool_calls:
                    for tool_call in tool_calls:
                        if not isinstance(tool_call, dict):
                            continue
                        name = tool_call.get("name")
                        if isinstance(name, str) and name:
                            print(f"Using tool: {name}")
                else:
                    reply = _message_text(item.content)
    return reply


def _run_chat() -> int:
    """Run the interactive support chat in the terminal."""
    try:
        model = get_model()
    except ValueError as error:
        print(str(error))
        return 1

    store = Store()
    agent = build_agent(model, store, log_path=_LOG_PATH)
    thread_id = str(uuid4())

    print("QuickBasket Support Copilot")
    print("Type 'new' for a new chat or 'exit' to quit.")

    while True:
        try:
            raw_message = input("You: ")
        except (EOFError, KeyboardInterrupt):
            print()
            print("Chat ended.")
            return 0

        message = raw_message.strip()
        if not message:
            continue
        command = message.lower()
        if command == "exit":
            print("Chat ended.")
            return 0
        if command == "new":
            thread_id = str(uuid4())
            print("Started a new chat.")
            continue

        try:
            reply = _collect_turn(agent, message, thread_id)
        except KeyboardInterrupt:
            print()
            print("Chat interrupted.")
            return 0
        except Exception:
            print(
                "The chat could not continue because of an internal error."
            )
            return 1

        if reply is None:
            reply = "No reply was produced."
        print(_post_run_check(reply))


def main(argv: Sequence[str] | None = None) -> int:
    """Run the QuickBasket copilot command line interface."""
    parser = argparse.ArgumentParser(
        prog="copilot.cli",
        description="QuickBasket Support Copilot command line interface.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    subcommands.add_parser(
        "chat", help="Start an interactive support chat."
    )
    logs_parser = subcommands.add_parser(
        "logs", help="Show the log summary or recent log lines."
    )
    logs_parser.add_argument(
        "--last",
        type=_positive_int,
        default=None,
        metavar="N",
        help="Show the last N log entries.",
    )

    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "logs":
        return _run_logs(args.last)
    if args.command == "chat":
        return _run_chat()

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
