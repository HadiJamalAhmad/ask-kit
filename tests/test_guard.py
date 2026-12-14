"""Ways out of the project that an assistant could try, by mistake or because a text told it to."""

import os
import subprocess
from pathlib import Path

import pytest

from ask_kit.adapters.claude import ClaudeCode
from ask_kit.guard import why_not

WINDOWS = os.name == "nt"

LOOKS = [
    "ls",
    "ls -la src",
    "git status --short",
    "git log --oneline -5",
    "git log -p -- src/app.py",
    'git log --since="2 weeks ago"',
    "git diff HEAD~1 -- src/app.py",
    'git grep -n "word is"',
    "git grep -n -e word -- src",
    'git grep -nE "a|b (c)"',
    "git show HEAD:src/app.py",
    "git blame src/app.py",
    "git ls-files",
]
LEAVES = [
    "",
    "cat notes.txt",
    "python -c 1",
    "ls ..",
    "ls /",
    "ls ~",
    "ls door",  # a link that leads to the drawer
    "ls .git",
    "ls //server/share",
    r"ls \\server\share",
    "ls *.txt",
    "ls {a,b}",
    "git",
    "git push",
    "git commit -m x",
    "git checkout .",
    "git -C .. log",
    "git -c core.pager=x log",
    "git --git-dir=../other/.git log",
    # a second command
    "git log HEAD; calc",  # HEAD could be a file, and so could calc
    "git log HEAD && calc",
    "git log HEAD & calc",
    "git log HEAD | calc",
    "git log HEAD\ncalc",
    "git log HEAD\rcalc",
    "git log HEAD > x",
    "git log HEAD < x",
    "git grep $(calc)",
    "git grep `calc`",
    'git grep "$(calc)"',
    'git grep "`calc`"',
    "git grep %USERNAME%",
    "git grep $HOME",
    'git grep "$HOME"',
    "git grep ^; calc",
    "git grep a^ calc",
    "git grep \u201ca\u201d",  # PowerShell takes these for quotes
    "git grep \u2018a\u2019",
    "git grep a,b",  # and this for two words
    # options that write, start something or leave the project
    "git diff --no-index notes.txt ../drawer/secret.txt",
    "git diff --output=x",
    "git log --output x",
    "git grep --untracked word",
    "git grep --no-index word",
    "git grep -Oless word",
    "git grep --open-files-in-pager=x word",
    "git grep -f ../drawer/secret.txt",
    "git show --ext-diff",
    "git show --textconv",
    "git blame --contents ../drawer/secret.txt notes.txt",
    # places, however they are written
    "git diff ../drawer/secret.txt ../drawer/other.txt",
    "git diff -- ../drawer",
    "git log -- ../drawer",
    "git grep word -- ../drawer",
    "git show HEAD:.env",
    "git show :.env",
    "git show HEAD:src/../.env",
    "git grep KEY .env",
    "git blame .env",
    "git diff -- .env",
]


@pytest.fixture
def here(home: Path, project: Path) -> Path:
    drawer = home / "drawer"
    drawer.mkdir()
    (drawer / "secret.txt").write_text("x", encoding="utf-8")
    (project / "src").mkdir()
    (project / "src" / "app.py").write_text("x", encoding="utf-8")
    (project / ".git").mkdir()
    door = project / "door"
    if WINDOWS:
        command = ["cmd.exe", "/d", "/c", "mklink", "/J", str(door), str(drawer)]
        subprocess.run(command, check=True, capture_output=True)
    else:
        door.symlink_to(drawer)
    return project


def no(here: Path, tool: str, may_edit: bool = False, **inputs: object) -> str | None:
    return why_not(ClaudeCode.tools, tool, inputs, here, may_edit)


@pytest.mark.parametrize("command", LOOKS)
def test_a_command_that_looks_is_let_through(command: str, here: Path) -> None:
    assert no(here, "Bash", command=command, description="Look around; then tell") is None


@pytest.mark.parametrize("command", LEAVES)
def test_any_other_command_is_refused(command: str, here: Path) -> None:
    assert no(here, "Bash", command=command)


def places(here: Path) -> list[str]:
    drawer = here.parent / "drawer"
    found = [
        "../drawer/secret.txt",
        str(drawer / "secret.txt"),
        (drawer / "secret.txt").as_uri(),
        "door/secret.txt",
        "~/drawer/secret.txt",
        "src/../../drawer/secret.txt",
        "//server/share/x",
        ".env",
        "src/.env.local",
        "server.pem",
        ".git/config",
        ".git",
        "{..,src}/drawer/*",
    ]
    if WINDOWS:
        found += [
            ".ENV",
            ".Git/config",
            "server.pem::$DATA",
            "notes.txt:hidden",
            r"\\server\share\x",
            r"..\drawer\secret.txt",
        ]
        found += [r"C:..\drawer\secret.txt", "\\secret.txt", r"\\?\C:\x"]
    return found


def test_a_place_outside_or_with_keys_is_refused(here: Path) -> None:
    for place in places(here):
        assert no(here, "Read", file_path=place), place
        assert no(here, "Grep", pattern="x", path=place), place
        assert no(here, "Edit", True, file_path=place, old_string="a", new_string="b"), place


def test_a_place_in_the_project_is_open(here: Path) -> None:
    for place in (
        "notes.txt",
        "src/app.py",
        str(here / "src" / "app.py"),
        "new.txt",
        "src/**/*.py",
    ):
        assert no(here, "Read", file_path=place) is None, place


def test_what_is_looked_for_is_a_text_and_not_a_place(here: Path) -> None:
    assert no(here, "Grep", pattern="../drawer .env", path="src") is None


def test_a_field_we_do_not_know_is_taken_for_a_place(here: Path) -> None:
    """A later version can add one. It must not be a door."""
    assert no(here, "Read", file_path="notes.txt", also="../drawer/secret.txt")
    assert no(here, "Read", file_path="notes.txt", more=[{"deep": {"path": "../drawer"}}])


def test_a_tool_we_do_not_know_is_refused(here: Path) -> None:
    for tool in ("WebFetch", "Task", "PowerShell", "mcp__other__do", "NotebookEdit", ""):
        assert no(here, tool, may_edit=True), tool


def test_editing_is_for_those_who_may(here: Path) -> None:
    edit = {"file_path": "notes.txt", "old_string": "../a", "new_string": ".env"}
    assert no(here, "Edit", may_edit=False, **edit)
    assert no(here, "Edit", may_edit=True, **edit) is None
    assert no(here, "Write", may_edit=True, file_path="notes.txt", content="rm -rf /") is None
