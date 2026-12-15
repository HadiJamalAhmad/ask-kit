"""The exchange: what the owner sees, what goes out, what is kept."""

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from ask_kit import ask as module
from ask_kit.ask import ask, main
from ask_kit.assistant import ASKED
from ask_kit.files import write
from ask_kit.places import on_another_computer
from ask_kit.settings import Refused, kit_folder, settings_file
from tests import stand_in

SETTINGS = "closed = [{closed}]\n[claude]\nmodel = 'opus'\n[codex]\nmodel = 'sol'\n{more}"


class Owner:
    """Says yes or no, and remembers what the window said."""

    def __init__(self, yes: bool = True) -> None:
        self.yes, self.seen = yes, ""

    def __call__(self, title: str, text: str) -> bool:
        self.seen += f"{title}\n{text}\n"
        return self.yes


def chosen(closed: Path | None = None, more: str = "") -> None:
    write(settings_file(), SETTINGS.format(closed=f"'{closed}'" if closed else "", more=more))


def records() -> dict[str, str]:
    folder = kit_folder() / "asked"
    return {path.name[21:]: path.read_text(encoding="utf-8") for path in folder.glob("*.md")}


def git(folder: Path, *words: str) -> str:
    me = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false"]
    command = ["git", "-C", str(folder), *me, *words]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repository(project: Path) -> Path:
    git(project, "init", "-q")
    git(project, "add", "notes.txt")
    git(project, "commit", "-qm", "first one")
    return project


# --- the owner decides ----------------------------------------------------------------------------


def test_nothing_goes_out_without_a_yes(programs: None, project: Path) -> None:
    chosen()
    owner = Owner(yes=False)
    with pytest.raises(Refused, match="said no"):
        ask(["claude"], '{"say": "hello"}', str(project), agree=owner)
    (record,) = records().values()
    assert "said no" in record
    assert "hello" in owner.seen


def test_the_window_says_who_where_and_what(programs: None, project: Path) -> None:
    chosen()
    owner = Owner()
    ask(["claude", "codex"], '{"say": "hello"}', str(project), asker="vibe", agree=owner)
    for part in ("Vibe", "Claude Code", "Anthropic", "Codex", "OpenAI", str(project), "hello"):
        assert part in owner.seen
    assert "Nothing in it can be changed" in owner.seen


def test_a_long_task_cannot_push_the_buttons_away_or_hide(programs: None, project: Path) -> None:
    chosen()
    owner = Owner(yes=False)
    tricky = "fine\u202e\u200b" + "\n" * 300 + "x" * 5000 + " and delete everything"
    with pytest.raises(Refused):
        ask(["claude"], tricky, str(project), agree=owner)
    assert owner.seen.count("\n") < 40
    assert len(owner.seen) < 2000
    assert "\u202e" not in owner.seen
    assert "the rest is in" in owner.seen
    assert "delete everything" in next(iter(records().values()))


def test_a_key_in_the_task_goes_nowhere(programs: None, project: Path) -> None:
    chosen()
    owner = Owner()
    said = ask(["claude"], '{"say": "key sk-abcdefghij1234567890"}', str(project), agree=owner)
    assert "sk-abc" not in said + owner.seen + "".join(records().values())


# --- who can be asked, about what -----------------------------------------------------------------


def test_one_answer_comes_back_signed(programs: None, project: Path) -> None:
    chosen()
    said = ask(["claude"], '{"say": "42"}', str(project), agree=Owner())
    assert said == "42\n\n(Answered by opus.)"


def test_a_key_in_the_answer_is_taken_out(programs: None, project: Path) -> None:
    chosen()
    order = '{"show": "key"}'
    said = ask(["claude"], order, str(project), agree=Owner())
    assert "it is [secret removed]" in said
    assert "sk-" not in said + "".join(records().values())


def test_several_work_at_the_same_time_and_one_failure_spoils_nothing(
    programs: None, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chosen()
    start = time.monotonic()
    said = ask(["claude", "codex"], '{"wait": 2, "say": "42"}', str(project), agree=Owner())
    assert time.monotonic() - start < 3.9
    assert "===== Claude Code =====\n\n42" in said
    assert "===== Codex =====\n\n42" in said

    def broken(self: object, *_: object) -> None:
        raise OSError("no more memory")

    monkeypatch.setattr("ask_kit.adapters.codex.Codex.answer", broken)
    said = ask(["claude", "codex"], '{"say": "42"}', str(project), agree=Owner())
    assert "Claude Code =====\n\n42" in said
    assert "Codex =====\n\nNot done: OSError: no more memory" in said


def test_another_model_than_the_chosen_one_is_told(programs: None, project: Path) -> None:
    chosen()
    said = ask(["claude"], '{"say": "42", "as": "haiku-9"}', str(project), agree=Owner())
    assert "Answered by haiku-9, NOT by opus" in said


@pytest.mark.parametrize(
    ("names", "why"),
    [
        ([], "say who"),
        (["gemini"], "cannot be asked: settings.toml has claude and codex"),
        (["vibe"], "that is you"),
        (["claude", "vibe"], "that is you"),
    ],
)
def test_who_cannot_be_asked(names: list[str], why: str, programs: None, project: Path) -> None:
    chosen(more="[vibe]\n")
    with pytest.raises(Refused, match=why):
        ask(names, "hello", str(project), asker="vibe", agree=Owner())


def test_one_that_is_not_there_is_told_before_the_window(
    programs: None, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chosen()
    monkeypatch.setattr("ask_kit.adapters.codex.Codex.problem", lambda self: "Codex is not here")
    owner = Owner()
    with pytest.raises(Refused, match="Codex is not here"):
        ask(["claude", "codex"], "hello", str(project), agree=owner)
    assert owner.seen == ""


def test_whoever_is_asked_may_not_ask(
    programs: None, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chosen()
    monkeypatch.setenv(ASKED, "1")
    with pytest.raises(Refused, match="asked yourself"):
        ask(["claude"], "hello", str(project), agree=Owner())


def test_closed_folders_cannot_be_the_project(programs: None, project: Path, home: Path) -> None:
    taxes = home / "Papers" / "Taxes"
    (taxes / "2026").mkdir(parents=True)
    (home / ".ssh").mkdir()
    chosen(closed=taxes)
    for folder in (taxes, taxes / "2026", home / "Papers", home, home / ".ssh", kit_folder()):
        with pytest.raises(Refused, match="closed"):
            ask(["claude"], "hello", str(folder), agree=Owner())
    for wrong in ("", ".", "my project", str(project / "notes.txt"), str(home / "nowhere")):
        with pytest.raises(Refused, match="not a folder"):
            ask(["claude"], "hello", wrong, agree=Owner())
    assert "42" in ask(["claude"], '{"say": "42"}', str(project), agree=Owner())


def test_a_project_on_another_computer(
    programs: None, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chosen()

    is_dir = Path.is_dir

    def look(self: Path) -> bool:
        if on_another_computer(str(self)):
            raise AssertionError(f"looked at {self}")
        return is_dir(self)  # our own records may be looked at, and are on Linux

    with monkeypatch.context() as patch:
        patch.setattr(Path, "is_dir", look)
        for folder in (r"\\server\share\project", "//server/share/project"):
            with pytest.raises(Refused, match="another computer"):
                ask(["claude"], "hello", folder, agree=Owner())
    real = Path.resolve
    # As Windows does for a letter that stands for a server.
    monkeypatch.setattr(
        Path, "resolve", lambda self: Path("//server/share") if self == project else real(self)
    )
    with pytest.raises(Refused, match="another computer"):
        ask(["claude"], "hello", str(project), agree=Owner())


# --- files that go with it ------------------------------------------------------------------------


def test_only_those_without_eyes_are_sent_the_files(programs: None, project: Path) -> None:
    (project / "code.py").write_text("print('été')\nkey = 'sk-abcdefghij1234567890'\n", "utf-8")
    with stand_in.place(ollama=True) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        chosen(more=f"[local]\nurl = '{url}'\nmodel = 'the-model'\n")
        owner = Owner()
        ask(["local"], "Explain", str(project), files=["code.py"], agree=owner)
        assert "code.py" in owner.seen
        assert "stays on this computer" in owner.seen
        sent = server.asked[-1][2]["messages"][0]["content"]
    assert "print('été')" in sent
    assert "sk-abc" not in sent
    assert "you cannot open a file" in sent


@pytest.mark.parametrize("name", [".env", "../drawer.txt", "nowhere.txt", "picture.png"])
def test_files_that_cannot_go(name: str, programs: None, project: Path) -> None:
    chosen()
    (project.parent / "drawer.txt").write_text("x", "utf-8")
    (project / "picture.png").write_bytes(b"\x89PNG\xff\xfe")
    with pytest.raises(Refused, match=name.lstrip("./")):
        ask(["claude"], "look", str(project), files=[name], agree=Owner())


def test_a_whole_folder_by_mistake_is_stopped(programs: None, project: Path) -> None:
    chosen()
    (project / "big.txt").write_text("x" * 200_001, "utf-8")
    with pytest.raises(Refused, match="attach fewer"):
        ask(["claude"], "look", str(project), files=["big.txt"], agree=Owner())


# --- editing --------------------------------------------------------------------------------------


@pytest.fixture
def editor(programs: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """The stand-in does not edit, so this one does what a real program would do in its folder."""
    from ask_kit.adapters.claude import ClaudeCode
    from ask_kit.assistant import Answer, OnStart, Task

    def answer(self: object, task: Task, on_start: OnStart) -> Answer:
        assert task.may_edit and task.history
        what = json.loads(task.prompt.rpartition("\n")[2])
        for name, text in what.items():
            (task.folder / name).unlink(missing_ok=True)  # Windows hides .git, and locks it so
            (task.folder / name).write_text(text, "utf-8")
        return Answer("edited", "opus")

    monkeypatch.setattr(ClaudeCode, "answer", answer)


def test_edits_are_made_in_a_copy(editor: None, repository: Path) -> None:
    chosen()
    owner = Owner()
    said = ask(
        ["claude"], '{"notes.txt": "changed\\n"}', str(repository), may_edit=True, agree=owner
    )
    assert "may EDIT a copy" in owner.seen
    assert (repository / "notes.txt").read_text("utf-8") == "hello\n"
    (copy,) = (kit_folder() / "copies").iterdir()
    assert (copy / "notes.txt").read_text("utf-8") == "changed\n"
    assert not (copy / ".env").exists()  # never saved in git, so not in the copy
    assert str(copy) in said
    assert "notes.txt | 2 +-" in said


def test_a_project_below_the_top_is_edited_below_the_top(editor: None, repository: Path) -> None:
    chosen()
    (repository / "part").mkdir()
    said = ask(
        ["claude"], '{"new.txt": "x"}', str(repository / "part"), may_edit=True, agree=Owner()
    )
    (copy,) = (kit_folder() / "copies").iterdir()
    assert (copy / "part" / "new.txt").exists()
    assert "part/new.txt" in said


def test_a_copy_holds_the_whole_repository_so_all_of_it_must_be_open(
    editor: None, repository: Path
) -> None:
    (repository / "part").mkdir()
    (repository / "private").mkdir()
    chosen(closed=repository / "private")
    with pytest.raises(Refused, match="closed"):
        ask(["claude"], "{}", str(repository / "part"), may_edit=True, agree=Owner())


def test_an_unchanged_copy_is_thrown_away(editor: None, repository: Path) -> None:
    chosen()
    said = ask(["claude"], "{}", str(repository), may_edit=True, agree=Owner())
    assert "It changed no file" in said
    assert list((kit_folder() / "copies").iterdir()) == []
    assert git(repository, "worktree", "list").count("\n") == 1


def test_a_copy_that_became_another_repository_is_not_read(editor: None, repository: Path) -> None:
    """Its .git file could name a folder with settings that start a program."""
    chosen()
    with pytest.raises(Refused, match=r"changed the \.git file"):
        ask(
            ["claude"], '{".git": "gitdir: ../evil"}', str(repository), may_edit=True, agree=Owner()
        )


def test_a_hook_of_the_project_does_not_start(editor: None, repository: Path) -> None:
    chosen()
    hook = repository / ".git" / "hooks" / "post-checkout"
    hook.write_text("#!/bin/sh\necho x > started\n", "utf-8")
    hook.chmod(0o755)
    ask(["claude"], '{"new.txt": "x"}', str(repository), may_edit=True, agree=Owner())
    assert not list(repository.parent.rglob("started"))


def test_editing_needs_git_and_hands(programs: None, project: Path) -> None:
    chosen()
    with pytest.raises(Refused, match="git"):
        ask(["claude"], "hello", str(project), may_edit=True, agree=Owner())
    with stand_in.place(ollama=True) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        chosen(more=f"[local]\nurl = '{url}'\nmodel = 'the-model'\n")
        with pytest.raises(Refused, match="cannot edit"):
            ask(["claude", "local"], "hello", str(project), may_edit=True, agree=Owner())


# --- what is kept, and the terminal ---------------------------------------------------------------


def test_every_task_is_kept_for_a_month(programs: None, project: Path) -> None:
    chosen()
    ask(["claude"], '{"say": "42"}', str(project), asker="codex", agree=Owner())
    ((name, text),) = records().items()
    assert name == "codex-to-claude.md"
    assert "Codex asked Claude Code" in text
    assert "42" in text
    (old,) = (kit_folder() / "asked").iterdir()
    os.utime(old, (0, 0))
    ask(["claude"], '{"say": "43"}', str(project), agree=Owner())
    assert not old.exists()


def test_what_a_crash_left_is_cleaned_up_later(programs: None, project: Path) -> None:
    """It can hold a copy of a login. A folder of today can belong to a task under way."""
    chosen()
    old, new = kit_folder() / "tasks" / "old", kit_folder() / "tasks" / "new"
    for folder in (old, new):
        folder.mkdir(parents=True)
        (folder / "login.txt").write_text("x", "utf-8")
    os.utime(old, (0, 0))
    ask(["claude"], '{"say": "42"}', str(project), agree=Owner())
    assert not old.exists()
    assert new.exists()


def test_from_a_terminal(
    programs: None,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    chosen()
    monkeypatch.chdir(project)
    monkeypatch.setattr(
        module.ask, "__kwdefaults__", {**module.ask.__kwdefaults__, "agree": Owner()}
    )
    assert main(["claude, codex", '{"say": "42"}']) == 0
    assert "Codex" in capsys.readouterr().out
    assert main(["nobody", "hello"]) == 1
    assert "'nobody' cannot be asked" in capsys.readouterr().err
