"""The shape every AI takes here: what it is given, what it gives back, how its program is run."""

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from ask_kit import filters
from ask_kit.files import remove, stamp, write
from ask_kit.settings import DEFAULT_MINUTES, Refused, kit_folder

WINDOWS = os.name == "nt"
# A statement, not an inline `if`: only then does mypy know the name exists on Windows alone.
if sys.platform == "win32":
    NO_WINDOW = subprocess.CREATE_NO_WINDOW  # no console flashing up for each program started
else:
    NO_WINDOW = 0
ASKED = "ASK_KIT_ASKED"  # set for whoever is asked: it may not ask in turn
RULES = "ASK_KIT_RULES"  # the file that tells the lock what this task may open
LOG = "tried.jsonl"  # what it tried to open or run, written by the lock
SERVER = "ask-kit"  # the name of our tool in the assistants' own settings

Stop = Callable[[], None]
OnStart = Callable[[Stop], None]


@dataclass(frozen=True)
class Task:
    """One task for one AI, which the owner has already accepted."""

    prompt: str
    folder: Path  # the project, or the copy of it that may be edited
    may_edit: bool = False
    history: Path | None = None  # for a copy: the .git folder it shares with the project
    closed: tuple[Path, ...] = ()  # what the owner closed, outside the project


@dataclass(frozen=True)
class Answer:
    text: str
    model: str = ""  # what it says answered; "" when it does not say
    tried: tuple[str, ...] = ()  # what it tried to open or run, as far as we can see
    refused: tuple[str, ...] = ()  # the part of it that the lock refused


class Assistant(ABC):
    """One AI that can be asked. A subclass per program, and one for everything with an address."""

    opens_files = True  # False: it only sees the text it is given

    def __init__(self, name: str, lines: Mapping[str, Any]) -> None:
        self.name = name  # what you type
        self.label: str = lines.get("label", name)
        self.model: str = lines.get("model", "")
        self.effort: str = lines.get("effort", "")
        self.seconds: int = lines.get("minutes", DEFAULT_MINUTES) * 60

    @abstractmethod
    def where(self) -> str:
        """Where what it reads goes, and what it can open: for the owner's window."""

    @abstractmethod
    def problem(self) -> str | None:
        """Why it cannot be asked now, in words the owner can act on. None: it can."""

    @abstractmethod
    def answer(self, task: Task, on_start: OnStart) -> Answer:
        """Do the task and wait for it. `on_start` is given what stops it."""

    def about(self) -> str:
        """Its model and its effort, for `ask-kit check`."""
        return ", ".join(filter(None, [self.model or "no model chosen", self.effort]))


class Program(Assistant):
    """An AI that is a program on this computer: started for one task, stopped after it."""

    key: ClassVar[str]  # its name in the settings
    title: ClassVar[str]
    provider: ClassVar[str]
    own_variables: ClassVar[tuple[str, ...]]  # how the names of its provider's keys start

    def __init__(self, lines: Mapping[str, Any]) -> None:
        super().__init__(self.key, {"label": self.title, **lines})

    # --- what each one does its own way

    @classmethod
    @abstractmethod
    def executable(cls) -> str | None:
        """Where it is installed, or None."""

    @abstractmethod
    def command(self, task: Task, scratch: Path) -> tuple[list[str], dict[str, str]]:
        """What starts it for this task, locked, and the variables that go with it."""

    @abstractmethod
    def read(self, out: str, err: str, scratch: Path) -> Answer:
        """Its last message and its model, out of what it printed or left in `scratch`."""

    @classmethod
    @abstractmethod
    def chosen(cls) -> dict[str, str]:
        """The model and the effort in its own settings: what its owner uses today."""

    @classmethod
    @abstractmethod
    def files(cls) -> list[Path]:
        """Its own files that connect() and disconnect() change."""

    @classmethod
    @abstractmethod
    def connected(cls) -> list[str] | None:
        """The command behind our tool in its settings, or None when it does not have the tool."""

    @classmethod
    @abstractmethod
    def connect(cls, server: list[str]) -> None:
        """Give it the tool that lets it ask the others."""

    @classmethod
    @abstractmethod
    def disconnect(cls) -> None:
        """Take that tool away and leave the rest as it was."""

    # --- what they share

    def where(self) -> str:
        return f"goes to {self.provider}. It can open the project of the task, nothing else"

    def problem(self) -> str | None:
        return None if self.executable() else f"{self.label} is not installed on this computer"

    def typed(self, prompt: str) -> str:
        """The task as the program wants it on its input."""
        return prompt

    def about(self) -> str:
        return f"{self.version()}, {super().about()}"

    @classmethod
    def version(cls) -> str:
        command = [*start_of(cls.executable() or ""), "--version"]
        try:
            quiet = {"capture_output": True, "stdin": subprocess.DEVNULL, "timeout": 30}
            said = subprocess.run(command, **quiet)  # type: ignore[call-overload]
            found = re.search(rb"\d+(?:\.\d+)+", said.stdout + said.stderr)
        except (OSError, subprocess.TimeoutExpired):
            found = None
        return found.group().decode() if found else "unknown version"

    def answer(self, task: Task, on_start: OnStart) -> Answer:
        scratch = kit_folder() / "tasks" / stamp()
        scratch.mkdir(parents=True)
        try:
            command, more = self.command(task, scratch)
            variables = {**filters.environment(self.own_variables), **more, ASKED: "1"}
            typed = self.typed(task.prompt)
            code, out, err = run(command, typed, task.folder, variables, self.seconds, on_start)
            answer = self.read(out, err, scratch)
            if code or not answer.text.strip():
                why = filters.redact(err.strip() or out.strip())[-600:]
                raise Refused(f"{self.label} did not answer (exit {code}): {why}")
            return answer
        finally:
            remove(scratch)


@dataclass(frozen=True)
class Tools:
    """The tools of one program that a task needs. All its others are refused.

    Each comes with its fields that are plain text. Every other field is taken for a place, so that
    one added by a later version does not open a door.
    """

    look: Mapping[str, tuple[str, ...]]
    run: Mapping[str, tuple[str, ...]]  # the first of these fields is the command
    edit: Mapping[str, tuple[str, ...]]


class Guarded(Program):
    """A program that starts guard.py before each of its tools, because ask-kit tells it to."""

    tools: ClassVar[Tools]

    @classmethod
    @abstractmethod
    def call(cls, message: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """(tool, its fields), out of what the program sends to the guard."""

    @classmethod
    @abstractmethod
    def refusal(cls, reason: str) -> dict[str, Any]:
        """What the guard answers to refuse that call."""

    @abstractmethod
    def start(self, task: Task, scratch: Path) -> tuple[list[str], dict[str, str]]:
        """What command() gives, without the part that all guarded programs share."""

    @abstractmethod
    def said(self, out: str, scratch: Path) -> tuple[str, str]:
        """(its last message, its model)"""

    def command(self, task: Task, scratch: Path) -> tuple[list[str], dict[str, str]]:
        rules = {"folder": str(task.folder), "may_edit": task.may_edit, "log": str(scratch / LOG)}
        write(scratch / "rules.json", json.dumps(rules))
        command, more = self.start(task, scratch)
        # Last on the PATH: the guard can then be started by its name alone (a space in a folder
        # breaks some shells) and our Python does not take the place of the owner's.
        path = os.pathsep.join([os.environ.get("PATH", ""), str(guard_program().parent)])
        return command, {"PATH": path, **more, RULES: str(scratch / "rules.json")}

    def read(self, out: str, err: str, scratch: Path) -> Answer:
        text, model = self.said(out, scratch)
        calls, log = [], scratch / LOG
        for line in log.read_text(encoding="utf-8").splitlines() if log.exists() else []:
            with contextlib.suppress(ValueError):  # two calls at once can spoil each other's line
                calls.append(json.loads(line))
        refused = (f"{call['what']}: {call['no']}" for call in calls if call["no"])
        return Answer(text, model, tuple(call["what"] for call in calls), tuple(refused))


# --- starting and stopping a program ----------------------------------------------------------


def find(name: str, *places: str) -> str | None:
    """On the PATH, or where its own installer puts it, below the home folder."""
    found = shutil.which(name)
    if found and not found.lower().endswith((".cmd", ".bat")):
        return found
    known = (Path.home() / place for place in places)
    return next((str(path) for path in known if path.is_file()), found)


def start_of(executable: str) -> list[str]:
    """How to start it without cmd.exe, which loses quotes and gives % and & another meaning.

    On Windows npm installs a .cmd file that names the real program: we start that one.
    """
    if not executable.lower().endswith((".cmd", ".bat")):
        return [executable]
    script = Path(executable)
    named = re.search(r'"%dp0%\\([^"]+)"\s+%\*', script.read_text(encoding="utf-8"))
    real = script.parent / named.group(1) if named else script
    if real == script or not real.is_file():
        raise Refused(f"{script} does not say which program it starts: install it another way")
    if real.suffix.lower() == ".exe":
        return [str(real)]
    beside = script.parent / "node.exe"
    return [str(beside) if beside.is_file() else shutil.which("node") or "node", str(real)]


def guard_program() -> Path:
    """guard.py as a program, which our installation puts beside the others."""
    return Path(sysconfig.get_path("scripts"), "ask-kit-guard.exe" if WINDOWS else "ask-kit-guard")


def server_command(name: str) -> list[str]:
    """What an assistant starts to get our tool."""
    return [sys.executable, "-m", "ask_kit", "--mcp", name]


def run(
    command: list[str],
    typed: str,
    folder: Path,
    variables: dict[str, str],
    seconds: int,
    on_start: OnStart,
) -> tuple[int, str, str]:
    """(exit code, what it printed, what it printed as errors)"""
    process = subprocess.Popen(
        command,
        cwd=folder,
        env=variables,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=NO_WINDOW,
        start_new_session=not WINDOWS,
    )
    on_start(lambda: stop(process))
    try:
        out, err = process.communicate(typed.encode("utf-8"), timeout=seconds)
    except subprocess.TimeoutExpired:
        stop(process)
        process.communicate()
        raise Refused(f"stopped after {seconds // 60} minutes, as set in settings.toml") from None
    return process.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def stop(process: subprocess.Popen[bytes]) -> None:
    """With everything it started: these programs are often a small one around the real one."""
    if process.poll() is not None:  # it ended, and its number can belong to another program by now
        return
    if sys.platform == "win32":
        kill = ["taskkill.exe", "/F", "/T", "/PID", str(process.pid)]
        subprocess.run(kill, capture_output=True, stdin=subprocess.DEVNULL)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, 9)


def set_up_by(command: list[str], **more: str) -> None:
    """Run one of the program's own commands that change its settings. `more`: variables for it."""
    said = subprocess.run(
        command,
        env={**os.environ, **more},
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=60,
    )
    if said.returncode:
        why = filters.redact((said.stderr or said.stdout).decode("utf-8", "replace").strip())
        raise Refused(f"`{Path(command[0]).stem} {' '.join(command[1:4])}` failed: {why[-300:]}")
