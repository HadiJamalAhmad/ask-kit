"""The window itself is seen by hand. Here: what goes in it, and that only a clear yes is a yes."""

import subprocess
import sys
from typing import Any

import pytest

from ask_kit import window
from ask_kit.settings import Refused
from ask_kit.window import LETTERS, LINES, confirm, shortened


def test_a_short_text_is_shown_whole() -> None:
    assert shortened("One\nTwo, été ✓\n", "the record") == "One\nTwo, été ✓"


def test_a_long_one_says_where_the_rest_is() -> None:
    for text in ("x" * (LETTERS + 1), "x\n" * (LINES + 1)):
        short = shortened(text, "the record")
        assert short.endswith("[... the rest is in the record]")
        assert short.count("\n") <= LINES
        assert len(short) < LETTERS + 50


@pytest.mark.parametrize(("printed", "yes"), [(b"Yes\n", True), (b"No\n", False), (b"", False)])
def test_on_a_mac(printed: bytes, yes: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """No text of the task may end up in the script itself, where it would be an order."""
    seen: list[list[str]] = []

    def run(command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        seen.append(command)
        return subprocess.CompletedProcess(command, 0, printed)

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(window.subprocess, "run", run)
    assert confirm("Ask?", 'x" & do shell script "ls') is yes
    program, option, script, *given = seen[0]
    assert (program, option) == ("osascript", "-e")
    assert "ls" not in script
    assert given == ["Ask?", 'x" & do shell script "ls']


def test_without_a_window_only_a_terminal_will_do(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(Refused, match="terminal"):
        confirm("Ask?", "x")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    for typed, yes in (("y", True), ("", False), ("no", False)):
        monkeypatch.setattr("builtins.input", lambda _, typed=typed: typed)
        assert confirm("Ask?", "x") is yes
