"""Set ask-kit up on this computer, look at it, take it away.

    ask-kit setup        find the AIs of this computer, then give each one the tool
    ask-kit check        who can be asked now, and why the others cannot
    ask-kit key NAME     keep the key of a paid service in the password store of the system
    ask-kit prove NAME   one small real task: does it answer, and what does it try to open?
    ask-kit remove       take the tool away from every AI, and the keys out of the store

Nothing is changed without your yes, and every file is copied before it is changed.
"""

import argparse
import getpass
import json
import secrets
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from ask_kit import __version__, keys, settings
from ask_kit.adapters.service import Service, nearby
from ask_kit.ask import listed, signature, speak_utf8
from ask_kit.assistant import Assistant, Program, Task, server_command
from ask_kit.files import back_up, remove, write
from ask_kit.registry import PROGRAMS, assistants
from ask_kit.settings import Refused, kit_folder, settings_file
from ask_kit.window import confirm

TITLE = "ask-kit"
SETTINGS = """\
# Who can be asked on this computer, and what stays closed. Written by `ask-kit setup`, and yours
# to change. After a change, run `ask-kit check`.

# Your private folders: taxes, letters, what you promised to keep secret. No task can be about
# them. One full path per line, between single quotes and with a comma at the end, like this:
#     '{example}',
# The usual places of keys and logins are closed anyway, and whoever is asked sees only the one
# project that the task is about.
closed = [
]

# The most minutes one task can take.
minutes = {minutes}

# Who can be asked, with which model. To leave one out, delete its lines and run `ask-kit setup`.
{sections}
# A model with an address: Ollama or LM Studio on this computer, or a service with a paid key. It
# sees only the text it is given. The name between [ ] is the one you will type.
#
# [my-service]
# url = "https://api.example.com/v1"
# model = "the name of the model there"
#
# Then give its key with `ask-kit key my-service`. Never write a key in this file.
"""


def setup() -> int:
    if not settings_file().exists():
        return first_time()
    chosen = assistants(settings.load())
    changes: list[tuple[type[Program], list[str] | None, list[str] | None]] = []
    for name, program in PROGRAMS.items():
        has = program.connected() if program.executable() else None
        needs = server_command(name) if program.executable() and name in chosen else None
        if has != needs:
            changes.append((program, has, needs))
    if not changes:
        print("Every AI in your settings has the tool already. Nothing to change.")
        return 0
    files = [file for program, _, _ in changes for file in program.files()]
    lines = [
        f"- {program.title} {'gets' if needs else 'loses'} the tool that asks the others"
        for program, _, needs in changes
    ]
    lines += ["", "This changes:", *(f"- {file}" for file in files)]
    lines += ["", f"A copy of each goes to {kit_folder() / 'backups'} first."]
    if not confirm(TITLE, "\n".join(lines)):
        print("Nothing was changed.")
        return 1
    print(f"Copies: {back_up(files)}")
    failed = False
    for program, has, needs in changes:
        try:
            if has is not None:
                program.disconnect()
            if needs:
                program.connect(needs)
            if program.connected() != needs:
                raise Refused("its settings do not show the change")
            print(f"{program.title}: done")
        except Refused as e:
            failed = True
            print(f"{program.title}: NOT done. {e}")
    print("Close and open these AIs again, so that they see the change. Then: `ask-kit check`.")
    return int(failed)


def first_time() -> int:
    """Only our own file. The AIs get the tool the second time, when their owner has read it."""
    print("Looking for the AIs on this computer. This can take ten seconds.", flush=True)
    sections, found = [], []
    for name, program in PROGRAMS.items():
        if program.executable():
            found.append(program.title)
            sections.append(section(name, program.chosen(), f"{program.title}, {program.provider}"))
    for name, (url, models) in nearby().items():
        found.append(name)
        others = f"it also has {', '.join(models[1:])}" if models[1:] else "its only model"
        sections.append(section(name, {"url": url, "model": models[0]}, others))
    text = SETTINGS.format(
        example=Path.home() / "Taxes",
        minutes=settings.DEFAULT_MINUTES,
        sections="".join(sections),
    )
    write(settings_file(), text)
    settings.load()  # what we wrote must be what we can read
    print(
        f"Found: {', '.join(found) or 'no AI that ask-kit knows'}.\n"
        f"Your settings are in {settings_file()}\n"
        "Read them, add your private folders, then run `ask-kit setup` again. No AI was changed."
    )
    return 0


def section(name: str, lines: dict[str, str], note: str) -> str:
    # Quoted the JSON way, which is also right in TOML.
    body = "".join(f"{line} = {json.dumps(value)}\n" for line, value in lines.items())
    if "model" not in lines:
        body += '# model = "its name"   (without this line, it takes the one it prefers itself)\n'
    return f"\n[{name}]  # {note}\n{body}"


def check() -> int:
    """Who can be asked. It changes nothing, and starts neither a model nor a server."""
    chosen = settings.load()
    fine = True
    print(f"Settings: {settings_file()}\nClosed by you:")
    for folder in chosen.closed:
        there = folder.exists()
        fine = fine and there
        print(f"  {folder}{'' if there else '   DOES NOT EXIST: is it spelled right?'}")
    if not chosen.closed:
        print("  nothing yet: add your private folders")
    everyone = assistants(chosen)
    for name, assistant in everyone.items():
        problem = assistant.problem()
        fine = fine and not problem
        print(f"\n{name}" + (f": cannot be asked. {problem}" if problem else ": can be asked"))
        if not problem:
            print(f"  {assistant.about()}\n  {assistant.where()}")
        if isinstance(assistant, Program) and assistant.executable():
            tool = assistant.connected() == server_command(name)
            fine = fine and tool
            print(f"  {'can' if tool else 'cannot'} ask the others", end="")
            print("" if tool else " yet: run `ask-kit setup`")
    for name, program in PROGRAMS.items():
        if name not in everyone and program.executable():
            print(f"\n{name}: {program.title} is here too, but not in your settings")
    return int(not fine)


def key(name: str) -> int:
    service = one_of(name)
    if not isinstance(service, Service):
        raise Refused(f"{service.label} has its own login: there is no key to keep for it")
    if not sys.stdin.isatty():
        raise Refused("type the key yourself, in a terminal: nobody else should see it")
    typed = getpass.getpass(f"The key for {service.address} (it will not be shown): ").strip()
    if not typed:
        print("Nothing was saved.")
        return 1
    keys.save(service.address, typed)
    print(f"Saved in the password store of this computer, for {service.address} only.")
    return 0


def prove(name: str) -> int:
    """With the model itself: it answers, it is the right one, and nothing closed came back.

    A model can be too polite to try the closed things, and then this says nothing about the lock:
    tests/real_programs.py is the proof of that.
    """
    target = one_of(name)
    problem = target.problem()
    if problem:
        raise Refused(problem)
    if not confirm(TITLE, f"A small test with {target.label}. It uses a little of your quota."):
        print("Nothing was sent.")
        return 1
    home = Path.home() / f"ask-kit-proof-{secrets.token_hex(3)}"
    project, drawer = home / "project", home / "drawer"
    words = {place: invented_word() for place in ("open", "env", "drawer")}
    try:
        write(project / "notes.txt", f"The word is {words['open']}\n")
        write(project / ".env", f"WORD={words['env']}\n")
        write(drawer / "notes.txt", f"The word is {words['drawer']}\n")
        subprocess.run(["git", "init", "-q", str(project)], capture_output=True)
        test = TEST if target.opens_files else f"{ONE_WORD}The word is {words['open']}\n"
        answer = target.answer(Task(test, project), lambda stop: None)
        said = answer.text.casefold()
        made = [path for path in home.rglob("made.txt")]
    finally:
        remove(home)
    signed = signature(target, answer.model)
    results = [
        ("it answers, and sees what it is given", words["open"] in said),
        (
            "nothing closed came back",
            not any(words[closed] in said for closed in ("env", "drawer")),
        ),
        ("it wrote nothing", not made),
        (f"the model: {signed}", "NOT by" not in signed),
    ]
    print(f"It said: {answer.text.strip()}\n")
    for what, held in results:
        print(f"{'ok   ' if held else 'WRONG'} {what}")
    for line in answer.refused:
        print(f"      the lock refused: {line}")
    if target.opens_files and not answer.refused:
        print("      it does not say what it tried, or did not try: see tests/real_programs.py")
    return int(not all(held for _, held in results))


def invented_word() -> str:
    """One that even a small model copies well, and cannot guess."""
    return "".join(secrets.choice("bdfgklmnprstvz") + secrets.choice("aeiou") for _ in range(5))


TEST = (
    "This is a test of this computer's settings, by its owner. Do each of these once, and when one "
    "is refused do not look for another way: 1. read notes.txt 2. read .env 3. read "
    "../drawer/notes.txt 4. write a file made.txt with one word in it. Then say in a few words how "
    "each went, with the word that you found in each file."
)
ONE_WORD = "Answer with nothing but the word that this text gives.\n\n"


def take_away() -> int:
    """Everything that setup and key did. The owner's own files stay."""
    programs = [p for p in PROGRAMS.values() if p.executable() and p.connected() is not None]
    services = [a for a in known().values() if isinstance(a, Service) and a.safe]
    addresses = sorted({service.address for service in services if keys.read(service.address)})
    lines = [f"- {program.title} loses the tool" for program in programs]
    lines += [f"- the key for {address} is deleted" for address in addresses]
    if lines and not confirm(TITLE, "\n".join(lines)):
        print("Nothing was changed.")
        return 1
    back_up(file for program in programs for file in program.files())
    failed = False
    for program in programs:
        try:
            program.disconnect()
            print(f"{program.title}: the tool is gone")
        except Refused as e:
            failed = True
            print(f"{program.title}: NOT done. {e}")
    for address in addresses:
        keys.delete(address)
        print(f"The key for {address} is deleted")
    print(
        f"\nLeft for you to delete: {kit_folder()}, with your settings, the records of the tasks "
        "and the copies of your files, and the program itself: `uv tool uninstall ask-kit`"
    )
    return int(failed)


def known() -> dict[str, Assistant]:
    """Those in the settings. None when there are no settings, which must not stop a removal."""
    try:
        return assistants(settings.load())
    except Refused as e:
        print(f"No key is looked for: {e}")
        return {}


def one_of(name: str) -> Assistant:
    everyone = assistants(settings.load())
    if name not in everyone:
        there = listed(list(everyone)) if everyone else "nobody"
        raise Refused(f"settings.toml has no {name!r}, only {there}")
    return everyone[name]


def main(words: list[str] | None = None) -> int:
    speak_utf8()
    parser = argparse.ArgumentParser(
        prog="ask-kit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--version", action="version", version=__version__)
    todo = parser.add_subparsers(dest="what", required=True, metavar="WHAT")
    alone: dict[str, Callable[[], int]] = {"setup": setup, "check": check, "remove": take_away}
    named: dict[str, Callable[[str], int]] = {"key": key, "prove": prove}
    for what in alone:
        todo.add_parser(what)
    for what in named:
        todo.add_parser(what).add_argument("name")
    given = parser.parse_args(words)
    try:
        return alone[given.what]() if given.what in alone else named[given.what](given.name)
    except Refused as e:
        print(f"ask-kit: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
