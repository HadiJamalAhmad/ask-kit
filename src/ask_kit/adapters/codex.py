"""OpenAI Codex: the `codex` command, and the VS Code panel that shares its settings.

It is the only one whose lock is made by the system itself, so it may run any command: none can
leave the project. On Windows this takes the newest of Codex's three locks, called MXC. The two
older ones need to read the whole disk, and one of them leaves the folders it closed shut for the
owner's own Codex chats. Without MXC, Codex can ask the others but cannot be asked.

Docs: https://learn.chatgpt.com/docs/permissions and .../docs/windows/windows-sandbox
"""

import json
import os
import re
import subprocess
import tomllib
from pathlib import Path
from typing import Any

from ask_kit.assistant import (
    SERVER,
    WINDOWS,
    Answer,
    Program,
    Task,
    find,
    set_up_by,
    start_of,
)
from ask_kit.files import write
from ask_kit.places import holds_keys
from ask_kit.settings import Refused

# Other people's code: large, and the keys in it are only examples.
NOT_SEARCHED = {"node_modules", ".venv", "venv", "__pycache__"}
MODEL = re.compile(r"^model:\s*(\S+)", re.M)
# You have 5 minutes to say yes, then the other one has the time in the settings. Codex by itself
# would give up after one minute. And our window asks you, so Codex need not ask as well.
TOOL_LINES = 'default_tools_approval_mode = "approve"\ntool_timeout_sec = 7200\n'


class Codex(Program):
    key, title, provider = "codex", "Codex", "OpenAI"
    own_variables = ("OPENAI_", "CODEX_")

    @classmethod
    def executable(cls) -> str | None:
        return find(
            "codex",
            "AppData/Local/Programs/OpenAI/Codex/bin/codex.exe",
            ".local/bin/codex",
        )

    @classmethod
    def start_of(cls) -> list[str]:
        return start_of(cls.executable() or "codex")

    @classmethod
    def home(cls) -> Path:
        return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")

    def problem(self) -> str | None:
        missing = super().problem()
        if missing:
            return missing
        if WINDOWS:
            lock = ["-c", 'windows.sandbox="mxc"', "-P", ":read-only"]
            words = ["cmd.exe", "/d", "/c", "echo", "LOCKED"]
        else:  # the lock a task gets: one that is too tight stops every command at once
            reach = {":minimal": "read", ":workspace_roots": {".": "read"}, **self._own_folder()}
            lock = [
                "-c",
                'default_permissions="kit"',
                "-c",
                f"permissions.kit.filesystem={toml(reach)}",
            ]
            words = ["echo", "LOCKED"]
        command = [*self.start_of(), "sandbox", *lock, "--", *words]
        said = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        if b"LOCKED" in said.stdout:
            return None
        if WINDOWS:
            return (
                f"{self.label} cannot be locked in one project on this Windows: that takes Windows "
                "11 24H2 or later, up to date, and a recent Codex. It can still ask the others"
            )
        why = said.stderr.decode(errors="replace").strip().splitlines()[-1:] or ["no reason given"]
        return (
            f"{self.label} cannot be locked in one project on this computer ({why[0][:200]}). "
            "It can still ask the others"
        )

    @classmethod
    def _own_folder(cls) -> dict[str, str]:
        """On Linux, Codex starts itself again inside its lock: its own folder must be readable
        there, or every command ends at once. It holds only its program."""
        executable = cls.executable()
        return {str(own_folder(executable)): "read"} if executable and not WINDOWS else {}

    def command(self, task: Task, scratch: Path) -> tuple[list[str], dict[str, str]]:
        own = {".": "write" if task.may_edit else "read"}
        reach: dict[str, Any] = {":minimal": "read", ":workspace_roots": own}
        reach |= self._own_folder()
        reach |= {str(path): "deny" for path in with_keys_in(task.folder)}
        if task.history:
            reach[str(task.history)] = "read"
        options: dict[str, Any] = {
            "approval_policy": "never",
            "default_permissions": "kit",
            "permissions.kit.filesystem": reach,
            # Before each command it reloads a copy of its owner's shell, kept outside the project:
            # locked out of it, every command fails at once. The copy can hold keys, too.
            "features.shell_snapshot": False,
            "project_doc_max_bytes": 0,  # its owner's own rules can ask for other work than this
            "skills.include_instructions": False,
            "shell_environment_policy.ignore_default_excludes": False,
            # git stops when it cannot open its owner's settings, or when the folder is not its own.
            "shell_environment_policy.set": {
                "GIT_CONFIG_GLOBAL": "",
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "safe.directory",
                "GIT_CONFIG_VALUE_0": "*",
            },
        }
        if WINDOWS:
            options["windows.sandbox"] = "mxc"
        if self.effort:
            options["model_reasoning_effort"] = self.effort
        command = [*self.start_of(), "exec", "--ignore-user-config", "--ephemeral"]
        command += ["--skip-git-repo-check", "--cd", str(task.folder)]
        command += ["--model", self.model] if self.model else []
        for name, value in options.items():
            command += ["-c", f"{name}={toml(value)}"]
        return [*command, "--output-last-message", str(scratch / "answer.txt"), "-"], {}

    def read(self, out: str, err: str, scratch: Path) -> Answer:
        path, model = scratch / "answer.txt", MODEL.search(err)
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        return Answer(text, model.group(1) if model else "")

    # --- its own settings

    @classmethod
    def _config(cls) -> dict[str, Any]:
        path = cls.files()[0]
        return tomllib.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}

    @classmethod
    def chosen(cls) -> dict[str, str]:
        mine = cls._config()
        found = {"model": mine.get("model"), "effort": mine.get("model_reasoning_effort")}
        return {line: value for line, value in found.items() if isinstance(value, str) and value}

    @classmethod
    def files(cls) -> list[Path]:
        return [cls.home() / "config.toml"]

    @classmethod
    def connected(cls) -> list[str] | None:
        server = (cls._config().get("mcp_servers") or {}).get(SERVER)
        return [server.get("command"), *server.get("args", [])] if server else None

    @classmethod
    def connect(cls, server: list[str]) -> None:
        cls._mcp("add", SERVER, "--", *server)
        # Its command has no option for these two lines, so they are added below the title.
        path, title = cls.files()[0], f"[mcp_servers.{SERVER}]\n"
        new = path.read_text(encoding="utf-8").replace(title, title + TOOL_LINES, 1)
        if tomllib.loads(new)["mcp_servers"][SERVER].get("tool_timeout_sec") != 7200:
            raise Refused(f"{path} has an unexpected shape, so the tool would stop after a minute")
        write(path, new)

    @classmethod
    def disconnect(cls) -> None:
        cls._mcp("remove", SERVER)

    @classmethod
    def _mcp(cls, *words: str) -> None:
        # It asks Windows for the home folder, where the others read a variable. Told which one to
        # take, it cannot change another file than the one we copied and will check.
        cls.home().mkdir(parents=True, exist_ok=True)
        set_up_by([*cls.start_of(), "mcp", *words], CODEX_HOME=str(cls.home()))


def toml(value: object) -> str:
    """A value as `codex -c` reads it."""
    if isinstance(value, dict):
        return "{" + ",".join(f"{toml(name)}={toml(item)}" for name, item in value.items()) + "}"
    return json.dumps(value, ensure_ascii=False)


def own_folder(executable: str) -> Path:
    """The folder of the program that really runs. Installed by npm, `codex` is a starter script,
    and the program is in a package of its own below it."""
    real = Path(executable).resolve()
    if real.suffix not in (".js", ".mjs"):
        return real.parent
    package = real.parent.parent
    found = sorted(package.glob("node_modules/@openai/codex-*/vendor/*/bin/codex"))
    return found[0].parent.parent if found else package


def with_keys_in(project: Path) -> list[Path]:
    """The files and folders of the project that can hold keys."""
    found = []
    for folder, below, files in os.walk(project):
        below[:] = [name for name in below if name not in NOT_SEARCHED]
        found += [Path(folder, name) for name in (*below, *files) if holds_keys(name)]
        below[:] = [name for name in below if not holds_keys(name)]
    return found
