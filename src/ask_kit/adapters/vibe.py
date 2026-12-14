"""Mistral Vibe: the `vibe` command, and the VS Code panel that shares its settings.

Docs: https://docs.mistral.ai/vibe/code/cli/hooks
"""

import os
import shutil
import tomllib
from pathlib import Path
from typing import Any

from ask_kit.assistant import SERVER, Guarded, Task, Tools, find, guard_program, set_up_by, start_of
from ask_kit.files import read_json, write

# Its owner's settings stay out: they can allow more. Whatever is not allowed here would need a
# yes, and nobody is there to give it, so it is refused and the task goes on.
CONFIG = """\
outside_workdir = "deny"
enable_auto_approve = false
enable_connectors = false
enable_mcp = false
enable_subagents = false
enable_background_processes = false
enable_auto_update = false
enable_update_checks = false
enable_telemetry = false

[tools.bash]
permission = "ask"
allowlist = ["git", "ls"]
"""


class Vibe(Guarded):
    key, title, provider = "vibe", "Vibe", "Mistral"
    own_variables = ("MISTRAL_", "VIBE_")
    tools = Tools(
        look={"file_system.read_file": ()},
        run={"file_system.bash": ("command",)},
        edit={
            "file_system.write_file": ("content",),
            "file_system.edit": ("old_string", "new_string"),
        },
    )

    @classmethod
    def executable(cls) -> str | None:
        return find("vibe", ".local/bin/vibe.exe", ".local/bin/vibe")

    @classmethod
    def home(cls) -> Path:
        return Path(os.environ.get("VIBE_HOME") or Path.home() / ".vibe")

    def start(self, task: Task, scratch: Path) -> tuple[list[str], dict[str, str]]:
        home = scratch / "vibe"
        write(home / "config.toml", CONFIG)
        # By name, because the shell that starts it is Git Bash on some computers and PowerShell on
        # others. `strict`: when the guard itself fails, the call is refused.
        write(
            home / "hooks.toml",
            f'[[hooks]]\nname = "ask-kit"\ntype = "pre_tool"\n'
            f'command = "{guard_program().stem} {self.key}"\ntimeout = 20\nstrict = true\n',
        )
        if (self.home() / ".env").is_file():  # where some installations keep its login
            shutil.copy2(self.home() / ".env", home / ".env")
        command = [*start_of(self.executable() or "vibe"), "-p"]
        # Not --trust: a project's own .vibe folder could loosen all this.
        command += ["--approval-policy", "accept-edits" if task.may_edit else "ask"]
        command += ["--output-dir", str(scratch / "export")]
        tools = [*self.tools.look, *self.tools.run, *(self.tools.edit if task.may_edit else ())]
        command += [f"--enabled-tools={tool.partition('.')[2]}" for tool in tools]  # and no other
        command += ["--model", self.model] if self.model else []
        command += ["--thinking", self.effort] if self.effort else []
        return command, {"VIBE_HOME": str(home)}

    def said(self, out: str, scratch: Path) -> tuple[str, str]:
        export = read_json(scratch / "export" / "export.json")
        return out, str((export.get("config") or {}).get("active_model") or "")

    @classmethod
    def call(cls, message: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return message["tool_name"], message["tool_input"]

    @classmethod
    def refusal(cls, reason: str) -> dict[str, Any]:
        return {"decision": "deny", "reason": reason}

    # --- its own settings

    @classmethod
    def _config(cls) -> dict[str, Any]:
        path = cls.files()[0]
        return tomllib.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}

    @classmethod
    def chosen(cls) -> dict[str, str]:
        model = cls._config().get("active_model")
        return {"model": model} if isinstance(model, str) and model else {}

    @classmethod
    def files(cls) -> list[Path]:
        return [cls.home() / "config.toml"]

    @classmethod
    def connected(cls) -> list[str] | None:
        servers = cls._config().get("mcp_servers") or []
        server = next((s for s in servers if s.get("name") == SERVER), None)
        if server is None:
            return None
        command = server.get("command")
        return [*(command if isinstance(command, list) else [command]), *server.get("args", [])]

    @classmethod
    def connect(cls, server: list[str]) -> None:
        program, *words = server
        command = [*start_of(cls.executable() or "vibe"), "mcp", "add", SERVER]
        command += ["--transport=stdio", f"--command={program}", *(f"--arg={w}" for w in words)]
        # Its owner has 5 minutes to say yes, then the other one has the time in the settings.
        set_up_by([*command, "--tool-timeout-sec=7200"])

    @classmethod
    def disconnect(cls) -> None:
        set_up_by([*start_of(cls.executable() or "vibe"), "mcp", "remove", SERVER])
