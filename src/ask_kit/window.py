"""The owner's yes: a window of the system's own, that the one who asks cannot answer.

Also for a task typed in a terminal: an assistant can have a terminal, and would type its own yes.
"""

import subprocess
import sys

from ask_kit.settings import Refused

WAIT = 5 * 60  # seconds before no answer counts as a no
LETTERS, LINES = 900, 14  # more would push the two buttons off the screen


def confirm(title: str, text: str) -> bool:
    if sys.platform == "win32":
        import ctypes

        yes_no, question, default_no, on_top = 0x4, 0x20, 0x100, 0x50000
        flags = yes_no | question | default_no | on_top
        box = ctypes.windll.user32.MessageBoxTimeoutW
        return bool(box(None, text, title, flags, 0, WAIT * 1000) == 6)
    if sys.platform == "darwin":
        script = (
            "on run argv\n"
            "display dialog (item 2 of argv) with title (item 1 of argv) "
            'buttons {"No", "Yes"} default button "No" with icon caution '
            f"giving up after {WAIT}\n"
            "return button returned of result\nend run"
        )
        command = ["osascript", "-e", script, title, text]
        said = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL)
        return said.stdout.strip() == b"Yes"
    if sys.stdin.isatty():
        return input(f"{text}\n\n{title} [y/N] ").strip().lower() in ("y", "yes")
    raise Refused("there is no window on this system to ask you in: type it in a terminal instead")


def shortened(text: str, rest: str) -> str:
    """What fits in the window. `rest` says where to read the whole.

    Without the invisible characters that can turn the order of the letters around.
    """
    text = "".join(letter for letter in text if letter.isprintable() or letter == "\n")
    short = "\n".join(text[:LETTERS].splitlines()[:LINES])
    return short if short == text.rstrip("\n") else f"{short}\n[... the rest is in {rest}]"
