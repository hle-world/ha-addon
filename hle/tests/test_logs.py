"""Agent logs are tailed and any token/key value is redacted."""

from __future__ import annotations

from pathlib import Path

from panel import logs


def test_redacts_agent_tokens_and_tunnel_keys() -> None:
    text = "using hlea_deadbeefcafe1234 and key hle_abcdef1234567890abcdef now"

    redacted = logs.redact(text)

    assert "hlea_deadbeefcafe1234" not in redacted
    assert "hle_abcdef1234567890abcdef" not in redacted
    assert "hlea_[redacted]" in redacted
    assert "hle_[redacted]" in redacted


def test_tail_returns_last_lines_and_redacts(tmp_path: Path) -> None:
    path = tmp_path / "agent.log"
    body = "\n".join(f"line {index}" for index in range(10))
    path.write_text(body + "\nconnected with hlea_0123456789abcdef\n")

    lines = logs.tail(path, 3)

    assert len(lines) == 3
    assert lines[-1] == "connected with hlea_[redacted]"


def test_tail_missing_file_is_empty(tmp_path: Path) -> None:
    assert logs.tail(tmp_path / "absent.log", 10) == []


def test_rotate_moves_the_current_log(tmp_path: Path) -> None:
    path = tmp_path / "agent.log"
    path.write_text("x" * 10)

    logs.rotate(path, max_bytes=5, keep=2)

    assert (tmp_path / "agent.log.1").exists()
    assert not path.exists()


def test_rotate_keeps_two_backups(tmp_path: Path) -> None:
    path = tmp_path / "agent.log"
    (tmp_path / "agent.log.1").write_text("one")
    (tmp_path / "agent.log.2").write_text("two")
    path.write_text("x" * 10)

    logs.rotate(path, max_bytes=5, keep=2)

    assert (tmp_path / "agent.log.1").read_text() == "x" * 10
    assert (tmp_path / "agent.log.2").read_text() == "one"
    assert not (tmp_path / "agent.log.3").exists()
