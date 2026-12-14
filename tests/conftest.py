import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from ask_kit.assistant import ASKED, RULES, Assistant, server_command
from ask_kit.registry import PROGRAMS, assistants
from ask_kit.settings import Settings
from tests import stand_in

REAL = [(name, program.connected()) for name, program in PROGRAMS.items()]
STAND_IN = [sys.executable, "-X", "utf8", stand_in.__file__]
SERVICES = ("ollama", "service")


def nobody_asked(title: str, text: str) -> bool:
    raise AssertionError(f"a test opened a real window: {text}")


@pytest.fixture(autouse=True, scope="session")
def the_real_settings_stay() -> Iterator[None]:
    """A throwaway home folder is not enough: on Windows, Codex does not look where HOME says."""
    yield
    assert [(name, program.connected()) for name, program in PROGRAMS.items()] == REAL


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Each test has its own home folder, and none can open a window on the real screen.

    With a space and an accent in its name, like many real ones.
    """
    folder = tmp_path / "Zoé Martin"
    folder.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(folder))
    for name in ("CODEX_HOME", "VIBE_HOME", "CLAUDE_CONFIG_DIR", ASKED, RULES):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("ask_kit.kit.confirm", nobody_asked)
    return folder


@pytest.fixture
def project(home: Path) -> Path:
    folder = home / "my project"
    folder.mkdir()
    (folder / "notes.txt").write_text("hello\n", encoding="utf-8")
    (folder / ".env").write_text("KEY=1\n", encoding="utf-8")
    return folder


@pytest.fixture
def programs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every program is "installed": the stand-in, under its name."""
    for name, program in PROGRAMS.items():
        module = sys.modules[program.__module__]

        def start_of(_: str, name: str = name) -> list[str]:
            return [*STAND_IN, name]

        monkeypatch.setattr(program, "executable", classmethod(lambda cls: "installed"))
        monkeypatch.setattr(module, "start_of", start_of)
    monkeypatch.setattr("ask_kit.adapters.codex.Codex.problem", lambda self: None)
    PROGRAMS["antigravity"].connect(server_command("antigravity"))  # its guard is in its settings


Make = Callable[..., Assistant]


@pytest.fixture
def make(programs: None) -> Iterator[Make]:
    """make("claude", minutes=1) and so on: any of the six, ready to be asked."""
    open_places = []

    def make(name: str, **lines: Any) -> Assistant:
        lines = {"model": "the-model", **lines}
        if name in SERVICES:
            context = stand_in.place(ollama=name == "ollama")
            server = context.__enter__()
            open_places.append(context)
            url = f"http://127.0.0.1:{server.server_port}"
            lines["url"] = url if name == "ollama" else f"{url}/v1"
        assistant = assistants(Settings((), {name: lines}))[name]
        assistant.server = server if name in SERVICES else None  # type: ignore[attr-defined]
        return assistant

    yield make
    for context in open_places:
        context.__exit__(None, None, None)
