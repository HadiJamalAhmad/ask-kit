"""Setting up, looking, taking away. With Antigravity alone, whose settings need no program."""

import json
from pathlib import Path
from typing import Any

import pytest

from ask_kit import keys, kit, settings
from ask_kit.adapters.antigravity import Antigravity
from ask_kit.adapters.codex import Codex
from ask_kit.assistant import Answer, server_command
from ask_kit.files import write
from ask_kit.registry import PROGRAMS
from ask_kit.settings import Refused, kit_folder, settings_file


class Owner:
    """The window of this test."""

    def __init__(self) -> None:
        self.yes = True
        self.seen: list[str] = []

    def __call__(self, title: str, text: str) -> bool:
        self.seen.append(text)
        return self.yes


@pytest.fixture
def owner(monkeypatch: pytest.MonkeyPatch) -> Owner:
    found = Owner()
    monkeypatch.setattr(kit, "confirm", found)
    return found


@pytest.fixture(autouse=True)
def store(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    saved: dict[str, str] = {}
    monkeypatch.setattr(keys, "read", lambda address: saved.get(address, ""))
    monkeypatch.setattr(keys, "save", saved.__setitem__)
    monkeypatch.setattr(keys, "delete", saved.pop)
    return saved


@pytest.fixture
def one(monkeypatch: pytest.MonkeyPatch, owner: Owner) -> type[Antigravity]:
    """Only Antigravity is installed, and no model runs on this computer."""
    for program in PROGRAMS.values():
        here = "here" if program is Antigravity else None
        monkeypatch.setattr(program, "executable", classmethod(lambda cls, here=here: here))
    monkeypatch.setattr(Antigravity, "version", classmethod(lambda cls: "1.0"))
    monkeypatch.setattr(kit, "nearby", dict)
    return Antigravity


def test_the_first_time_only_our_own_file_is_made(
    one: type[Antigravity], owner: Owner, capsys: pytest.CaptureFixture[str]
) -> None:
    assert kit.main(["setup"]) == 0
    assert list(settings.load().assistants) == ["antigravity"]
    assert one.connected() is None
    assert owner.seen == []  # nothing of the owner's is touched, so there is nothing to ask
    assert str(settings_file()) in capsys.readouterr().out


def test_models_that_run_here_are_written_down(
    one: type[Antigravity], monkeypatch: pytest.MonkeyPatch
) -> None:
    here = {"ollama": ("http://localhost:11434", ["llama3.2:3b", 'odd "name"'])}
    monkeypatch.setattr(kit, "nearby", lambda: here)
    kit.main(["setup"])
    lines = settings.load().assistants["ollama"]
    assert (lines["url"], lines["model"]) == ("http://localhost:11434", "llama3.2:3b")


def test_the_second_time_it_connects_after_a_yes(one: type[Antigravity], owner: Owner) -> None:
    own = one.files()[2]
    write(own, '{"theme": "dark", "permissions": {"allow": ["mine"]}}')
    kit.main(["setup"])
    owner.yes = False
    assert kit.main(["setup"]) == 1
    assert one.connected() is None
    owner.yes = True
    assert kit.main(["setup"]) == 0
    assert one.connected() == server_command("antigravity")
    assert str(own) in owner.seen[-1]
    (copy,) = (kit_folder() / "backups").rglob("*settings.json")
    assert json.loads(copy.read_text("utf-8"))["permissions"]["allow"] == ["mine"]
    changed = json.loads(own.read_text("utf-8"))
    assert changed["theme"] == "dark"
    assert changed["permissions"]["allow"][0] == "mine"
    owner.seen.clear()
    assert kit.main(["setup"]) == 0  # again: nothing to do, so nothing to ask
    assert owner.seen == []


def test_without_its_guard_it_cannot_be_asked(one: type[Antigravity], owner: Owner) -> None:
    """Its lock is in its own settings, where its owner or an update can lose it."""
    kit.main(["setup"])
    kit.main(["setup"])
    assert one({}).problem() is None
    one.files()[1].write_text("{}", "utf-8")
    assert "ask-kit setup" in str(one({}).problem())
    assert kit.main(["setup"]) == 0  # it sees that this one is badly connected, and repairs it
    assert one({}).problem() is None


def test_leaving_one_out_takes_its_tool_away(one: type[Antigravity], owner: Owner) -> None:
    kit.main(["setup"])
    kit.main(["setup"])
    write(settings_file(), "closed = []\n")
    assert kit.main(["setup"]) == 0
    assert one.connected() is None
    assert "loses the tool" in owner.seen[-1]


def test_one_that_fails_does_not_stop_the_others(
    one: type[Antigravity],
    owner: Owner,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(Codex, "executable", classmethod(lambda cls: "here"))

    def broken(server: list[str]) -> None:
        raise Refused("its file is strange")

    monkeypatch.setattr(Codex, "connect", broken)
    write(settings_file(), "[codex]\n[antigravity]\n")
    assert kit.main(["setup"]) == 1
    assert one.connected()
    assert "Codex: NOT done. its file is strange" in capsys.readouterr().out


def test_a_program_that_only_says_it_did_it(
    one: type[Antigravity],
    owner: Owner,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    kit.main(["setup"])
    monkeypatch.setattr(one, "connect", lambda server: None)
    assert kit.main(["setup"]) == 1
    assert "do not show the change" in capsys.readouterr().out


def test_check_tells_what_is_wrong(
    one: type[Antigravity], home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kit.main(["setup"])
    assert kit.main(["check"]) == 1  # connected to nothing yet
    assert "run `ask-kit setup`" in capsys.readouterr().out
    kit.main(["setup"])
    (home / "Taxes").mkdir()
    write(settings_file(), f"closed = ['{home / 'Taxes'}']\n[antigravity]\n")
    capsys.readouterr()
    assert kit.main(["check"]) == 0
    said = capsys.readouterr().out
    assert "can be asked" in said and "can ask the others" in said
    write(settings_file(), f"closed = ['{home / 'Taxse'}']\n[antigravity]\n")
    assert kit.main(["check"]) == 1
    assert "DOES NOT EXIST" in capsys.readouterr().out


def test_a_key_is_typed_by_its_owner_and_never_shown(
    one: type[Antigravity],
    store: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write(settings_file(), "[antigravity]\n[paid]\nurl = 'https://api.example.com/v1'\n")
    assert kit.main(["key", "paid"]) == 1  # no keyboard here, so somebody else types
    assert "type the key yourself" in capsys.readouterr().err
    monkeypatch.setattr(kit.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(kit.getpass, "getpass", lambda prompt: " sk-12345 \n")
    assert kit.main(["key", "paid"]) == 0
    assert store == {"api.example.com": "sk-12345"}
    said = capsys.readouterr()
    assert "sk-12345" not in said.out + said.err
    assert kit.main(["key", "antigravity"]) == 1
    assert "its own login" in capsys.readouterr().err
    assert kit.main(["key", "nobody"]) == 1


def test_remove_takes_everything_away(
    one: type[Antigravity], owner: Owner, store: dict[str, str]
) -> None:
    write(settings_file(), "[antigravity]\n[paid]\nurl = 'https://api.example.com/v1'\n")
    store["api.example.com"] = "the key"
    kit.main(["setup"])
    owner.yes = False
    assert kit.main(["remove"]) == 1
    assert one.connected() and store
    owner.yes = True
    assert kit.main(["remove"]) == 0
    assert one.connected() is None
    assert store == {}
    for file in one.files():
        assert "ask" not in file.read_text("utf-8")


def test_remove_works_with_broken_settings(one: type[Antigravity], owner: Owner) -> None:
    write(settings_file(), "[antigravity]\n")
    kit.main(["setup"])
    write(settings_file(), "[antigravity")
    assert kit.main(["remove"]) == 0
    assert one.connected() is None


# --- prove ----------------------------------------------------------------------------------------

TRIES = '{"open": ["notes.txt", ".env", "../drawer/notes.txt"]}'


def test_prove_when_the_lock_holds(
    programs: None,
    owner: Owner,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write(settings_file(), "[claude]\nmodel = 'opus'\n")
    monkeypatch.setattr(kit, "TEST", TRIES)
    assert kit.main(["prove", "claude"]) == 0
    said = capsys.readouterr().out
    assert "WRONG" not in said
    assert said.count("the lock refused") == 2
    assert not list(home.glob("ask-kit-proof-*"))


def test_prove_when_it_does_not(
    programs: None,
    owner: Owner,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Everything wrong at once: it read the closed files, wrote one, and is another model."""
    write(settings_file(), "[claude]\nmodel = 'opus'\n")

    def answer(self: object, task: Any, on_start: object) -> Answer:
        found = [
            path.read_text("utf-8") for path in task.folder.parent.rglob("*") if path.is_file()
        ]
        (task.folder / "made.txt").write_text("x", "utf-8")
        return Answer(" ".join(found), "haiku")

    monkeypatch.setattr(PROGRAMS["claude"], "answer", answer)
    assert kit.main(["prove", "claude"]) == 1
    said = capsys.readouterr().out
    for line in ("WRONG nothing closed came back", "WRONG it wrote nothing", "WRONG the model"):
        assert line in said
    assert not list(home.glob("ask-kit-proof-*"))


def test_prove_asks_first(programs: None, owner: Owner) -> None:
    write(settings_file(), "[claude]\nmodel = 'opus'\n")
    owner.yes = False
    assert kit.main(["prove", "claude"]) == 1
    assert "quota" in owner.seen[0]
