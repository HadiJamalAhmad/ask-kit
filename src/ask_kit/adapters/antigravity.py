"""Google Antigravity: the `agy` command, and the app or VS Code panel that shares its settings.

Its login only works from its usual home, so its owner's settings apply too. And it has no guard for
one session only: ours is always in its settings, and asleep unless ask-kit started it.
"""

import json
from pathlib import Path
from typing import Any

from ask_kit.assistant import (
    RULES,
    SERVER,
    WINDOWS,
    Guarded,
    Task,
    Tools,
    find,
    guard_program,
    start_of,
)
from ask_kit.files import change_json, read_json, write

ALLOWED = f"mcp({SERVER}/ask_assistant)"


class Antigravity(Guarded):
    key, title, provider = "antigravity", "Antigravity", "Google"
    own_variables = ("GEMINI_", "GOOGLE_", "AGY_")
    tools = Tools(
        look={
            "read_file": (),
            "view_file": (),
            "list_dir": (),
            "find_by_name": (),
            "grep_search": ("Query",),
            "finish": ("Summary", "summary"),
        },
        run={"run_command": ("CommandLine",)},
        edit={
            "write_file": ("content",),
            "write_to_file": ("CodeContent", "Description"),
            "edit_file": ("old_string", "new_string"),
            "replace_file_content": (
                "TargetContent",
                "ReplacementContent",
                "Description",
                "Instruction",
            ),
            "multi_replace_file_content": (
                "TargetContent",
                "ReplacementContent",
                "Description",
                "Instruction",
            ),
        },
    )

    @classmethod
    def executable(cls) -> str | None:
        return find("agy", "AppData/Local/agy/bin/agy.exe", ".local/bin/agy", ".gemini/bin/agy.exe")

    def problem(self) -> str | None:
        missing = super().problem()
        if not missing and not self._guard_is_there():
            return f"{self.label} has no lock yet: run `ask-kit setup`"
        return missing

    def start(self, task: Task, scratch: Path) -> tuple[list[str], dict[str, str]]:
        # Two layers. The guard refuses a call and the task goes on, but this program lets a call
        # through when its guard breaks. These rules still stop it then, and end the task.
        deny = ["mcp(*)", "read_url(*)", "execute_url(*)"]
        deny += [f"read_file({path.as_posix()})" for path in task.closed]
        deny += [] if task.may_edit else ["write_file(*)"]
        settings = {
            "agentMode": "accept-edits" if task.may_edit else "",
            "toolPermission": "request-review",
            "allowNonWorkspaceAccess": False,
            "permissions": {"allow": [r"command(regex:(git|ls)( .*)?)"], "ask": [], "deny": deny},
        }
        write(scratch / "settings.json", json.dumps(settings))
        command = [*start_of(self.executable() or "agy"), "--disable-slash-commands"]
        command += ["--settings", str(scratch / "settings.json")]
        command += ["--input-format", "stream-json", "--output-format", "stream-json", "-p="]
        command += ["--model", self.model] if self.model else []
        command += ["--effort", self.effort] if self.effort else []
        return command, {"AGY_CLI_DISABLE_AUTO_UPDATE": "1"}

    def typed(self, prompt: str) -> str:
        return json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"

    def said(self, out: str, scratch: Path) -> tuple[str, str]:
        text = model = ""
        for line in out.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event.get("init"), dict):
                model = str(event["init"].get("model") or "")
            if isinstance(event.get("result"), dict):
                text = str(event["result"].get("response") or text)
        return text, model

    @classmethod
    def call(cls, message: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        asked = message["toolCall"]
        return asked["name"], {**(asked.get("args") or {}), "cwd": message["cwd"]}

    @classmethod
    def refusal(cls, reason: str) -> dict[str, Any]:
        return {"decision": "deny", "reason": reason}

    # --- its own settings

    @classmethod
    def chosen(cls) -> dict[str, str]:
        return {}  # it does not write them down where we can read them

    @classmethod
    def files(cls) -> list[Path]:
        gemini = Path.home() / ".gemini"
        return [
            gemini / "config" / "mcp_config.json",
            gemini / "config" / "hooks.json",
            gemini / "antigravity-cli" / "settings.json",
        ]

    @classmethod
    def _guard(cls) -> dict[str, Any]:
        # In its owner's own chats the shell answers by itself, without starting Python.
        guard = f"{guard_program().stem} {cls.key}"
        if WINDOWS:
            command = f"if defined {RULES} ({guard}) else (echo {{}})"
        else:
            command = f'if [ -n "${RULES}" ]; then {guard}; else echo "{{}}"; fi'
        hook = {"type": "command", "command": command, "timeout": 20}
        return {"PreToolUse": [{"matcher": "*", "hooks": [hook]}]}

    @classmethod
    def _guard_is_there(cls) -> bool:
        return bool(read_json(cls.files()[1]).get(SERVER) == cls._guard())

    @classmethod
    def connected(cls) -> list[str] | None:
        server = (read_json(cls.files()[0]).get("mcpServers") or {}).get(SERVER)
        if not server:
            return None
        # Without its guard it is badly connected, which is not the same as not connected.
        return [server.get("command"), *server.get("args", [])] if cls._guard_is_there() else []

    @classmethod
    def connect(cls, server: list[str]) -> None:
        tools, hooks, own = cls.files()
        entry = {"command": server[0], "args": server[1:], "timeoutSeconds": 7200}
        change_json(tools, lambda data: data.setdefault("mcpServers", {}).update({SERVER: entry}))
        change_json(hooks, lambda data: data.update({SERVER: cls._guard()}))
        change_json(own, _allow)

    @classmethod
    def disconnect(cls) -> None:
        tools, hooks, own = cls.files()
        change_json(tools, lambda data: data.get("mcpServers", {}).pop(SERVER, None))
        change_json(hooks, lambda data: data.pop(SERVER, None))
        change_json(own, _do_not_allow)


def _allow(data: dict[str, Any]) -> None:
    """Our window asks its owner, so it need not ask before opening that window."""
    rules = data.setdefault("permissions", {}).setdefault("allow", [])
    if ALLOWED not in rules:
        rules.append(ALLOWED)


def _do_not_allow(data: dict[str, Any]) -> None:
    rules = data.get("permissions", {}).get("allow", [])
    if ALLOWED in rules:
        rules.remove(ALLOWED)
