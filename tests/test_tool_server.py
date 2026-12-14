"""The tool as the assistants see it: lines of JSON in, lines of JSON out."""

import json
import os
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from ask_kit.assistant import ASKED, server_command
from ask_kit.files import write
from ask_kit.settings import settings_file
from ask_kit.tool_server import Server
from tests import stand_in


class Client:
    """The side of the assistant: pipes, as between two programs."""

    def __init__(self, agree: Callable[[str, str], bool]) -> None:
        back, forth = os.pipe(), os.pipe()
        self.to, self.back = os.fdopen(forth[1], "wb"), os.fdopen(back[0], "rb")
        server = Server("claude", os.fdopen(forth[0], "rb"), os.fdopen(back[1], "wb"), agree)
        self.thread = threading.Thread(target=server.serve, daemon=True)
        self.thread.start()

    def send(self, **message: Any) -> None:
        self.to.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
        self.to.flush()

    def read(self) -> dict[str, Any]:
        return dict(json.loads(self.back.readline()))

    def call(self, id: int, **arguments: Any) -> None:
        given = {"name": "ask_assistant", "arguments": arguments}
        self.send(id=id, method="tools/call", params=given)


@pytest.fixture
def client() -> Iterator[Client]:
    write(settings_file(), "[claude]\n[codex]\nmodel = 'sol'\n[vibe]\nmodel = 'large'\n")
    client = Client(lambda title, text: True)
    yield client
    client.to.close()
    client.thread.join(5)
    assert not client.thread.is_alive()  # it ends when the assistant closes


def test_the_first_words(client: Client) -> None:
    client.send(id=0, method="initialize", params={"protocolVersion": "2025-06-18"})
    said = client.read()
    assert said["id"] == 0
    assert said["result"]["protocolVersion"] == "2025-06-18"
    assert "tools" in said["result"]["capabilities"]
    client.send(method="notifications/initialized")  # no answer to news
    client.send(id=1, method="ping")
    assert client.read() == {"jsonrpc": "2.0", "id": 1, "result": {}}
    client.send(id=2, method="something/else")
    assert client.read()["error"]["code"] == -32601


def test_the_tool_names_the_others_and_not_itself(client: Client) -> None:
    client.send(id=1, method="tools/list")
    (tool,) = client.read()["result"]["tools"]
    fields = tool["inputSchema"]["properties"]
    assert fields["assistants"]["items"]["enum"] == ["codex", "vibe"]
    write(settings_file(), "[claude")  # broken: the tool stays, and says why when it is used
    client.send(id=2, method="tools/list")
    assert len(client.read()["result"]["tools"]) == 1
    client.call(3, assistants=["codex"], task="hello", project="C:/")
    said = client.read()["result"]
    assert said["isError"]
    assert "cannot be read" in said["content"][0]["text"]


def test_whoever_is_asked_gets_no_tool(client: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ASKED, "1")
    client.send(id=1, method="tools/list")
    assert client.read()["result"]["tools"] == []


def test_a_task(client: Client, programs: None, project: Path) -> None:
    client.call(1, assistants=["codex", "vibe"], task='{"say": "été 42"}', project=str(project))
    said = client.read()["result"]
    assert not said["isError"]
    assert said["content"][0]["text"].count("été 42") == 2
    client.call(2, assistants="codex", task='{"say": "one"}', project=str(project))  # not a list
    assert "one" in client.read()["result"]["content"][0]["text"]


def test_it_hears_others_while_it_works(client: Client, programs: None, project: Path) -> None:
    client.call(1, assistants=["codex"], task='{"wait": 3, "say": "x"}', project=str(project))
    client.send(id=2, method="ping")
    assert client.read()["id"] == 2
    assert client.read()["id"] == 1


def test_a_cancel_stops_the_one_who_is_asked(client: Client, programs: None, project: Path) -> None:
    client.call(1, assistants=["codex"], task='{"wait": 60, "say": "x"}', project=str(project))
    time.sleep(1.5)
    start = time.monotonic()
    client.send(method="notifications/cancelled", params={"requestId": 1})
    assert client.read()["result"]["isError"]
    assert time.monotonic() - start < 10


def test_a_yes_after_the_cancel_comes_too_late(programs: None, project: Path) -> None:
    """The window is still open when the assistant gives up. Then nothing may start to work."""
    write(settings_file(), "[codex]\nmodel = 'sol'\n")
    asked, decided = threading.Event(), threading.Event()

    def slow_owner(title: str, text: str) -> bool:
        asked.set()
        return decided.wait(20)

    client = Client(slow_owner)
    client.call(1, assistants=["codex"], task='{"wait": 60, "say": "x"}', project=str(project))
    assert asked.wait(5)
    client.send(method="notifications/cancelled", params={"requestId": 1})
    time.sleep(0.5)
    start = time.monotonic()
    decided.set()
    assert client.read()["result"]["isError"]
    assert time.monotonic() - start < 10
    client.to.close()


def test_what_is_under_way_stops_when_the_assistant_closes(project: Path) -> None:
    """Or the model on this computer would go on working for nobody."""
    with stand_in.place(ollama=True) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        write(settings_file(), f"[local]\nurl = '{url}'\nmodel = 'the-model'\n")
        client = Client(lambda title, text: True)
        client.call(1, assistants=["local"], task='{"wait": 60, "say": "x"}', project=str(project))
        time.sleep(1.5)
        assert not server.left
        client.to.close()
        client.thread.join(5)
        time.sleep(0.5)
        assert server.left


def test_an_unexpected_failure_is_answered_too(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object, **__: object) -> str:
        raise ZeroDivisionError("a mistake of ours")

    monkeypatch.setattr("ask_kit.tool_server.ask", broken)
    client.call(1, assistants=["codex"], task="hello", project="C:/")
    said = client.read()["result"]
    assert said["isError"]
    assert "a mistake of ours" in said["content"][0]["text"]


def test_the_real_command_starts_it(home: Path) -> None:
    """The very command that goes in the assistants' settings."""
    write(settings_file(), "[claude]\n[vibe]\n")
    typed = b'{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}\nnot json\n[1]\n'
    said = subprocess.run(server_command("claude"), input=typed, capture_output=True, timeout=30)
    assert said.returncode == 0
    assert json.loads(said.stdout)["result"]["tools"][0]["name"] == "ask_assistant"


def test_a_blind_one_is_named_to_the_one_who_asks(client: Client) -> None:
    with stand_in.place(ollama=True) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        write(settings_file(), f"[claude]\n[local]\nurl = '{url}'\nmodel = 'the-model'\n")
        client.send(id=1, method="tools/list")
        (tool,) = client.read()["result"]["tools"]
    assert "local cannot open files" in tool["inputSchema"]["properties"]["files"]["description"]
