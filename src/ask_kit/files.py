"""Writing files safely: never half-written, and what was there before is kept."""

import contextlib
import json
import os
import shutil
import stat
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from ask_kit.settings import Refused, kit_folder


def stamp() -> str:
    """A name for something made now. The end differs for two made in the same second."""
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{os.urandom(2).hex()}"


def write(path: Path, text: str) -> None:
    """Written beside it, then swapped: an interruption never leaves half a file."""
    path = path.resolve()  # a settings file can be a link into a folder of "dotfiles"
    path.parent.mkdir(parents=True, exist_ok=True)
    beside = path.with_name(path.name + ".ask-kit-tmp")
    beside.write_bytes(text.encode("utf-8"))  # bytes: no change of line ends on Windows
    if path.exists():
        shutil.copymode(path, beside)
    os.replace(beside, path)


def remove(folder: Path) -> None:
    """The folder and all that is in it, read-only files and folders too: Vibe leaves some.

    Not "as much as possible": it can hold a copy of a login.
    """

    def writable_first(retry: Callable[[str], object], path: str, _: BaseException) -> None:
        # On Linux and macOS a file goes when the folder that holds it may be written.
        holder = os.path.dirname(path)
        for place in (holder, path) if Path(holder).is_relative_to(folder) else (path,):
            with contextlib.suppress(OSError):
                os.chmod(place, stat.S_IRWXU)
        retry(path)

    for wait in (0, 0.5, 2):  # on Windows a virus scanner can hold a new file for a moment
        time.sleep(wait)
        with contextlib.suppress(OSError):
            shutil.rmtree(folder, onexc=writable_first)
        if not folder.exists():
            return
    raise Refused(f"{folder} could not be deleted: delete it yourself")


def read_json(path: Path) -> dict[str, Any]:
    """{} when there is no file. A file we cannot read is never overwritten."""
    text = path.read_text(encoding="utf-8-sig").strip() if path.exists() else ""
    try:
        data = json.loads(text) if text else {}
    except ValueError as e:
        raise Refused(f"{path} cannot be read ({e}), so it was left alone") from None
    if not isinstance(data, dict):
        raise Refused(f"{path} does not hold what was expected, so it was left alone")
    return data


def change_json(path: Path, change: Callable[[dict[str, Any]], None]) -> None:
    data = read_json(path)
    before = json.dumps(data)
    change(data)
    if json.dumps(data) != before:
        write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def back_up(paths: Iterable[Path]) -> Path | None:
    """Copy the files that exist, and say where to."""
    folder = kit_folder() / "backups" / stamp()
    existing = [path for path in paths if path.exists()]
    for number, path in enumerate(existing):
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, folder / f"{number}-{path.name}")
    if not existing:
        return None
    write(folder / "where.json", json.dumps([str(path) for path in existing], indent=2) + "\n")
    return folder
