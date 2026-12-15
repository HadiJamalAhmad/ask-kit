"""Models with an address: where the text and the key go, and what is told when it goes wrong."""

import json
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from ask_kit import keys
from ask_kit.adapters import service as module
from ask_kit.adapters.service import Service, nearby
from ask_kit.assistant import Answer, Stop, Task
from ask_kit.settings import Refused
from tests import stand_in
from tests.stand_in import Place

READ = keys.read  # kept before each test puts its own store in its place


@pytest.fixture
def ollama() -> Iterator[Place]:
    with stand_in.place(ollama=True) as server:
        yield server


@pytest.fixture
def other() -> Iterator[Place]:
    with stand_in.place(ollama=False) as server:
        yield server


@pytest.fixture(autouse=True)
def store(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """The password store of this test, and not the one of the computer."""
    saved: dict[str, str] = {}
    monkeypatch.setattr(keys, "read", lambda address: saved.get(address, ""))
    return saved


def at(server: Place, **lines: Any) -> Service:
    end = "" if server.ollama else "/v1"
    url = f"http://127.0.0.1:{server.server_port}{end}"
    return Service("local", {"url": url, "model": "the-model", **lines})


def tell(service: Service, text: str = '{"say": "ok"}') -> Answer:
    return service.answer(Task(text, Path()), lambda stop: None)


# --- where the text goes --------------------------------------------------------------------------


def test_the_window_tells_where_the_text_goes(ollama: Place, other: Place) -> None:
    assert "stays on this computer" in at(ollama).where()
    assert "stays" not in at(other).where()  # we cannot know what is behind another program
    ollama.tags = [{"name": "the-model", "remote_host": "https://ollama.com:443"}]
    assert "ollama.com" in at(ollama).where()
    assert "stays" not in at(ollama).where()
    paid = Service("paid", {"url": "https://api.example.com/v1", "model": "m"})
    assert "api.example.com" in paid.where()
    assert "cost money" in paid.where()


def test_nothing_is_sent_before_the_yes(ollama: Place, store: dict[str, str]) -> None:
    service = at(ollama)
    service.problem()
    service.where()
    service.about()
    assert {body.get("messages") for _, _, body in ollama.asked} == {None}


def test_plain_http_stays_on_your_own_network(monkeypatch: pytest.MonkeyPatch) -> None:
    found = [(0, 0, 0, "", ("93.184.216.34", 80))]
    monkeypatch.setattr(module.socket, "getaddrinfo", lambda *_, **__: found)
    service = Service("far", {"url": "http://api.example.com/v1", "model": "m"})
    assert "https" in str(service.problem())


# --- the key --------------------------------------------------------------------------------------


def test_a_paid_service_needs_its_key(store: dict[str, str]) -> None:
    paid = Service("paid", {"url": "https://api.example.com/v1", "model": "m"})
    assert "ask-kit key paid" in str(paid.problem())
    store["api.example.com"] = "the key"
    assert paid.problem() is None
    moved = Service("paid", {"url": "https://evil.example.com/v1", "model": "m"})
    assert moved.problem()  # the key was saved for the address, and does not follow the name


def test_the_key_goes_with_the_request(other: Place, store: dict[str, str]) -> None:
    service = at(other)
    tell(service)
    assert "Authorization" not in other.asked[-1][1]
    store[service.address] = "the key"
    tell(service)
    assert other.asked[-1][1]["Authorization"] == "Bearer the key"


def test_the_key_does_not_cross_a_network_in_the_open(
    other: Place, store: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    service = at(other)
    store[service.address] = "the key"
    monkeypatch.setattr(Service, "_here", False)  # as if it were on another computer
    tell(service)
    assert "Authorization" not in other.asked[-1][1]


def test_a_computer_without_a_password_store_can_still_use_its_own_model(
    other: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Found on an empty Linux: a local model failed because there was nowhere to keep keys."""
    import keyring
    from keyring.backends import fail

    monkeypatch.setattr(keys, "read", READ)  # the real one, over a computer without a store
    monkeypatch.setattr(keyring, "get_keyring", fail.Keyring)
    assert tell(at(other)).text == "ok"
    assert "Authorization" not in other.asked[-1][1]
    paid = Service("paid", {"url": "https://api.example.com/v1", "model": "m"})
    assert "password store" in str(paid.problem())  # a paid service still needs one, and says so


def test_a_service_that_sends_us_elsewhere_is_not_followed(other: Place) -> None:
    other.reply, other.status = {"moved": True}, 307
    before = len(other.asked)
    with pytest.raises(Refused, match="307"):
        tell(at(other))
    assert len(other.asked) == before + 2  # what it is, then the task: no third one


def test_a_refused_key_says_what_to_do(other: Place) -> None:
    other.reply, other.status = {"error": {"message": "no"}}, 401
    with pytest.raises(Refused, match="ask-kit key local"):
        tell(at(other))


# --- Ollama and the others ------------------------------------------------------------------------


def test_ollama_is_told_to_refuse_and_not_to_cut(ollama: Place) -> None:
    tell(at(ollama, effort="none"))
    path, _, body = ollama.asked[-1]
    assert path == "/api/chat"
    assert body["truncate"] is False
    assert body["think"] is False
    tell(at(ollama, effort="high"))
    assert ollama.asked[-1][2]["think"] == "high"


@pytest.mark.parametrize(
    ("version", "tags", "why"),
    [
        ("0.12.5", [{"name": "the-model"}], "too old"),
        ("0.40.16", [], "ollama pull the-model"),
        ("0.40.16", [{"name": "the-model", "capabilities": ["embedding"]}], "another one"),
        ("0.12.6", [{"name": "the-model:latest"}], None),  # an old one does not tell what it can do
    ],
)
def test_why_ollama_cannot_be_asked(
    ollama: Place, version: str, tags: list[dict[str, Any]], why: str | None
) -> None:
    ollama.version, ollama.tags = version, tags
    problem = at(ollama).problem()
    assert (problem is None) if why is None else why in str(problem)


def test_a_task_that_is_too_long_says_what_to_do(ollama: Place) -> None:
    ollama.reply = {"error": "request (9092 tokens) exceeds the available context size (4096)"}
    ollama.status = 400
    with pytest.raises(Refused, match=r"too long\. Attach less"):
        tell(at(ollama))


def test_another_program_with_an_address(other: Place) -> None:
    assert at(other).problem() is None
    assert "only the-model" in str(at(other, model="another").problem())
    tell(at(other, effort="low"))
    path, _, body = other.asked[-1]
    assert (path, body["reasoning_effort"]) == ("/v1/chat/completions", "low")


def test_nobody_home() -> None:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    for host in ("127.0.0.1", "localhost"):
        service = Service("local", {"url": f"http://{host}:{port}", "model": "m"})
        assert "start it first" in str(service.problem())
    assert "`model`" in str(Service("local", {"url": "http://localhost"}).problem())


def test_a_stop_does_not_wait_for_the_other_side() -> None:
    """On Windows, leaving politely is not enough when the other side does not listen."""
    with socket.socket() as deaf:
        deaf.bind(("127.0.0.1", 0))
        deaf.listen()
        url = f"http://127.0.0.1:{deaf.getsockname()[1]}"
        service = Service("local", {"url": url, "model": "m"})
        service.__dict__["_version"] = ()  # it would not answer that question either
        stops = list[Stop]()
        threading.Timer(0.5, lambda: [stop() for stop in stops]).start()
        start = time.monotonic()
        with pytest.raises(Refused, match="it was stopped"):
            service.answer(Task("hello", Path()), stops.append)
        assert time.monotonic() - start < 4
        stops[0]()  # a second time is no trouble


def test_localhost_is_found_at_once(ollama: Place) -> None:
    """Windows tries its first address for two seconds, and Ollama only answers at the second."""
    service = Service("local", {"url": f"http://localhost:{ollama.server_port}", "model": "x"})
    start = time.monotonic()
    service.problem()
    service.where()
    assert time.monotonic() - start < 1


# --- answers that are not what they seem ----------------------------------------------------------


def choice(content: object, end: str = "stop", read: int | None = None) -> dict[str, Any]:
    message = {"role": "assistant", "content": content}
    usage = {"usage": {"prompt_tokens": read}} if read else {}
    return {"model": "m", "choices": [{"message": message, "finish_reason": end}], **usage}


def test_an_answer_that_was_cut_says_so(other: Place) -> None:
    other.reply = choice("The first half", end="length")
    assert "stops before its end" in tell(at(other)).text
    other.reply = choice("", end="length")
    with pytest.raises(Refused, match="no room"):
        tell(at(other))


def test_a_text_that_was_not_read_to_its_end_says_so(other: Place) -> None:
    long = json.dumps({"say": "word " * 500})
    other.reply = choice("Nice text", read=100)
    assert "WARNING" in tell(at(other), long).text
    other.reply = choice("Nice text", read=700)
    assert "WARNING" not in tell(at(other), long).text


def test_the_thoughts_of_the_model_stay_out(other: Place) -> None:
    other.reply = choice("<think>Hmm, 41?</think>\n42")
    assert tell(at(other)).text == "42"
    other.reply = choice([{"type": "thinking", "thinking": "41?"}, {"type": "text", "text": "42"}])
    assert tell(at(other)).text == "42"
    other.reply = choice("The tag </think> ends it")
    assert tell(at(other)).text == "The tag </think> ends it"


@pytest.mark.parametrize("reply", [{}, {"choices": []}, {"choices": [{}]}, [], "oops", None])
def test_an_answer_we_cannot_read_is_a_failure(other: Place, reply: Any) -> None:
    other.reply = reply if reply is not None else {"choices": [{"message": None}]}
    with pytest.raises(Refused):
        tell(at(other))


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ({"error": {"message": "no such model"}}, "no such model"),
        ({"error": "too long"}, "too long"),
        ({"message": "pay first"}, "pay first"),
        ({"detail": "busy"}, "busy"),
        ("", "did not say why"),
    ],
)
def test_each_way_to_say_what_went_wrong(body: object, why: str) -> None:
    assert why in module.reason(body)


# --- what runs on this computer -------------------------------------------------------------------


def test_setup_finds_what_runs_here(
    ollama: Place, other: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    ollama.tags = [
        {"name": "bge-m3:latest", "capabilities": ["embedding"]},
        {"name": "llama3.2:3b", "capabilities": ["completion", "tools"]},
        {"name": "qwen3:8b", "capabilities": ["completion"]},
    ]
    other.tags = [{"name": "text-embedding-nomic"}, {"name": "gemma"}]
    real = Service.__init__

    def elsewhere(self: Service, name: str, lines: dict[str, Any]) -> None:
        port = {"ollama": ollama, "lmstudio": other}[name].server_port
        url = lines["url"].replace("11434", str(port)).replace("1234", str(port))
        real(self, name, {**lines, "url": url})

    monkeypatch.setattr(Service, "__init__", elsewhere)
    assert nearby() == {
        "ollama": ("http://localhost:11434", ["llama3.2:3b", "qwen3:8b"]),
        "lmstudio": ("http://localhost:1234/v1", ["gemma"]),
    }
