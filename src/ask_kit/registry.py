"""Every AI ask-kit can reach. To add a program: write its file in adapters/, add its class here."""

from ask_kit.adapters.antigravity import Antigravity
from ask_kit.adapters.claude import ClaudeCode
from ask_kit.adapters.codex import Codex
from ask_kit.adapters.vibe import Vibe
from ask_kit.assistant import Assistant, Program
from ask_kit.settings import Refused, Settings

PROGRAMS: dict[str, type[Program]] = {
    program.key: program for program in (ClaudeCode, Codex, Antigravity, Vibe)
}


def assistants(settings: Settings) -> dict[str, Assistant]:
    """Those in the settings, by the name you type: programs we know, and models with an address."""
    from ask_kit.adapters.service import Service  # only here: the guard starts often, without it

    found: dict[str, Assistant] = {}
    for name, lines in settings.assistants.items():
        if (name in PROGRAMS) == ("url" in lines):
            raise Refused(
                f"[{name}] in settings.toml: {', '.join(PROGRAMS)} are programs and take no `url`, "
                "and any other name is a model with an address and needs one"
            )
        found[name] = Service(name, lines) if "url" in lines else PROGRAMS[name](lines)
    return found
