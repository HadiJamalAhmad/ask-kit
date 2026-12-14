"""What the owner of this computer chose: who can be asked, with which model, what stays closed.

One file, ~/.ask-kit/settings.toml. `ask-kit setup` writes the first version, the owner changes it.
It never holds a key: `ask-kit key NAME` puts those in the password store of the system.
"""

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Keys, passwords and logins, below the home folder. Closed whatever the settings say.
KEYS = (
    ".ssh",
    ".aws",
    ".azure",
    ".gnupg",
    ".kube",
    ".docker",
    ".netrc",
    "_netrc",
    ".git-credentials",
    ".npmrc",
    ".pypirc",
    ".config/gcloud",
    ".config/gh",
    ".config/rclone",
    "AppData/Roaming/gcloud",
    "AppData/Roaming/GitHub CLI",
    "AppData/Roaming/rclone",
    ".claude/.credentials.json",
    ".claude.json",
    ".codex/auth.json",
    ".gemini/oauth_creds.json",
    ".vibe/.env",
)
# Ours too, but not ~/.ask-kit as a whole: the copies that may be edited are below it.
OURS = ("settings.toml", "asked", "backups", "tasks")

LINES = {"label": str, "model": str, "effort": str, "url": str, "minutes": int}
DEFAULT_MINUTES = 20


class Refused(Exception):
    """The task did not go out, or did not finish. The message is for whoever asked."""


def kit_folder() -> Path:
    return Path.home() / ".ask-kit"


def settings_file() -> Path:
    return kit_folder() / "settings.toml"


@dataclass(frozen=True)
class Settings:
    closed: tuple[Path, ...]  # the owner's own choice, in the order of the file
    assistants: Mapping[str, Mapping[str, Any]]  # the name you type, then its lines

    def everything_closed(self) -> tuple[Path, ...]:
        """What exists of it: a lock on something missing protects nothing and can fail."""
        always = [Path.home() / name for name in KEYS] + [kit_folder() / name for name in OURS]
        return tuple(path for path in (*self.closed, *always) if path.exists())


def load() -> Settings:
    path = settings_file()
    try:
        text = path.read_text(encoding="utf-8-sig")  # Notepad can add a mark at the start
        return parse(tomllib.loads(text))
    except FileNotFoundError:
        raise Refused("ask-kit is not set up on this computer: run `ask-kit setup`") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        hint = r"A Windows folder goes between single quotes: 'C:\Users\Ana\Taxes'."
        raise Refused(f"{path} cannot be read: {e}. {hint}") from None


def parse(data: dict[str, Any]) -> Settings:
    """Strict: a line with a typing mistake would otherwise be a protection that is not there."""
    data = dict(data)
    closed, minutes = data.pop("closed", []), data.pop("minutes", DEFAULT_MINUTES)
    if not isinstance(closed, list) or not all(isinstance(item, str) for item in closed):
        raise _wrong("`closed` must be a list of folders")
    folders = [Path(item).expanduser() for item in closed]
    for folder in folders:
        if not folder.is_absolute():
            raise _wrong(f"`closed` needs full paths, and {str(folder)!r} is not one")
    _check_minutes(minutes)
    assistants = {}
    for name, lines in data.items():
        if not isinstance(lines, dict):
            raise _wrong(f"unknown line `{name}`")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
            raise _wrong(f"[{name}]: use small letters, digits and hyphens")
        for line, value in lines.items():
            if line not in LINES:
                raise _wrong(f"unknown line `{line}` in [{name}]; known: {', '.join(LINES)}")
            if type(value) is not LINES[line] or value == "":
                raise _wrong(f"`{line}` in [{name}] has the wrong kind of value")
        _check_minutes(lines.get("minutes", minutes))
        assistants[name] = {"minutes": minutes, **lines}
    return Settings(tuple(folders), assistants)


def _check_minutes(minutes: object) -> None:
    if type(minutes) is not int or not 1 <= minutes <= 120:
        raise _wrong("`minutes` must be a whole number from 1 to 120")


def _wrong(why: str) -> Refused:
    return Refused(f"in {settings_file()}: {why}")
