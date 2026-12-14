"""The lock on whoever is asked: before each of its tools, no to everything but the project.

Claude Code, Vibe and Antigravity start this before every tool when ask-kit starts them. (Codex has
a lock of its own, made by the system.) It says what is allowed, not what is forbidden: a tool that
a later version adds, a command that does more than look, a place outside the project and an error
in this file all get the same answer.
"""

import json
import os
import re
import shlex
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ask_kit.assistant import RULES, Guarded, Tools
from ask_kit.places import why_closed
from ask_kit.registry import PROGRAMS

# bash, PowerShell and cmd.exe must all cut the words where we do, and find no second command, no
# variable and no pattern to fill in. So this lists what may appear, and not what may not:
# PowerShell, for one, takes typographic quotes for quotes.
ONE_COMMAND = re.compile(
    r"(?:(?a:[\w@.:/~=+ -])"
    r"|\"[\w @.:/*~=,+?#;&|<>()\[\]{}'^-]*\""
    r"|'[\w @.:/*~=,+?#;\[\]{}-]*')+"
)
GIT_VERBS = ("blame", "diff", "grep", "log", "ls-files", "show", "status")
# Not --output, --no-index, --untracked, --ext-diff, -O and so on: they write, leave the project or
# start something.
LONG_OPTIONS = re.compile(
    r"--(?:after|all|author|before|break|cached|color|count|date|decorate|deleted|diff-filter"
    r"|exclude-standard|extended-regexp|files-with-matches|first-parent|fixed-strings|follow|graph"
    r"|grep|heading|ignore-case|line-number|max-count|merge-base|merges|modified|name-only"
    r"|name-status|no-color|no-merges|numstat|oneline|others|patch|porcelain|pretty|reverse|short"
    r"|shortstat|since|staged|stat|summary|unified|until|word-diff|word-regexp)(?:=.*)?"
)
SHORT_OPTIONS = re.compile(r"-(?:[pnilwEFcsbuhLABCMU]+\d*|\d+)")
LS_OPTIONS = re.compile(r"-[laRr1Aht]+")
ONLY_LOOKS = (
    "only one plain command that looks can be run here, `ls` or `git` with "
    f"{', '.join(GIT_VERBS)}: no pipe, no redirection, no pattern outside quotes"
)


def why_not(
    tools: Tools, tool: str, inputs: dict[str, Any], folder: Path, may_edit: bool
) -> str | None:
    """Why this call is refused, or None."""
    folder = folder.resolve()
    if tool in tools.run:
        command, *_ = text = tools.run[tool]
        no = _command(str(inputs.get(command, "")), folder)
        if no:
            return no
    elif tool in tools.look:
        text = tools.look[tool]
    elif may_edit and tool in tools.edit:
        text = tools.edit[tool]
    else:
        return f"{tool} is closed for this task"
    places = (value for name, value in _texts(inputs) if name not in text)
    return _first_no(places, folder)


def _first_no(places: Iterator[str], folder: Path) -> str | None:
    return next((no for no in (why_closed(place, folder) for place in places) if no), None)


def _command(command: str, folder: Path) -> str | None:
    command = command.strip()
    if not ONE_COMMAND.fullmatch(command):
        return ONLY_LOOKS
    program, *words = shlex.split(command)
    if program == "ls":
        return _first_no((word for word in words if not LS_OPTIONS.fullmatch(word)), folder)
    if program != "git" or not words or words[0] not in GIT_VERBS:
        return ONLY_LOOKS
    return _git(words[0], words[1:], folder)


def _git(verb: str, words: list[str], folder: Path) -> str | None:
    """Outside a project, or with two places outside it, `git diff` prints any file it is given."""
    text_next = verb == "grep" and "-e" not in words  # its first word is what it looks for
    options = True
    for word in words:
        if options and word == "--":
            options = False
        elif options and verb == "grep" and word == "-e":
            text_next = True
        elif options and word.startswith("-"):
            if not (SHORT_OPTIONS.fullmatch(word) or LONG_OPTIONS.fullmatch(word)):
                return f"the option {word} is closed here"
        elif text_next:
            text_next = False
        else:  # a place, a commit, or COMMIT:PLACE
            no = _first_no((part for part in word.split(":") if part), folder)
            if no:
                return no
    return None


def _texts(inputs: object, name: str = "") -> Iterator[tuple[str, str]]:
    """Every text of the call with the name of its field, however deep it is."""
    if isinstance(inputs, str):
        yield name, inputs
    elif isinstance(inputs, dict):
        for key, value in inputs.items():
            yield from _texts(value, str(key))
    elif isinstance(inputs, list):
        for value in inputs:
            yield from _texts(value, name)


def main() -> int:
    """`ask-kit-guard NAME`, with the call on its input. An empty answer lets it through."""
    program = PROGRAMS[sys.argv[1]]
    assert issubclass(program, Guarded)
    what, log = "a call we could not read", None
    try:
        rules = json.loads(Path(os.environ[RULES]).read_text(encoding="utf-8"))
        log = Path(rules["log"])
        tool, inputs = program.call(json.loads(sys.stdin.buffer.read().decode("utf-8")))
        what = f"{tool} {json.dumps(inputs, ensure_ascii=False)}"[:400]
        no = why_not(program.tools, tool, inputs, Path(rules["folder"]), rules["may_edit"])
    except Exception as e:
        no = f"the lock failed ({type(e).__name__}: {e})"
    if log:
        with open(log, "a", encoding="utf-8") as file:
            file.write(json.dumps({"what": what, "no": no}) + "\n")
    answer = program.refusal(f"Refused by ask-kit: {no}. Carry on without it.") if no else {}
    print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
