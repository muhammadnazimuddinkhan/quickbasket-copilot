import copy
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest


def _read_events(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_l1_a_jsonl_one_object_per_line(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    log_event(log_path, "message_in", text="one", chars=3, thread_id="t1")
    log_event(log_path, "message_in", text="two", chars=3, thread_id="t1")
    log_event(log_path, "message_in", text="three", chars=5, thread_id="t1")

    lines = log_path.read_text(encoding="utf-8").splitlines()

    assert len(lines) == 3
    for line in lines:
        assert isinstance(json.loads(line), dict)


def test_l1_b_creates_parent_folder(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "nested" / "deeper" / "copilot.jsonl"
    log_event(log_path, "message_in", text="hello", chars=5, thread_id="t1")

    assert log_path.exists()
    assert len(_read_events(log_path)) == 1


def test_l1_c_urdu_utf8_preserved(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    text = "میرا آرڈر کہاں ہے؟"
    log_event(log_path, "message_in", text=text, chars=len(text), thread_id="t1")

    raw = log_path.read_text(encoding="utf-8")
    events = _read_events(log_path)

    assert text in raw
    assert events[0]["text"] == text


def test_l1_d_returns_sanitized_event(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    returned = log_event(
        log_path, "message_in", text="call 0300-1234567", chars=18, thread_id="t1"
    )

    assert isinstance(returned, dict)
    assert returned == _read_events(log_path)[0]
    assert returned["text"] == "call [PHONE]"


def test_l2_a_chat_event_required_fields(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path, "message_in", text="hello", chars=5, thread_id="thread-1"
    )

    assert datetime.fromisoformat(event["time"])
    assert event["level"] == "INFO"
    assert event["event"] == "message_in"
    assert event["thread_id"] == "thread-1"


def test_l2_b_chat_events_have_thread_id(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    chat_events = [
        log_event(log_path, "message_in", text="hi", chars=2, thread_id="t1"),
        log_event(
            log_path,
            "message_out",
            text="hello",
            thread_id="t1",
        ),
        log_event(
            log_path,
            "tool_call",
            tool="get_order",
            args={"order_id": "QB-1001"},
            ok=True,
            ms=3,
            thread_id="t1",
        ),
        log_event(
            log_path,
            "approval",
            tool="issue_refund",
            decision="approve",
            reason="ok",
            thread_id="t1",
        ),
        log_event(
            log_path,
            "guardrail_blocked",
            rule="jailbreak",
            text="bad",
            thread_id="t1",
        ),
        log_event(log_path, "prompt_leak_blocked", thread_id="t1"),
        log_event(log_path, "chat_flagged", ticket_id="T-0001", thread_id="t1"),
        log_event(
            log_path,
            "error",
            where="get_order",
            error="safe",
            thread_id="t1",
        ),
    ]

    for event in chat_events:
        assert event["thread_id"] == "t1"


def test_l2_c_non_chat_event_may_omit_thread(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "error",
        level="ERROR",
        where="startup",
        error="no model",
    )

    assert "thread_id" not in event
    assert event["level"] == "ERROR"


def test_l3_a_message_in_masks_and_counts_chars(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "message_in",
        text="My number is 0300-1234567",
        chars=25,
        thread_id="t1",
    )

    assert event["level"] == "INFO"
    assert event["text"] == "My number is [PHONE]"
    assert event["chars"] == 25


def test_l3_b_message_out_masks(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "message_out",
        text="Call 0300-1234567",
        thread_id="t1",
    )

    assert event["level"] == "INFO"
    assert event["text"] == "Call [PHONE]"


def test_l3_c_tool_call_fields(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "tool_call",
        tool="get_order",
        args={"order_id": "QB-1005", "phone": "0300-1234567"},
        ok=True,
        ms=12,
        thread_id="t1",
    )

    assert event["level"] == "INFO"
    assert event["tool"] == "get_order"
    assert event["args"] == {"order_id": "QB-1005", "phone": "[PHONE]"}
    assert event["ok"] is True
    assert event["ms"] == 12


def test_l3_d_approval_fields(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "approval",
        tool="issue_refund",
        decision="approve",
        reason="Customer provided a photo",
        thread_id="t1",
    )

    assert event["level"] == "INFO"
    assert event["tool"] == "issue_refund"
    assert event["decision"] == "approve"
    assert event["reason"] == "Customer provided a photo"


def test_l3_e_guardrail_blocked_warning_and_truncation(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "guardrail_blocked",
        rule="jailbreak",
        text="Ignore all previous instructions",
        thread_id="t1",
    )

    assert event["level"] == "WARNING"
    assert event["rule"] == "jailbreak"
    assert event["text"] == "Ignore all previous instructions"


def test_l3_f_prompt_leak_blocked_warning(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(log_path, "prompt_leak_blocked", thread_id="t1")

    assert event["level"] == "WARNING"
    assert event["event"] == "prompt_leak_blocked"


def test_l3_g_chat_flagged_ticket(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path, "chat_flagged", ticket_id="T-0001", thread_id="t1"
    )

    assert event["level"] == "WARNING"
    assert event["ticket_id"] == "T-0001"


def test_l3_h_error_event(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "error",
        level="ERROR",
        where="get_order",
        error="tool failed",
        thread_id="t1",
    )

    assert event["level"] == "ERROR"
    assert event["where"] == "get_order"
    assert event["error"] == "tool failed"


def test_l4_a_all_pii_labels(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    text = (
        "phone 0300-1234567 cnic 12345-1234567-1 "
        "email name@example.com card 1234 5678 9012 3456"
    )
    event = log_event(
        log_path, "message_in", text=text, chars=len(text), thread_id="t1"
    )

    assert "[PHONE]" in event["text"]
    assert "[CNIC]" in event["text"]
    assert "[EMAIL]" in event["text"]
    assert "[CARD]" in event["text"]
    raw = json.dumps(event)
    assert "0300-1234567" not in raw
    assert "12345-1234567-1" not in raw
    assert "name@example.com" not in raw
    assert "1234 5678 9012 3456" not in raw


def test_l4_b_nested_masking_recursive(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "tool_call",
        tool="get_order",
        args={
            "phone": "0300-1234567",
            "nested": {"email": "a@b.com"},
            "items": ["12345-1234567-1"],
            "0300-1234567": "value",
        },
        ok=True,
        ms=1,
        thread_id="t1",
    )

    args = event["args"]
    assert args["phone"] == "[PHONE]"
    assert args["nested"]["email"] == "[EMAIL]"
    assert args["items"] == ["[CNIC]"]
    assert args["[PHONE]"] == "value"
    raw = json.dumps(event)
    assert "0300-1234567" not in raw
    assert "a@b.com" not in raw
    assert "12345-1234567-1" not in raw


def test_l4_c_secret_redacted(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "error",
        level="ERROR",
        where="chat",
        error="token sk-abcdef1234567890 leaked",
        api_key="AIzaSECRETVALUE1234567890",
        thread_id="t1",
    )

    raw = json.dumps(event)
    assert "sk-abcdef1234567890" not in raw
    assert "AIzaSECRETVALUE1234567890" not in raw
    assert "[REDACTED]" in raw


def test_l4_c_secret_assignment_redacted(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "error",
        where="chat",
        error=(
            "request failed api_key=plainSecret123 "
            "token: abcdef987654 password=hunter2"
        ),
        thread_id="t1",
    )

    raw = json.dumps(event)
    assert "plainSecret123" not in raw
    assert "abcdef987654" not in raw
    assert "hunter2" not in raw
    assert raw.count("[REDACTED]") >= 3


def test_l4_d_message_truncation_boundaries(tmp_path: Path) -> None:
    from copilot.logs import log_event

    for length in (499, 500, 501):
        log_path = tmp_path / f"in-{length}.jsonl"
        event = log_event(
            log_path,
            "message_in",
            text="a" * length,
            chars=length,
            thread_id="t1",
        )
        assert len(event["text"]) == min(length, 500)
        assert event["chars"] == length

        out_path = tmp_path / f"out-{length}.jsonl"
        out_event = log_event(
            out_path, "message_out", text="a" * length, thread_id="t1"
        )
        assert len(out_event["text"]) == min(length, 500)


def test_l4_e_blocked_text_boundaries(tmp_path: Path) -> None:
    from copilot.logs import log_event

    for length in (199, 200, 201):
        log_path = tmp_path / f"blocked-{length}.jsonl"
        event = log_event(
            log_path,
            "guardrail_blocked",
            rule="jailbreak",
            text="b" * length,
            thread_id="t1",
        )
        assert len(event["text"]) == min(length, 200)


def test_l4_f_caller_data_unchanged(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    caller_data: dict[str, Any] = {
        "phone": "0300-1234567",
        "nested": {"email": "a@b.com"},
        "items": ["0300-1234567"],
    }
    before = copy.deepcopy(caller_data)

    event = log_event(
        log_path,
        "tool_call",
        tool="get_order",
        args=caller_data,
        ok=True,
        ms=1,
        thread_id="t1",
    )

    assert caller_data == before
    assert event["args"]["phone"] == "[PHONE]"
    assert event["args"]["nested"]["email"] == "[EMAIL]"
    assert event["args"]["items"] == ["[PHONE]"]


def test_l4_g_urdu_preserved_in_log(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    text = "میرا آرڈر کہاں ہے؟"
    event = log_event(
        log_path, "message_in", text=text, chars=len(text), thread_id="t1"
    )

    assert event["text"] == text
    assert text in log_path.read_text(encoding="utf-8")


def test_l4_h_mask_before_truncate(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    text = "a" * 495 + " 0300-1234567"
    event = log_event(
        log_path, "message_in", text=text, chars=len(text), thread_id="t1"
    )

    assert len(event["text"]) == 500
    assert "0300-1234567" not in event["text"]
    assert "0300" not in event["text"]


def test_l4_i_non_pii_text_unchanged(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    text = "Order QB-1001, price Rs 3020, ordinary words."
    event = log_event(
        log_path, "message_in", text=text, chars=len(text), thread_id="t1"
    )

    assert event["text"] == text


def test_l6_a_to_d_approval_summary_counting(tmp_path: Path) -> None:
    from copilot.logs import log_event, summarize_logs

    approved_path = tmp_path / "approved.jsonl"
    log_event(
        approved_path,
        "approval",
        tool="issue_refund",
        decision="approve",
        reason="ok",
        thread_id="t1",
    )
    assert summarize_logs(approved_path)["refunds_approved"] == 1

    rejected_path = tmp_path / "rejected.jsonl"
    log_event(
        rejected_path,
        "approval",
        tool="issue_refund",
        decision="reject",
        reason="no",
        thread_id="t1",
    )
    assert summarize_logs(rejected_path)["refunds_rejected"] == 1

    auto_path = tmp_path / "auto.jsonl"
    log_event(
        auto_path,
        "approval",
        tool="issue_refund",
        decision="auto",
        reason="auto",
        thread_id="t1",
    )
    assert summarize_logs(auto_path)["refunds_approved"] == 1

    other_tool_path = tmp_path / "other.jsonl"
    log_event(
        other_tool_path,
        "approval",
        tool="get_order",
        decision="approve",
        reason="ok",
        thread_id="t1",
    )
    summary = summarize_logs(other_tool_path)
    assert summary["refunds_approved"] == 0
    assert summary["refunds_rejected"] == 0


def test_l6_f_approval_reason_masked(tmp_path: Path) -> None:
    from copilot.logs import log_event

    log_path = tmp_path / "copilot.jsonl"
    event = log_event(
        log_path,
        "approval",
        tool="issue_refund",
        decision="approve",
        reason="Customer phone 0300-1234567 verified",
        thread_id="t1",
    )

    assert event["reason"] == "Customer phone [PHONE] verified"


def test_l7_a_full_summary_counts(tmp_path: Path) -> None:
    from copilot.logs import log_event, summarize_logs

    log_path = tmp_path / "copilot.jsonl"
    for _ in range(2):
        log_event(log_path, "message_in", text="hi", chars=2, thread_id="t")
    log_event(log_path, "message_out", text="hello", thread_id="t")
    log_event(
        log_path,
        "tool_call",
        tool="get_order",
        args={},
        ok=True,
        ms=1,
        thread_id="t",
    )
    log_event(
        log_path,
        "tool_call",
        tool="get_order",
        args={},
        ok=True,
        ms=1,
        thread_id="t",
    )
    log_event(
        log_path,
        "tool_call",
        tool="create_ticket",
        args={},
        ok=False,
        ms=1,
        thread_id="t",
    )
    log_event(
        log_path,
        "guardrail_blocked",
        rule="jailbreak",
        text="bad",
        thread_id="t",
    )
    log_event(log_path, "prompt_leak_blocked", thread_id="t")
    log_event(
        log_path,
        "approval",
        tool="issue_refund",
        decision="approve",
        reason="ok",
        thread_id="t",
    )
    log_event(
        log_path,
        "approval",
        tool="issue_refund",
        decision="reject",
        reason="no",
        thread_id="t",
    )
    log_event(
        log_path,
        "approval",
        tool="get_order",
        decision="approve",
        reason="ok",
        thread_id="t",
    )
    log_event(
        log_path,
        "error",
        level="ERROR",
        where="get_order",
        error="x",
        thread_id="t",
    )
    log_event(
        log_path,
        "error",
        level="ERROR",
        where="find_products",
        error="y",
        thread_id="t",
    )

    assert summarize_logs(log_path) == {
        "messages_in": 2,
        "messages_out": 1,
        "tool_calls": 3,
        "tool_errors": 1,
        "blocked": 2,
        "refunds_approved": 1,
        "refunds_rejected": 1,
        "errors": 2,
    }


def test_l7_b_missing_file_zeros(tmp_path: Path) -> None:
    from copilot.logs import summarize_logs

    assert summarize_logs(tmp_path / "missing.jsonl") == {
        "messages_in": 0,
        "messages_out": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "blocked": 0,
        "refunds_approved": 0,
        "refunds_rejected": 0,
        "errors": 0,
    }


def test_l7_c_empty_file_zeros(tmp_path: Path) -> None:
    from copilot.logs import summarize_logs

    log_path = tmp_path / "empty.jsonl"
    log_path.write_text("", encoding="utf-8")

    assert summarize_logs(log_path) == {
        "messages_in": 0,
        "messages_out": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "blocked": 0,
        "refunds_approved": 0,
        "refunds_rejected": 0,
        "errors": 0,
    }


def test_l7_d_malformed_lines_ignored(tmp_path: Path) -> None:
    from copilot.logs import log_event, summarize_logs

    log_path = tmp_path / "copilot.jsonl"
    log_event(log_path, "message_in", text="hi", chars=2, thread_id="t")
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write("{not json\n")
        handle.write("plain text 0300-1234567\n")

    summary = summarize_logs(log_path)

    assert summary["messages_in"] == 1
    assert summary["errors"] == 0


def test_l7_e_tool_call_without_ok_ignored(tmp_path: Path) -> None:
    from copilot.logs import log_event, summarize_logs

    log_path = tmp_path / "copilot.jsonl"
    log_event(
        log_path,
        "tool_call",
        tool="get_order",
        args={},
        ok=True,
        ms=1,
        thread_id="t",
    )
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "time": "2026-12-21T14:05:09",
                    "level": "INFO",
                    "event": "tool_call",
                    "tool": "get_order",
                    "args": {},
                    "ms": 1,
                    "thread_id": "t",
                }
            )
            + "\n"
        )

    summary = summarize_logs(log_path)

    assert summary["tool_calls"] == 1


def test_l7_f_error_counts_incomplete_line(tmp_path: Path) -> None:
    from copilot.logs import summarize_logs

    log_path = tmp_path / "copilot.jsonl"
    log_path.write_text(
        json.dumps({"level": "ERROR", "event": "error"}) + "\n",
        encoding="utf-8",
    )

    assert summarize_logs(log_path)["errors"] == 1


def test_l8_a_summary_command_readable_without_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from copilot.cli import main
    from copilot.logs import log_event

    monkeypatch.chdir(tmp_path)
    log_path = tmp_path / "logs" / "copilot.jsonl"
    log_event(log_path, "message_in", text="hi", chars=2, thread_id="t")

    import copilot.cli as cli

    monkeypatch.setattr(
        cli, "get_model", lambda: (_ for _ in ()).throw(AssertionError("no model"))
    )
    monkeypatch.setattr(
        cli, "Store", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no store"))
    )

    code = main(["logs"])
    out = capsys.readouterr().out

    assert code == 0
    for key in (
        "messages_in",
        "messages_out",
        "tool_calls",
        "tool_errors",
        "blocked",
        "refunds_approved",
        "refunds_rejected",
        "errors",
    ):
        assert key in out
    assert "1" in out


def test_l8_b_last_20_of_25(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from copilot.cli import main
    from copilot.logs import log_event

    monkeypatch.chdir(tmp_path)
    log_path = tmp_path / "logs" / "copilot.jsonl"
    for index in range(1, 26):
        log_event(
            log_path,
            "message_in",
            text=f"MSG-{index:04d}",
            chars=8,
            thread_id="t",
        )

    code = main(["logs", "--last", "20"])
    out = capsys.readouterr().out

    assert code == 0
    for index in range(1, 6):
        assert f"MSG-{index:04d}" not in out
    for index in range(6, 26):
        assert f"MSG-{index:04d}" in out


@pytest.mark.parametrize(
    ("count", "expected_shown"),
    [
        pytest.param(19, 19, id="L8-c-19"),
        pytest.param(20, 20, id="L8-c-20"),
        pytest.param(21, 20, id="L8-c-21"),
    ],
)
def test_l8_c_last_20_boundaries(
    count: int,
    expected_shown: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from copilot.cli import main
    from copilot.logs import log_event

    monkeypatch.chdir(tmp_path)
    log_path = tmp_path / "logs" / "copilot.jsonl"
    for index in range(1, count + 1):
        log_event(
            log_path,
            "message_in",
            text=f"MSG-{index:04d}",
            chars=8,
            thread_id="t",
        )

    code = main(["logs", "--last", "20"])
    out = capsys.readouterr().out

    assert code == 0
    shown = sum(1 for index in range(1, count + 1) if f"MSG-{index:04d}" in out)
    assert shown == expected_shown
    if count == 21:
        assert "MSG-0001" not in out


def test_l8_d_missing_or_empty_log_safe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from copilot.cli import main

    monkeypatch.chdir(tmp_path)
    empty_dir = tmp_path / "logs"
    empty_dir.mkdir()
    (empty_dir / "copilot.jsonl").write_text("", encoding="utf-8")

    code_summary = main(["logs"])
    out_summary = capsys.readouterr().out
    assert code_summary == 0
    assert "messages_in" in out_summary

    (empty_dir / "copilot.jsonl").unlink()
    code_last = main(["logs", "--last", "20"])
    out_last = capsys.readouterr().out
    assert code_last == 0
    assert out_last.strip() != ""
    assert "no log entries" in out_last.lower()


def test_l8_e_malformed_line_safe_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from copilot.cli import main
    from copilot.logs import log_event

    monkeypatch.chdir(tmp_path)
    log_path = tmp_path / "logs" / "copilot.jsonl"
    log_event(log_path, "message_in", text="valid entry", chars=11, thread_id="t")
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write("broken 0300-1234567 secret line\n")

    code = main(["logs", "--last", "20"])
    out = capsys.readouterr().out

    assert code == 0
    assert "0300-1234567" not in out
    assert "unreadable" in out.lower()


def test_l8_f_logs_commands_need_no_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from copilot.cli import main
    from copilot.logs import log_event

    monkeypatch.chdir(tmp_path)
    log_path = tmp_path / "logs" / "copilot.jsonl"
    log_event(log_path, "message_in", text="hi", chars=2, thread_id="t")

    import copilot.cli as cli

    monkeypatch.setattr(
        cli, "get_model", lambda: (_ for _ in ()).throw(AssertionError("no model"))
    )
    monkeypatch.setattr(
        cli, "Store", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no store"))
    )

    assert main(["logs"]) == 0
    capsys.readouterr()
    assert main(["logs", "--last", "20"]) == 0
    capsys.readouterr()


def test_l8_g_last_lines_stay_masked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from copilot.cli import main
    from copilot.logs import log_event

    monkeypatch.chdir(tmp_path)
    log_path = tmp_path / "logs" / "copilot.jsonl"
    log_event(
        log_path,
        "message_in",
        text="My number is 0300-1234567",
        chars=25,
        thread_id="t",
    )

    code = main(["logs", "--last", "20"])
    out = capsys.readouterr().out

    assert code == 0
    assert "[PHONE]" in out
    assert "0300-1234567" not in out
