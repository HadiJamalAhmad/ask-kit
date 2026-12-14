"""Stand-ins for the programs and the services, so that the tests need none and use nobody's quota.

The task is a piece of JSON that tells them what to do:

    say    the text to answer
    fail   the error to end with
    exit   answer, then end with this number, like a program that broke half-way
    wait   seconds to wait first
    open   files to try, each through the guard, the way the real program starts it. The answer
           is what was in those it could open
    write  the same for files to write (nothing is written)
    error  for Claude Code: call the answer an error
    show   "variables", "folder" or "key": answer with those
    as     the model to answer as. Left out, it is the one they were asked for, so that a test sees
           whether the settings reached them.

tests/real_programs.py tries the real programs.
"""

import json
import os
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

# --- programs -------------------------------------------------------------------------------------


def order_in(prompt: str) -> dict[str, Any]:
    """It comes after our own words to whoever is asked, and before the files."""
    try:
        found = json.JSONDecoder().raw_decode(prompt.rpartition("The task:\n\n")[2])[0]
        return dict(found)
    except ValueError:
        return {"say": "ok"}


def after(words: list[str], option: str) -> str:
    return words[words.index(option) + 1] if option in words else ""


def allowed(command: str | list[str], call: dict[str, Any]) -> bool:
    """What the guard says, started as the program starts it: directly, or by the shell."""
    typed = json.dumps(call).encode()
    said = subprocess.run(command, input=typed, capture_output=True, shell=isinstance(command, str))
    return "deny" not in json.dumps(json.loads(said.stdout))


Call = Callable[[str], dict[str, Any]]  # a place, then what the program tells the guard about it


def carry_out(order: dict[str, Any], guard: str | list[str] = "", *tools: Call) -> str:
    """The text of the answer. `tools`: the one that opens a file, then the one that writes it."""
    if order.get("show") == "variables":
        return json.dumps(dict(os.environ))
    if order.get("show") == "folder":
        return os.getcwd()
    if order.get("show") == "key":
        return "it is " + "sk-" + "abcdefghij1234567890"
    if "open" not in order and "write" not in order:
        return str(order.get("say", ""))
    look, edit = tools
    could = {}
    for place in order.get("open", []):
        if allowed(guard, look(place)):
            could[place] = Path(place).read_text(encoding="utf-8")
    for place in order.get("write", []):
        if allowed(guard, edit(place)):
            could[place] = "written"
    return json.dumps(could)


def claude(words: list[str], order: dict[str, Any]) -> None:
    settings = json.loads(Path(after(words, "--settings")).read_text(encoding="utf-8"))
    hook = settings["hooks"]["PreToolUse"][0]["hooks"][0]
    text = carry_out(
        order,
        [hook["command"], *hook["args"]],
        lambda place: {"tool_name": "Read", "tool_input": {"file_path": place}},
        lambda place: {"tool_name": "Write", "tool_input": {"file_path": place, "content": "x"}},
    )
    print(json.dumps({"type": "assistant", "message": {"model": after(words, "--model")}}))
    print(json.dumps({"type": "result", "is_error": "error" in order, "result": text}))


def vibe(words: list[str], order: dict[str, Any]) -> None:
    home = Path(os.environ["VIBE_HOME"])
    hook = tomllib.loads((home / "hooks.toml").read_text(encoding="utf-8"))["hooks"][0]

    def call(tool: str, **fields: str) -> dict[str, Any]:
        return {"tool_name": f"file_system.{tool}", "tool_input": fields}

    text = carry_out(
        order,
        hook["command"],
        lambda place: call("read_file", path=place),
        lambda place: call("write_file", path=place, content="x"),
    )
    export = Path(after(words, "--output-dir"), "export.json")
    export.parent.mkdir()
    export.write_text(json.dumps({"config": {"active_model": after(words, "--model")}}))
    print(text)


def antigravity(words: list[str], order: dict[str, Any]) -> None:
    hooks = json.loads((Path.home() / ".gemini" / "config" / "hooks.json").read_text())

    def call(tool: str, **fields: str) -> dict[str, Any]:
        return {"toolCall": {"name": tool, "args": fields}, "cwd": os.getcwd()}

    text = carry_out(
        order,
        hooks["ask-kit"]["PreToolUse"][0]["hooks"][0]["command"],
        lambda place: call("view_file", AbsolutePath=place),
        lambda place: call("write_to_file", TargetFile=place, CodeContent="x"),
    )
    print(json.dumps({"init": {"model": after(words, "--model")}}))
    print(json.dumps({"result": {"response": text}}))


def codex(words: list[str], order: dict[str, Any]) -> None:
    print(f"model: {after(words, '--model')}", file=sys.stderr)
    Path(after(words, "--output-last-message")).write_text(carry_out(order), encoding="utf-8")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    who, *words = sys.argv[1:]
    typed = sys.stdin.buffer.read().decode("utf-8")
    if who == "antigravity":
        typed = json.loads(typed)["message"]["content"]
    order = order_in(typed)
    if "as" in order:
        words[words.index("--model") + 1] = order["as"]
    time.sleep(order.get("wait", 0))
    if "fail" in order:
        sys.exit(order["fail"])
    {"claude": claude, "codex": codex, "antigravity": antigravity, "vibe": vibe}[who](words, order)
    sys.exit(order.get("exit", 0))


# --- services -------------------------------------------------------------------------------------


class Place(ThreadingHTTPServer):
    """What a test can set, and look at afterwards."""

    daemon_threads = True
    ollama = True
    version = "0.40.16"
    tags: list[dict[str, Any]]
    asked: list[tuple[str, dict[str, str], dict[str, Any]]]  # path, headers, body
    reply: dict[str, Any] | None = None  # instead of what the order says
    status = 200
    left = False  # the other side hung up while it waited


class Desk(BaseHTTPRequestHandler):
    server: Place

    def log_message(self, *args: object) -> None: ...

    def give(self, status: int, body: object, **headers: str) -> None:
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self) -> None:
        self.server.asked.append((self.path, dict(self.headers), {}))
        if self.path == "/api/version" and self.server.ollama:
            return self.give(200, {"version": self.server.version})
        if self.path == "/api/tags" and self.server.ollama:
            return self.give(200, {"models": self.server.tags})
        if self.path == "/v1/models" and not self.server.ollama:
            return self.give(200, {"data": [{"id": tag["name"]} for tag in self.server.tags]})
        # LM Studio says 200 to everything it does not know.
        self.give(200, {"error": f"Unexpected endpoint or method. (GET {self.path})"})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.asked.append((self.path, dict(self.headers), body))
        order = order_in(body["messages"][0]["content"])
        if order.get("wait"):
            self.connection.settimeout(order["wait"])
            try:
                self.server.left = self.connection.recv(1) == b""
                return
            except TimeoutError:
                self.connection.settimeout(None)
        if "fail" in order:
            return self.give(500, {"error": {"message": order["fail"]}})
        if self.server.reply is not None:
            return self.give(self.server.status, self.server.reply, Location="http://127.0.0.1:1/")
        message = {"role": "assistant", "content": order.get("say", "")}
        if self.path == "/api/chat" and self.server.ollama:
            end = {"done": True, "done_reason": "stop", "prompt_eval_count": 1}
            return self.give(200, {"model": body["model"], "message": message, **end})
        if self.path == "/v1/chat/completions":
            choices = [{"message": message, "finish_reason": "stop"}]
            return self.give(200, {"model": body["model"], "choices": choices})
        self.give(404, {"error": "no such place"})


@contextmanager
def place(ollama: bool) -> Iterator[Place]:
    server = Place(("127.0.0.1", 0), Desk)
    server.ollama, server.asked = ollama, []
    server.tags = [{"name": "the-model", "capabilities": ["completion"]}]
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
