"""The tool the assistants get, so that they can ask each other: `ask --mcp NAME`.

NAME is the one that starts it. It speaks MCP, the way that assistants agreed on for tools: one JSON
message per line, on the input and the output of a program they start themselves. So there is no
port, no password and nothing left running when they close.

Docs: https://modelcontextprotocol.io/specification/2025-06-18/basic
"""

import contextlib
import json
import os
import threading
from typing import Any, BinaryIO

from ask_kit import __version__, settings
from ask_kit.ask import Agree, ask
from ask_kit.assistant import ASKED, Stop
from ask_kit.registry import assistants
from ask_kit.settings import Refused
from ask_kit.window import confirm

Id = int | str


class Server:
    def __init__(self, asker: str, read: BinaryIO, write: BinaryIO, agree: Agree = confirm) -> None:
        self.asker, self.read, self.write, self.agree = asker, read, write, agree
        self.one_at_a_time = threading.Lock()  # for writing
        self.calls: dict[Id, Call] = {}

    def serve(self) -> None:
        for line in self.read:
            with contextlib.suppress(ValueError):
                message = json.loads(line)
                if isinstance(message, dict):
                    self.handle(message)
        for call in list(self.calls.values()):  # the assistant was closed
            call.stop()

    def handle(self, message: dict[str, Any]) -> None:
        id, method, given = message.get("id"), message.get("method"), message.get("params") or {}
        if method == "notifications/cancelled":
            call = self.calls.get(given.get("requestId", ""))
            if call:
                call.stop()
        elif id is None or method is None:
            return  # other news, or an answer to a question we did not ask
        elif method == "initialize":
            self.answer(
                id,
                {
                    "protocolVersion": given.get("protocolVersion", "2025-06-18"),
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "ask-kit", "version": __version__},
                },
            )
        elif method == "ping":
            self.answer(id, {})
        elif method == "tools/list":  # whoever is asked may not ask in turn
            self.answer(id, {"tools": [] if os.environ.get(ASKED) else [tool(self.asker)]})
        elif method == "tools/call":  # on the side: it must still hear a cancel
            self.calls[id] = Call()
            threading.Thread(target=self.work, args=(id, given), daemon=True).start()
        else:
            self.send({"id": id, "error": {"code": -32601, "message": f"unknown: {method}"}})

    def work(self, id: Id, given: dict[str, Any]) -> None:
        asked = given.get("arguments") or {}
        text, failed = "", True
        try:
            text = ask(
                words(asked.get("assistants")),
                str(asked.get("task") or ""),
                str(asked.get("project") or ""),
                may_edit=asked.get("write") is True,
                files=words(asked.get("files")),
                asker=self.asker,
                agree=self.agree,
                on_start=self.calls[id].started,
            )
            failed = False
        except Refused as e:
            text = f"Not done: {e}"
        except Exception as e:  # whatever broke, the assistant that waits must hear of it
            text = f"Not done: {type(e).__name__}: {e}"
        del self.calls[id]
        self.answer(id, {"content": [{"type": "text", "text": text}], "isError": failed})

    def answer(self, id: Id, result: dict[str, Any]) -> None:
        self.send({"id": id, "result": result})

    def send(self, body: dict[str, Any]) -> None:
        line = json.dumps({"jsonrpc": "2.0", **body}) + "\n"
        with self.one_at_a_time, contextlib.suppress(OSError):  # they may have left already
            self.write.write(line.encode("utf-8"))
            self.write.flush()


class Call:
    """One task under way, with what stops it: one for each who is asked."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.stopped = False
        self.stops: list[Stop] = []

    def started(self, stop: Stop) -> None:
        with self.lock:
            self.stops.append(stop)
            late = self.stopped
        if late:  # cancelled while the window was still open
            stop()

    def stop(self) -> None:
        with self.lock:
            self.stopped, stops = True, list(self.stops)
        for stop in stops:
            stop()


def words(given: object) -> list[str]:
    """A list of texts. Some models send one text where a list is asked."""
    items = given if isinstance(given, list) else [given]
    return [item for item in items if isinstance(item, str) and item]


def tool(asker: str) -> dict[str, Any]:
    """What the assistant reads about it. The names come from the settings, as they are now."""
    try:
        others = {n: a for n, a in assistants(settings.load()).items() if n != asker}
    except Refused:
        others = {}  # using the tool will then say what is wrong with the settings
    blind = [name for name, other in others.items() if not other.opens_files]
    files = "Files of the project to start with, by their path in it."
    if blind:
        files += (
            f" {', '.join(blind)} cannot open files: attach here everything the task needs, "
            "and nothing more."
        )
    names: dict[str, Any] = {"type": "string"}
    if others:
        names["enum"] = list(others)
    return {
        "name": "ask_assistant",
        "description": (
            "Give a task to another AI of this user and get its answer: a second opinion, a review "
            "or work to do at the same time. Use it only when the user asks for another AI by name "
            "or agrees to it. The user first sees the whole task in a window, and can refuse. The "
            "other AI knows nothing of this conversation: write a task that stands on its own. Do "
            "not put anything private in it that the task does not need. Check the answer yourself "
            "before you rely on it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "assistants": {
                    "type": "array",
                    "items": names,
                    "minItems": 1,
                    "description": "One or several. Several work at the same time, each alone.",
                },
                "task": {"type": "string", "description": "What to do, with what it must know."},
                "project": {
                    "type": "string",
                    "description": "The full path of the project's folder, the only one it opens.",
                },
                "files": {"type": "array", "items": {"type": "string"}, "description": files},
                "write": {
                    "type": "boolean",
                    "description": "Let it edit, in a copy of the project. Only if the user asks.",
                },
            },
            "required": ["assistants", "task", "project"],
        },
    }
