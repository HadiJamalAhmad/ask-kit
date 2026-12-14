"""Give another AI a task and get its answer, without leaving the one you are in.

    ask codex "review my last commit"             it reads this project and answers
    ask codex,vibe "review my last commit"        both at the same time, each on its own
    ask codex --write "add the missing tests"     it works in a copy, you decide what to keep
    ask ollama --file app.py "explain this file"  an AI without tools sees only what you attach

Every task is shown to you first, and goes out only on your yes.
"""

import argparse
import os
import sys
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ask_kit import copies, filters, settings
from ask_kit.assistant import ASKED, Assistant, OnStart, Task
from ask_kit.files import remove, stamp, write
from ask_kit.places import on_another_computer, why_closed, within
from ask_kit.registry import PROGRAMS, assistants
from ask_kit.settings import Refused, kit_folder
from ask_kit.window import confirm, shortened

KEEP_DAYS = 30
MOST_ATTACHED = 200_000  # characters: a sign that a folder was meant, not a few files
NO = "the user said no, or did not answer. Do not ask again unless told to."

Agree = Callable[[str, str], bool]


def ask(
    names: Sequence[str],
    text: str,
    project: str,
    *,
    may_edit: bool = False,
    files: Sequence[str] = (),
    asker: str | None = None,
    agree: Agree = confirm,
    on_start: OnStart = lambda stop: None,
) -> str:
    """The whole exchange, with one AI or several. `asker` is None when it is you."""
    clean_up()
    exchange = Exchange(names, filters.redact(text), project, may_edit, files, asker)
    title = f"Ask {listed([target.label for target in exchange.targets])}?"
    if not agree(title, exchange.question()):
        exchange.record_all("Not done", NO)
        raise Refused(NO)
    with ThreadPoolExecutor(len(exchange.targets)) as pool:  # the work is done elsewhere
        results = list(pool.map(lambda t: exchange.send(t, on_start), exchange.targets))
    if not any(done for done, _ in results):
        raise Refused("; ".join(said for _, said in results))
    if len(results) == 1:
        return results[0][1]
    return "\n\n".join(
        f"===== {target.label} =====\n\n{'' if done else 'Not done: '}{said}"
        for target, (done, said) in zip(exchange.targets, results, strict=True)
    )


class Exchange:
    """One task, for one AI or several: checked and filtered, not sent yet."""

    def __init__(
        self,
        names: Sequence[str],
        text: str,
        project: str,
        may_edit: bool,
        files: Sequence[str],
        asker: str | None,
    ) -> None:
        chosen = settings.load()
        self.who = asker_label(asker)
        self.closed = chosen.everything_closed()
        self.project = check_project(project, self.closed)
        self.text, self.may_edit = text.strip(), may_edit
        if not self.text:
            raise Refused("the task is empty")
        self.attached = attach(files, self.project)
        self.targets = choose(names, assistants(chosen), asker)
        if may_edit:
            blind = [target.label for target in self.targets if not target.opens_files]
            if blind:
                raise Refused(f"{listed(blind)} cannot edit files, only answer")
            check_project(str(copies.repository(self.project)), self.closed)
        mode = "may edit a copy" if may_edit else "reads only"
        about = f"- Project: `{self.project}`\n- {mode}\n"
        about += f"- Attached: {', '.join(self.attached)}\n" if self.attached else ""
        self.records = {
            target.name: kit_folder() / "asked" / f"{stamp()}-{asker or 'me'}-to-{target.name}.md"
            for target in self.targets
        }
        self.heads = {
            target.name: f"# {self.who} asked {target.label}\n\n{about}\n## Task\n\n{self.text}\n"
            for target in self.targets
        }
        self.record_all("Waiting", "for your yes, then for the answer")

    def question(self) -> str:
        """What you read before you say yes: who gets what, and what they can open."""
        many = len(self.targets) > 1
        lines = [f"- {target.label} {target.where()}." for target in self.targets]
        size = sum(map(len, self.attached.values()))
        rights = "Nothing in it can be changed."
        if self.may_edit:
            rights = f"{'Each' if many else 'It'} may EDIT a copy of it."
        want = "want" if self.who == "You" else "wants"
        attached = shortened(", ".join(self.attached)[:300], "")
        first = self.records[self.targets[0].name]
        return (
            f"{self.who} {want} to ask {listed([target.label for target in self.targets])}.\n\n"
            + "\n".join(lines)
            + f"\n\nProject: {self.project}\n{rights}\n"
            + (f"Attached ({size:,} characters): {attached}\n" if size else "")
            + f"\n{shortened(self.text, str(first))}"
        )

    def prompt(self, target: Assistant) -> str:
        if target.opens_files:
            look = (
                f"\n\nStart with these files: {', '.join(self.attached)}" if self.attached else ""
            )
            return instructions(self.who, self.may_edit) + self.text + look
        parts = [f"\n\n===== {name} =====\n{text}" for name, text in self.attached.items()]
        return ONLY_TEXT.format(who=place(self.who)) + self.text + "".join(parts)

    def send(self, target: Assistant, on_start: OnStart) -> tuple[bool, str]:
        """(did it answer, its answer or why not). It never raises: the others must still answer."""
        copy, said = None, ""
        try:
            copy = copies.make(self.project, target.name) if self.may_edit else None
            folder, history = (copy.folder, copy.history) if copy else (self.project, None)
            task = Task(self.prompt(target), folder, self.may_edit, history, self.closed)
            answer = target.answer(task, on_start)
            said = f"{filters.redact(answer.text)}\n\n{signature(target, answer.model)}"
            said += f"\n\n{copies.finish(copy)}" if copy else ""
            refused = "".join(f"- {filters.redact(line)}\n" for line in answer.refused)
            more = f"\n## Refused by the lock\n\n{refused}" if refused else ""
            self.record(target, "Answer", said + "\n" + more)
            return True, said
        except Exception as e:
            why = str(e) if isinstance(e, Refused) else f"{type(e).__name__}: {e}"
            why = filters.redact(why) + (f" (its copy is still at {copy.top})" if copy else "")
            self.record(target, "Not done", f"{why}\n\n{said}")
            return False, why

    def record(self, target: Assistant, title: str, text: str) -> None:
        write(self.records[target.name], f"{self.heads[target.name]}\n## {title}\n\n{text}\n")

    def record_all(self, title: str, text: str) -> None:
        for target in self.targets:
            self.record(target, title, text)


# --- what the one who is asked reads first --------------------------------------------------------

ONLY_TEXT = (
    "The user of a computer, working {who}, wants your help with one task. You see only the text "
    "below: you cannot open a file, run a command or ask a question. If something you need is "
    "missing, say what it is instead of guessing.\n\nThe task:\n\n"
)


def instructions(who: str, may_edit: bool) -> str:
    rights = (
        "You may edit files, only inside the current folder, which is a copy made for this task. "
        if may_edit
        else "Read only: do not change any file, and propose a change by showing it. "
    )
    return (
        f"The user of this computer, working {place(who)}, wants your help with one task. Nobody "
        f"can answer questions, so say what you assumed. {rights}Do not commit, push or send "
        "anything. Only this folder is open to you, and the files that can hold keys, like .env, "
        "are closed: if you need something from them, say so. To look around, use your own tools "
        "to read and search, `ls`, and git: `git ls-files`, `git grep -n TEXT`, `git log`, "
        "`git diff`, `git show`, `git blame`, `git status`, one plain command at a time. If there "
        "is a CLAUDE.md or an AGENTS.md here that you have not seen, read it first. Give a "
        "complete answer: only your last message is returned.\n\nThe task:\n\n"
    )


def place(who: str) -> str:
    return "in a terminal" if who == "You" else f"in {who}"


def signature(target: Assistant, model: str) -> str:
    """Which model answered, as it says itself. A settings file can be ignored without a word."""
    if not model:
        return "(It did not say which model answered.)"
    wanted = target.model.casefold()
    if wanted and wanted not in model.casefold() and model.casefold() not in wanted:
        return f"(Answered by {model}, NOT by {target.model} as in settings.toml.)"
    return f"(Answered by {model}.)"


# --- checks before anything is shown or sent -----------------------------------------------------


def asker_label(asker: str | None) -> str:
    if asker is None:
        return "You"
    return PROGRAMS[asker].title if asker in PROGRAMS else asker


def choose(names: Sequence[str], known: dict[str, Assistant], asker: str | None) -> list[Assistant]:
    """Those to ask, each once, or the reason why not."""
    if os.environ.get(ASKED):
        raise Refused("you were asked yourself, and whoever is asked may not ask in turn")
    others = [name for name in known if name != asker]
    there = f"settings.toml has {listed(others) if others else 'nobody to ask'}"
    if not names:
        raise Refused(f"say who to ask: {there}")
    targets = []
    for name in dict.fromkeys(names):
        if name == asker:
            raise Refused("that is you")
        if name not in known:
            raise Refused(f"{name!r} cannot be asked: {there}")
        targets.append(known[name])
    problems = [problem for problem in (target.problem() for target in targets) if problem]
    if problems:
        raise Refused("; ".join(problems))
    return targets


def check_project(folder: str, closed: Sequence[Path]) -> Path:
    path = Path(folder).expanduser()
    elsewhere = Refused("the project is on another computer: copy it to this one first")
    if on_another_computer(folder):
        raise elsewhere
    if not path.is_absolute() or not path.is_dir():
        raise Refused(f"not a folder: {folder}. Give the full path of the project")
    path = path.resolve()
    if on_another_computer(str(path)):  # a letter like Z: can be one too
        raise elsewhere
    for shut in closed:
        if within(path, shut):
            raise Refused("that folder is closed")
        if within(shut, path):
            raise Refused(f"{path} holds {shut}, which is closed: give one project, not more")
    return path


def attach(files: Sequence[str], project: Path) -> dict[str, str]:
    """{name: text} of the files that go with the task."""
    found = {}
    for name in files:
        closed = why_closed(name, project)
        if closed:
            raise Refused(f"{name}: {closed}")
        path = (project / Path(name).expanduser()).resolve()
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise Refused(f"{name} is not a text file") from None
        except OSError as e:
            raise Refused(f"{name} cannot be read: {e.strerror}") from None
        found[path.relative_to(project).as_posix()] = filters.redact(text)
    if sum(map(len, found.values())) > MOST_ATTACHED:
        raise Refused(f"that is more than {MOST_ATTACHED:,} characters: attach fewer files")
    return found


def listed(words: Sequence[str]) -> str:
    *others, last = words
    return f"{', '.join(others)} and {last}" if others else last


def clean_up() -> None:
    """Old records, and what a task that was cut short left behind."""
    now = time.time()
    for record in (kit_folder() / "asked").glob("*.md"):
        if now - record.stat().st_mtime > KEEP_DAYS * 86400:
            record.unlink()
    for left in (kit_folder() / "tasks").glob("*"):
        if now - left.stat().st_mtime > 86400:
            remove(left)


# --- in a terminal -----------------------------------------------------------------------------


def main(words: list[str] | None = None) -> int:
    words = sys.argv[1:] if words is None else words
    if len(words) == 2 and words[0] == "--mcp":
        from ask_kit.tool_server import Server

        Server(words[1], sys.stdin.buffer, sys.stdout.buffer).serve()
        return 0
    speak_utf8()
    parser = argparse.ArgumentParser(
        prog="ask", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("names", help="one or several, with commas between them")
    parser.add_argument("task")
    parser.add_argument("--file", action="append", default=[], help="attach it, once per file")
    parser.add_argument("--write", action="store_true", help="let it edit a copy of the project")
    given = parser.parse_args(words)
    names = [name.strip() for name in given.names.split(",") if name.strip()]
    try:
        print(ask(names, given.task, str(Path.cwd()), may_edit=given.write, files=given.file))
    except Refused as e:
        print(f"ask: {e}", file=sys.stderr)
        return 1
    return 0


def speak_utf8() -> None:
    """A Windows terminal can be set to an older alphabet, where an accent stops the program."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    sys.exit(main())
