from pathlib import Path

import pytest

from ask_kit.places import holds_keys, why_closed, within


@pytest.mark.parametrize(
    "name", [".env", ".ENV", ".env.local", ".envrc", "Server.PEM", "id_rsa.old", "secrets.toml"]
)
def test_names_that_hold_keys(name: str) -> None:
    assert holds_keys(name)


@pytest.mark.parametrize("name", ["env.py", "keys.py", "secrets.py", "monkey.txt", "environment"])
def test_names_that_only_look_like_it(name: str) -> None:
    assert not holds_keys(name)


def test_a_folder_is_the_same_however_it_is_written(home: Path) -> None:
    taxes = home / "Impôts"
    taxes.mkdir()
    assert within(taxes, taxes)
    assert within(home / "IMPÔTS" / "2026", taxes)
    assert within(home / "Impo\u0302ts" / "2026", taxes)  # as macOS can write the same letter
    assert not within(home / "Impôts 2", taxes)
    assert not within(home, taxes)


def test_the_git_folder_is_closed_however_it_is_written(project: Path) -> None:
    """On a Mac, .GIT opens .git too."""
    for place in (".git", ".GIT/config", "sub/.Git/hooks/x"):
        assert why_closed(place, project), place
    assert why_closed(".gitignore", project) is None


def test_another_computer_is_not_even_looked_at(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Windows, only looking at a place on a server sends that server the owner's login."""

    def resolve(self: Path, strict: bool = False) -> Path:
        raise AssertionError(f"looked at {self}")

    monkeypatch.setattr(Path, "resolve", resolve)
    for place in ("//server/share/x", r"\\server\share\x", "file://server/share/x"):
        assert why_closed(place, project), place


def test_a_place_written_as_an_address(project: Path, home: Path) -> None:
    inside, outside = project / "notes.txt", home / "letter.txt"
    for address in (inside.as_uri(), f"FILE://localhost{inside.as_uri()[7:]}", "file:notes.txt"):
        assert why_closed(address, project) is None, address
    for address in (outside.as_uri(), "file:../letter.txt", "file:////server/x", "file:.env"):
        assert why_closed(address, project), address
