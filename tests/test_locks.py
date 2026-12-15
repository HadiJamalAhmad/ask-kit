"""Every option that locks a program is still there.

The real programs showed that these work (tests/real_programs.py). The tests that need no program
cannot see when one is lost, so a change here means: run that again.
"""

import json
import os
import subprocess
import tomllib
from pathlib import Path

import pytest

from ask_kit.adapters import codex as codex_module
from ask_kit.adapters.codex import Codex, own_folder
from ask_kit.assistant import Task
from ask_kit.places import SECRET_FILES
from ask_kit.registry import PROGRAMS


def started(
    name: str, project: Path, home: Path, may_edit: bool = False, **more: object
) -> tuple[str, dict[str, str], Path]:
    """(the command in one line, its variables, its scratch folder)"""
    scratch = home / f"scratch-{may_edit}"
    scratch.mkdir(exist_ok=True)
    program = PROGRAMS[name]({"model": "m", "effort": "low"})
    task = Task("x", project, may_edit, **more)  # type: ignore[arg-type]
    command, variables = program.command(task, scratch)
    return " ".join(command), variables, scratch


def test_claude(programs: None, project: Path, home: Path) -> None:
    command, variables, scratch = started("claude", project, home)
    for words in (
        "--setting-sources  --strict-mcp-config",  # none of its owner's own settings or tools
        "--disable-slash-commands",
        "--permission-mode dontAsk",
        "--tools Read,Glob,Grep,Bash ",
        "--model m --effort low",
    ):
        assert words in f"{command} "
    settings = json.loads((scratch / "settings.json").read_text("utf-8"))
    assert settings["permissions"]["blockReadsOutsideWorkingDirectories"] is True
    assert len(settings["permissions"]["deny"]) == len(SECRET_FILES)
    (hook,) = settings["hooks"]["PreToolUse"]
    assert hook["matcher"] == "*"
    assert hook["hooks"][0]["onFailure"] == "block"
    assert variables["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    command, _, _ = started("claude", project, home, may_edit=True)
    assert "--permission-mode acceptEdits" in command
    assert "Bash,Edit,Write " in command


def test_vibe(programs: None, project: Path, home: Path) -> None:
    command, variables, scratch = started("vibe", project, home)
    assert "--approval-policy ask" in command
    assert "--enabled-tools=read_file --enabled-tools=bash --model m --thinking low" in command
    assert Path(variables["VIBE_HOME"]) == scratch / "vibe"
    config = tomllib.loads((scratch / "vibe" / "config.toml").read_text("utf-8"))
    assert config["outside_workdir"] == "deny"
    for door in ("auto_approve", "connectors", "mcp", "subagents", "background_processes"):
        assert config[f"enable_{door}"] is False
    assert config["tools"]["bash"] == {"permission": "ask", "allowlist": ["git", "ls"]}
    (hook,) = tomllib.loads((scratch / "vibe" / "hooks.toml").read_text("utf-8"))["hooks"]
    assert (hook["type"], hook["strict"]) == ("pre_tool", True)
    command, _, _ = started("vibe", project, home, may_edit=True)
    assert "--approval-policy accept-edits" in command
    assert "--enabled-tools=write_file --enabled-tools=edit" in command


def options(command: str) -> dict[str, object]:
    """What is after each -c, as Codex reads it."""
    parts = command.split(" -c ")[1:]
    return tomllib.loads("\n".join(part.partition(" --output-last")[0] for part in parts))


def test_codex(programs: None, project: Path, home: Path) -> None:
    (project / "sub").mkdir()
    (project / "sub" / "server.pem").write_text("x", "utf-8")
    (project / "node_modules").mkdir()
    (project / "node_modules" / "example.pem").write_text("x", "utf-8")
    command, _, _ = started("codex", project, home)
    assert "exec --ignore-user-config --ephemeral" in command
    assert "--model m" in command
    found = options(command)
    assert found["approval_policy"] == "never"
    assert found["default_permissions"] == "kit"
    assert found["project_doc_max_bytes"] == 0
    assert found["features"] == {"shell_snapshot": False}
    assert found["model_reasoning_effort"] == "low"
    if os.name == "nt":
        assert found["windows"] == {"sandbox": "mxc"}
    assert found["permissions"] == {
        "kit": {
            "filesystem": {
                ":minimal": "read",
                ":workspace_roots": {".": "read"},
                str(project / ".env"): "deny",
                str(project / "sub" / "server.pem"): "deny",
                **({} if os.name == "nt" else {str(own_folder("installed")): "read"}),
            }
        }
    }


def test_codex_that_may_edit(programs: None, project: Path, home: Path) -> None:
    command, _, _ = started("codex", project, home, may_edit=True, history=home / ".git")
    (kit,) = options(command)["permissions"].values()  # type: ignore[attr-defined]
    assert kit["filesystem"][":workspace_roots"] == {".": "write"}
    assert kit["filesystem"][str(home / ".git")] == "read"


def test_codex_can_read_its_own_program_inside_its_lock(tmp_path: Path) -> None:
    """Found on Linux: without it, Codex cannot start itself in its lock and every command fails."""
    alone = tmp_path / "bin" / "codex"
    assert own_folder(str(alone)) == tmp_path / "bin"
    package = tmp_path / "lib" / "node_modules" / "@openai" / "codex"
    binary = (
        package / "node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl/bin/codex"
    )
    binary.parent.mkdir(parents=True)
    binary.write_text("x", "utf-8")
    starter = package / "bin" / "codex.js"
    assert own_folder(str(starter)) == binary.parent.parent
    assert own_folder(str(tmp_path / "other" / "bin" / "codex.js")) == tmp_path / "other"


def test_a_task_lets_codex_read_its_own_program_outside_windows(
    programs: None, project: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(codex_module, "WINDOWS", False)
    command, _, _ = started("codex", project, home)
    (kit,) = options(command)["permissions"].values()  # type: ignore[attr-defined]
    assert kit["filesystem"][str(own_folder("installed"))] == "read"


@pytest.mark.parametrize("locks", [True, False])
def test_codex_tries_its_lock_on_every_system(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, locks: bool
) -> None:
    tried: list[list[str]] = []

    def run(command: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        tried.append(command)
        out = b"LOCKED\n" if locks else b""
        return subprocess.CompletedProcess(command, 1, out, b"bwrap: execvp codex: No such file")

    monkeypatch.setattr(codex_module, "WINDOWS", False)
    monkeypatch.setattr(Codex, "executable", classmethod(lambda cls: str(tmp_path / "codex")))
    monkeypatch.setattr(codex_module.subprocess, "run", run)
    said = Codex({}).problem()
    assert (said is None) == locks
    if not locks:
        assert "cannot be locked" in str(said) and "bwrap" in str(said)
    (command,) = tried
    assert command[-3:] == ["--", "echo", "LOCKED"]
    assert (
        json.dumps(str(tmp_path)) in command[command.index("sandbox") + 4]
    )  # its own folder is readable


@pytest.mark.parametrize("may_edit", [False, True])
def test_antigravity(programs: None, project: Path, home: Path, may_edit: bool) -> None:
    shut = home / "Taxes"
    _, _, scratch = started("antigravity", project, home, may_edit, closed=(shut,))
    settings = json.loads((scratch / "settings.json").read_text("utf-8"))
    assert settings["allowNonWorkspaceAccess"] is False
    deny = settings["permissions"]["deny"]
    assert {"mcp(*)", "read_url(*)", f"read_file({shut.as_posix()})"} <= set(deny)
    assert ("write_file(*)" in deny) is not may_edit
