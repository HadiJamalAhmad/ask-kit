"""Claude Code: the `claude` command, and the VS Code panel that shares its settings.

Docs: https://code.claude.com/docs/en/hooks and https://code.claude.com/docs/en/permissions
"""

import json
import os
from pathlib import Path
from typing import Any

from ask_kit import filters
from ask_kit.assistant import SERVER, Guarded, Task, Tools, find, guard_program, set_up_by, start_of
from ask_kit.files import read_json, write
from ask_kit.places import SECRET_FILES
from ask_kit.settings import Refused


class ClaudeCode(Guarded):
    key, title, provider = "claude", "Claude Code", "Anthropic"
    own_variables = ("ANTHROPIC_", "CLAUDE_")
    tools = Tools(
        look={"Read": (), "Glob": (), "Grep": ("pattern",)},
        run={"Bash": ("command", "description")},
        edit={"Edit": ("old_string", "new_string"), "Write": ("content",)},
    )

    @classmethod
    def executable(cls) -> str | None:
        return find("claude", ".local/bin/claude.exe", ".local/bin/claude")

    @classmethod
    def start_of(cls) -> list[str]:
        return start_of(cls.executable() or "claude")

    def start(self, task: Task, scratch: Path) -> tuple[list[str], dict[str, str]]:
        guard = {
            "type": "command",
            "command": str(guard_program()),
            "args": [self.key],  # with this field, no shell is involved
            "timeout": 20,
            "onFailure": "block",
        }
        settings = {
            "autoMemoryEnabled": False,
            "permissions": {
                "blockReadsOutsideWorkingDirectories": True,
                # Its search tool reads whole folders: the guard only sees the folder's name.
                "deny": [f"Read(//**/{name})" for name in SECRET_FILES],
            },
            "hooks": {"PreToolUse": [{"matcher": "*", "hooks": [guard]}]},
        }
        write(scratch / "settings.json", json.dumps(settings))
        tools = [*self.tools.look, *self.tools.run, *(self.tools.edit if task.may_edit else ())]
        command = [*self.start_of(), "-p", "--output-format", "stream-json", "--verbose"]
        # Without its owner's settings, which may allow more. They also choose the model, so the
        # model has to be named: left alone, it can pick an older one.
        command += ["--settings", str(scratch / "settings.json"), "--setting-sources", ""]
        command += ["--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"]
        command += ["--permission-mode", "acceptEdits" if task.may_edit else "dontAsk"]
        command += ["--tools", ",".join(tools), "--allowedTools", "Bash(git:*),Bash(ls:*)"]
        command += ["--model", self.model] if self.model else []
        command += ["--effort", self.effort] if self.effort else []
        return command, {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "DISABLE_AUTOUPDATER": "1"}

    def said(self, out: str, scratch: Path) -> tuple[str, str]:
        text = model = ""
        for line in out.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "assistant":  # a smaller model can help it: the last one wrote
                model = (event.get("message") or {}).get("model") or model
            elif event.get("type") == "result":
                text = str(event.get("result") or "")
                if event.get("is_error"):
                    raise Refused(f"{self.label} did not answer: {filters.redact(text)[:600]}")
        return text, model

    @classmethod
    def call(cls, message: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return message["tool_name"], message["tool_input"]

    @classmethod
    def refusal(cls, reason: str) -> dict[str, Any]:
        decision = {"permissionDecision": "deny", "permissionDecisionReason": reason}
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", **decision}}

    # --- its own settings

    @classmethod
    def moved(cls) -> Path | None:
        """Where its owner told it to keep its settings, if not in the home folder."""
        elsewhere = os.environ.get("CLAUDE_CONFIG_DIR")
        return Path(elsewhere) if elsewhere else None

    @classmethod
    def chosen(cls) -> dict[str, str]:
        mine = read_json((cls.moved() or Path.home() / ".claude") / "settings.json")
        found = {"model": mine.get("model"), "effort": mine.get("effortLevel")}
        return {line: value for line, value in found.items() if isinstance(value, str) and value}

    @classmethod
    def files(cls) -> list[Path]:
        return [(cls.moved() or Path.home()) / ".claude.json"]

    @classmethod
    def connected(cls) -> list[str] | None:
        server = (read_json(cls.files()[0]).get("mcpServers") or {}).get(SERVER)
        return [server.get("command"), *server.get("args", [])] if server else None

    @classmethod
    def connect(cls, server: list[str]) -> None:
        # Its own command writes the file, because an open chat writes to that file too.
        set_up_by([*cls.start_of(), "mcp", "add", "--scope", "user", SERVER, "--", *server])

    @classmethod
    def disconnect(cls) -> None:
        set_up_by([*cls.start_of(), "mcp", "remove", "--scope", "user", SERVER])
