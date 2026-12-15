import json
import os
import stat
from pathlib import Path

import pytest

from ask_kit import files
from ask_kit.files import back_up, change_json, remove, write
from ask_kit.settings import Refused


def test_a_file_we_cannot_read_is_left_alone(home: Path) -> None:
    """Taken for an empty one, its owner would lose every setting in it."""
    for text in ('{"a": 1,}', "[1, 2]"):
        (home / "settings.json").write_text(text, encoding="utf-8")
        with pytest.raises(Refused, match="left alone"):
            change_json(home / "settings.json", lambda data: data.update(b=2))
        assert (home / "settings.json").read_text(encoding="utf-8") == text


def test_a_change_keeps_the_rest(home: Path) -> None:
    write(home / "new" / "settings.json", '{"é": 1}')
    change_json(home / "new" / "settings.json", lambda data: data.update(b=2))
    assert json.loads((home / "new" / "settings.json").read_text("utf-8")) == {"é": 1, "b": 2}
    assert [path.name for path in (home / "new").iterdir()] == ["settings.json"]


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps links for administrators")
def test_a_link_stays_a_link_and_a_private_file_private(home: Path) -> None:
    real = home / "dotfiles.json"
    write(real, "{}")
    real.chmod(0o600)
    (home / "link.json").symlink_to(real)
    write(home / "link.json", '{"a": 1}')
    assert (home / "link.json").is_symlink()
    assert real.read_text("utf-8") == '{"a": 1}'
    assert stat.S_IMODE(real.stat().st_mode) == 0o600


def test_a_folder_goes_with_its_read_only_files(home: Path) -> None:
    write(home / "task" / "deep" / "login.txt", "x")
    (home / "task" / "deep" / "login.txt").chmod(stat.S_IREAD)
    remove(home / "task")
    assert not (home / "task").exists()
    remove(home / "task")  # a second time is no trouble


def test_a_folder_goes_with_its_read_only_folders(home: Path) -> None:
    """Found on Linux: Vibe makes folders of its own that cannot be written in."""
    write(home / "task" / "plugins" / "skills" / "SKILL.md", "x")
    (home / "task" / "plugins" / "skills").chmod(stat.S_IREAD | stat.S_IEXEC)
    (home / "task" / "plugins").chmod(stat.S_IREAD | stat.S_IEXEC)
    remove(home / "task")
    assert not (home / "task").exists()


def test_what_cannot_be_deleted_is_told(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (home / "task").mkdir()
    monkeypatch.setattr(files.shutil, "rmtree", lambda *_, **__: None)
    monkeypatch.setattr(files.time, "sleep", lambda _: None)
    with pytest.raises(Refused, match="delete it yourself"):
        remove(home / "task")


def test_a_backup_says_where_each_file_was(home: Path) -> None:
    write(home / "a" / "settings.json", "1")
    write(home / "b" / "settings.json", "2")
    folder = back_up([home / "a" / "settings.json", home / "b" / "settings.json", home / "none"])
    assert folder
    where = json.loads((folder / "where.json").read_text("utf-8"))
    assert where == [str(home / "a" / "settings.json"), str(home / "b" / "settings.json")]
    assert (folder / "1-settings.json").read_text("utf-8") == "2"
    assert back_up([home / "none"]) is None
