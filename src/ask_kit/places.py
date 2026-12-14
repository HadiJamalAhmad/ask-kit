"""Which files and folders stay closed, whoever asks."""

import fnmatch
import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote

# Files that hold keys in so many projects that nobody who is asked may open them.
SECRET_FILES = (
    ".env*",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "credentials.json",
    "id_ed25519*",
    "id_rsa*",
    "secrets.json",
    "secrets.toml",
    "secrets.yaml",
    "secrets.yml",
    "service-account*.json",
    "*.key",
    "*.p12",
    "*.pem",
    "*.pfx",
)


def _as_the_disk_does(name: str) -> str:
    """On Windows and macOS `.ENV` opens `.env`, and an accent can be written in two ways."""
    return unicodedata.normalize("NFC", name).casefold()


def holds_keys(file_name: str) -> bool:
    name = _as_the_disk_does(file_name)
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in SECRET_FILES)


def within(path: Path, folder: Path) -> bool:
    """Is it this folder, or something in it? A link is judged by where it leads."""
    parts = [_as_the_disk_does(part) for part in path.resolve().parts]
    start = [_as_the_disk_does(part) for part in folder.resolve().parts]
    return parts[: len(start)] == start


def on_another_computer(place: str) -> bool:
    """A place like //server/share. On Windows, only looking at it sends the server a login."""
    return place[:2].replace("\\", "/") == "//"


def why_closed(place: str, project: Path) -> str | None:
    """Why whoever is asked may not open this place, or None. `project` is already resolved."""
    if place.lower().startswith("file:"):  # file:///C:/x is C:/x, and file://server/x is //server/x
        place = re.sub(r"(?i)^file:(?://(?:localhost)?(?=/))?", "", unquote(place))
        place = re.sub(r"(?i)^/(?=[a-z]:)", "", place)
    outside = f"only the project folder is open, and {place[:200]} is outside it"
    if on_another_computer(place):
        return outside
    if re.search(r"[*?\[{]", place) and ".." in place:
        return "a pattern that goes up is closed"
    try:
        below = (project / Path(place).expanduser()).resolve().relative_to(project)
    except (ValueError, OSError, RuntimeError):
        return outside
    for part in below.parts:
        if part.casefold() == ".git":
            return "the .git folder is closed: use the git commands that look"
        if ":" in part:  # another name for the same file on Windows: `.env::$DATA`
            return "a colon in a file name is closed"
        if holds_keys(part):
            return f"{part} can hold keys or passwords, so it is closed"
    return None
