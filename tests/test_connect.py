"""The real programs get our tool and lose it again, in the settings of a throwaway home folder.

No login and no model is needed for this. A program that is not installed here is skipped.
"""

import json
import tomllib
from pathlib import Path
from typing import Any

import pytest

from ask_kit.adapters.antigravity import Antigravity
from ask_kit.assistant import Program, server_command
from ask_kit.files import write
from ask_kit.registry import PROGRAMS

# What its owner had before. None of it may change.
BEFORE = {
    "claude": '{"projects": {"/x": {}}, "mcpServers": {"mine": {"command": "x", "args": ["é"]}}}',
    "codex": '# my own note\nmodel = "sol"\n\n[mcp_servers.mine]\ncommand = "x"\n',
    "antigravity": '{"mcpServers": {"mine": {"command": "x"}}}',
    "vibe": 'active_model = "large"\n\n[[mcp_servers]]\nname = "mine"\ntransport = "stdio"\n'
    'command = "x"\n',
}


def read(file: Path) -> dict[str, Any]:
    text = file.read_text(encoding="utf-8")
    return tomllib.loads(text) if file.suffix == ".toml" else json.loads(text)


def mine(name: str, found: dict[str, Any]) -> object:
    """The tool that the owner had already."""
    servers = found.get("mcpServers") or found["mcp_servers"]
    return servers["mine"] if isinstance(servers, dict) else servers[0]


@pytest.mark.parametrize("name", list(PROGRAMS))
def test_it_gets_the_tool_and_loses_it(name: str, home: Path) -> None:
    program: type[Program] = PROGRAMS[name]
    if program is not Antigravity and not program.executable():
        pytest.skip(f"{program.title} is not installed here")
    file = program.files()[0]
    assert home in file.parents  # never the real one
    write(file, BEFORE[name])
    before = read(file)
    assert program.connected() is None

    program.connect(server_command(name))
    assert program.connected() == server_command(name)
    assert mine(name, read(file)) == mine(name, before)

    program.disconnect()
    assert program.connected() is None
    after = read(file)
    assert mine(name, after) == mine(name, before)
    assert {"projects", "model", "active_model"} & set(before) <= set(after)
    assert name != "codex" or "# my own note" in file.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", list(PROGRAMS))
def test_it_gets_the_tool_when_it_has_no_settings_yet(name: str) -> None:
    program = PROGRAMS[name]
    if program is not Antigravity and not program.executable():
        pytest.skip(f"{program.title} is not installed here")
    program.connect(server_command(name))
    assert program.connected() == server_command(name)
