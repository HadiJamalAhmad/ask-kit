"""A copy of the project for whoever may edit, so that nobody edits under anybody.

It is a git worktree: the same history, its own files. What changed in it is for the owner to take.
"""

import subprocess
from dataclasses import dataclass
from pathlib import Path

from ask_kit import filters
from ask_kit.files import stamp
from ask_kit.settings import Refused, kit_folder

# Our own git commands start nothing of the project's: no hook, no file watcher.
QUIET = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false"]


@dataclass(frozen=True)
class Copy:
    root: Path  # the repository it is a copy of
    top: Path
    folder: Path  # the part of it to work in, when the project is below the top
    history: Path
    link: bytes  # what its .git file says


def git(folder: Path, *words: str) -> str:
    command = ["git", "-C", str(folder), *QUIET, *words]
    try:
        said = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise Refused("git is not installed, and the copy to edit is made with it") from None
    if said.returncode:
        why = filters.redact(said.stderr.decode("utf-8", "replace").strip())
        raise Refused(f"git: {why[:300]}")
    return said.stdout.decode("utf-8", "replace").strip()


def repository(project: Path) -> Path:
    return Path(git(project, "rev-parse", "--show-toplevel")).resolve()


def make(project: Path, name: str) -> Copy:
    root = repository(project)
    top = kit_folder() / "copies" / f"{stamp()}-{root.name}-{name}"
    top.parent.mkdir(parents=True, exist_ok=True)
    git(root, "worktree", "add", "--detach", str(top), "HEAD")
    history = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    folder = top / project.relative_to(root)
    folder.mkdir(parents=True, exist_ok=True)  # git does not keep an empty folder
    return Copy(root, top, folder, history.resolve(), (top / ".git").read_bytes())


def finish(copy: Copy) -> str:
    """What changed in it, for the owner. Nothing changed: the copy goes."""
    marker = copy.top / ".git"
    # That file says which repository the copy belongs to. Changed, it could make our own git
    # commands start something.
    if not marker.is_file() or marker.read_bytes() != copy.link:
        raise Refused(f"it changed the .git file of its copy, so nothing was read from {copy.top}")
    git(copy.top, "add", "--all")
    changed = git(copy.top, "diff", "--cached", "--stat", "HEAD")
    if not changed:
        git(copy.root, "worktree", "remove", "--force", str(copy.top))
        return "It changed no file."
    return (
        f"Changes, in a copy at {copy.top}. The project itself is untouched, and the copy started "
        f"from the last commit, without later work:\n{changed}\n"
        f'See them with `git -C "{copy.top}" diff --cached`. Bring them into the project only if '
        f'the user agrees. To delete the copy: `git worktree remove --force "{copy.top}"`.'
    )
