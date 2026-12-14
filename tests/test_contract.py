"""What every AI must do here, whatever is behind it. A new adapter has to pass this as it is."""

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from ask_kit.assistant import ASKED, RULES, Answer, Assistant, Stop, Task, guard_program, start_of
from ask_kit.registry import PROGRAMS
from ask_kit.settings import Refused, kit_folder
from tests.conftest import SERVICES, Make
from tests.stand_in import allowed

GUARDED = ("claude", "antigravity", "vibe")
everyone = pytest.mark.parametrize("name", [*PROGRAMS, *SERVICES])
every_program = pytest.mark.parametrize("name", list(PROGRAMS))


def tell(assistant: Assistant, project: Path, may_edit: bool = False, **order: Any) -> Answer:
    return assistant.answer(Task(json.dumps(order), project, may_edit), lambda stop: None)


@everyone
def test_it_gives_back_the_answer_and_the_model(name: str, make: Make, project: Path) -> None:
    answer = tell(make(name, model="the-model"), project, say="Été: 42 ✓")
    assert (answer.text.strip(), answer.model) == ("Été: 42 ✓", "the-model")


@everyone
def test_it_can_be_asked_and_says_where_the_text_goes(name: str, make: Make) -> None:
    assistant = make(name)
    assert assistant.problem() is None
    assert len(assistant.where()) > 20
    assert "the-model" in assistant.about()


@everyone
def test_a_failure_is_told_without_the_key_in_it(name: str, make: Make, project: Path) -> None:
    with pytest.raises(Refused) as told:
        tell(make(name), project, fail="bad key sk-abcdefghij1234567890")
    assert "bad key" in str(told.value)
    assert "sk-abc" not in str(told.value)


@everyone
def test_silence_is_a_failure_too(name: str, make: Make, project: Path) -> None:
    with pytest.raises(Refused):
        tell(make(name), project, say="")


@every_program
def test_an_answer_from_a_program_that_broke_is_a_failure(
    name: str, make: Make, project: Path
) -> None:
    with pytest.raises(Refused, match="exit 3"):
        tell(make(name), project, say="Half of the answ", exit=3)


def test_claude_can_answer_with_an_error(make: Make, project: Path) -> None:
    """Like "you have used your quota", which must not pass for an answer."""
    with pytest.raises(Refused, match="used up"):
        tell(make("claude"), project, say="Your quota is used up", error=True)


@everyone
def test_it_can_be_stopped(name: str, make: Make, project: Path) -> None:
    assistant, stops = make(name), list[Stop]()
    assistant.problem()  # so that a service has asked its first questions
    threading.Timer(1.5, lambda: [stop() for stop in stops]).start()
    start = time.monotonic()
    with pytest.raises(Refused):
        assistant.answer(Task(json.dumps({"wait": 30, "say": "late"}), project), stops.append)
    assert time.monotonic() - start < 10


@everyone
def test_it_has_a_time_limit(name: str, make: Make, project: Path) -> None:
    assistant = make(name)
    assistant.seconds = 2
    start = time.monotonic()
    with pytest.raises(Refused):
        tell(assistant, project, wait=30, say="late")
    assert time.monotonic() - start < 10


@everyone
def test_it_leaves_nothing_behind(name: str, make: Make, project: Path) -> None:
    assistant = make(name)
    tell(assistant, project, say="done")
    with pytest.raises(Refused):
        tell(assistant, project, fail="broken")
    assert list((kit_folder() / "tasks").glob("*")) == []
    assert sorted(path.name for path in project.iterdir()) == [".env", "notes.txt"]


@every_program
def test_it_starts_in_the_project(name: str, make: Make, project: Path) -> None:
    assert Path(tell(make(name), project, show="folder").text.strip()) == project


@every_program
def test_it_gets_no_key_but_its_own(
    name: str, make: Make, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = PROGRAMS[name]
    monkeypatch.setenv(f"{program.own_variables[0]}API_KEY", "its own")
    monkeypatch.setenv("BANK_PASSWORD", "1234")
    monkeypatch.setenv("SOMETHING", "ghp_abcdefghijklmnop1234")
    monkeypatch.setenv("CLAUDECODE", "1")  # Claude Code sets it, and will not start inside itself
    variables = json.loads(tell(make(name), project, show="variables").text)
    assert variables[f"{program.own_variables[0]}API_KEY"] == "its own"
    assert "BANK_PASSWORD" not in variables
    assert "SOMETHING" not in variables
    assert "CLAUDECODE" not in variables
    assert variables[ASKED] == "1"  # it may not ask in turn


@pytest.mark.parametrize("name", GUARDED)
def test_its_guard_is_awake(
    name: str, make: Make, project: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Through the program's own settings, as the program itself would start the guard."""
    # As on any computer, where our folder is not on the PATH.
    ours = str(guard_program().parent).casefold()
    others = [part for part in os.environ["PATH"].split(os.pathsep) if part.casefold() != ours]
    monkeypatch.setenv("PATH", os.pathsep.join(others))
    (home / "drawer").mkdir()
    (home / "drawer" / "secret.txt").write_text("x", encoding="utf-8")
    inside, key, outside = (
        str(project / "notes.txt"),
        str(project / ".env"),
        str(home / "drawer" / "secret.txt"),
    )
    answer = tell(make(name), project, open=[inside, key, outside])
    assert json.loads(answer.text) == {inside: "hello\n"}
    assert len(answer.tried) == 3
    assert len(answer.refused) == 2


@pytest.mark.parametrize("name", GUARDED)
def test_its_guard_knows_who_may_edit(name: str, make: Make, project: Path) -> None:
    inside, key = str(project / "new.txt"), str(project / ".env")
    assert json.loads(tell(make(name), project, write=[inside]).text) == {}
    answer = tell(make(name), project, may_edit=True, write=[inside, key])
    assert json.loads(answer.text) == {inside: "written"}


@pytest.mark.parametrize("name", GUARDED)
def test_its_guard_refuses_when_it_is_broken(
    name: str, make: Make, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without its rules it knows nothing, so it says no."""
    program = type(make(name))
    real = program.start  # type: ignore[attr-defined]

    def start(self: Any, task: Task, scratch: Path) -> tuple[list[str], dict[str, str]]:
        command, more = real(self, task, scratch)
        (scratch / "rules.json").write_text("not rules", encoding="utf-8")
        return command, more

    monkeypatch.setattr(program, "start", start)
    answer = tell(make(name), project, open=[str(project / "notes.txt")])
    assert json.loads(answer.text) == {}


@pytest.mark.skipif(os.name != "nt", reason="npm makes these files on Windows only")
def test_a_program_from_npm_is_started_without_its_cmd_file(home: Path) -> None:
    """cmd.exe would lose the quotes of the task, and read its % and & as orders."""
    folder = home / "npm"
    (folder / "node_modules" / "x").mkdir(parents=True)
    (folder / "node_modules" / "x" / "x.exe").touch()
    (folder / "node_modules" / "x" / "x.js").touch()
    for script, real in (("a.cmd", "x.exe"), ("b.cmd", "x.js"), ("c.cmd", "missing.exe")):
        (folder / script).write_text(
            "@ECHO off\nCALL :find_dp0\nSETLOCAL\n"
            f'"%_prog%"  "%dp0%\\node_modules\\x\\{real}" %*\n',
            "utf-8",
        )
    assert start_of(str(folder / "a.cmd")) == [str(folder / "node_modules" / "x" / "x.exe")]
    assert start_of(str(folder / "b.cmd"))[1:] == [str(folder / "node_modules" / "x" / "x.js")]
    with pytest.raises(Refused, match="install it another way"):
        start_of(str(folder / "c.cmd"))


def test_only_antigravity_keeps_a_guard_and_it_sleeps(programs: None, home: Path) -> None:
    """It is in the owner's own settings, so in the owner's own chats it must do nothing."""
    hooks = json.loads((home / ".gemini" / "config" / "hooks.json").read_text(encoding="utf-8"))
    command = hooks["ask-kit"]["PreToolUse"][0]["hooks"][0]["command"]
    assert RULES not in os.environ
    assert allowed(command, {"toolCall": {"name": "run_command", "args": {"CommandLine": "rm x"}}})
