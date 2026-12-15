"""Any model with an address: Ollama or LM Studio on this computer, or a service with a paid key.

It is given a text and gives one back. It has no tools, so there is nothing to lock: it sees the
task and the files attached to it, and nothing else.

Ollama is asked in its own language, all the others in OpenAI's, which they share. Ollama knows
that one too, but there it cuts a text that is too long without a word, and answers about the rest.

Docs: https://docs.ollama.com/api/chat and https://platform.openai.com/docs/api-reference/chat
"""

import contextlib
import functools
import http.client
import ipaddress
import json
import re
import socket
import sys
import threading
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from ask_kit import filters, keys
from ask_kit.assistant import Answer, Assistant, OnStart, Task
from ask_kit.settings import Refused

OLLAMA_REFUSES = (0, 12, 6)  # the first version that can refuse a text instead of cutting it
QUICK = 5  # seconds, for a question to a program on this computer
THOUGHTS = re.compile(r"\A\s*<think>.*?</think>\s*", re.S)
WORD = re.compile(r"[^\W\d_]+")


class Service(Assistant):
    opens_files = False

    def __init__(self, name: str, lines: Mapping[str, Any]) -> None:
        super().__init__(name, lines)
        url = lines["url"].rstrip("/")
        try:
            parts = urlsplit(url)
            self.host, self.port = parts.hostname or "", parts.port
        except ValueError:
            self.host = ""
        plain = parts.netloc == parts.netloc.rpartition("@")[2] and not parts.query
        if parts.scheme not in ("http", "https") or not self.host or not plain:
            raise Refused(f"[{name}]: {url!r} is not an address like https://api.example.com/v1")
        self.safe, self.path = parts.scheme == "https", parts.path
        self.address = parts.netloc.lower()

    # --- before the owner's yes: nothing leaves the network for this

    def where(self) -> str:
        sees = "It sees only the task and what is attached to it"
        if self.safe:
            return f"goes to {self.address}, with your key: it can cost money. {sees}"
        elsewhere = self._ollama and self._listed().get("remote_host")
        if elsewhere:
            return f"goes through Ollama to {elsewhere}. {sees}"
        if not self._here:
            return f"goes to {self.address}, on your own network. {sees}"
        if self._ollama:
            return f"stays on this computer, in Ollama. {sees}"
        return f"goes to the program at {self.address}, on this computer. {sees}"

    def problem(self) -> str | None:
        if not self.model:
            return f"[{self.name}] needs a `model` in settings.toml"
        try:
            if self.safe:
                return None if keys.read(self.address) else self._needs_key("there is no key saved")
            return self._problem_nearby()
        except Refused as e:
            return str(e)

    def about(self) -> str:
        return f"{super().about()}, at {self.address}"

    def _needs_key(self, why: str) -> str:
        return f"{why} for {self.address}: run `ask-kit key {self.name}`"

    def _problem_nearby(self) -> str | None:
        if not self._own_network():
            return f"{self.address} is not on your own network, so its `url` must start with https"
        if not self._ollama:
            names = [model.get("id") for model in self._models("data", f"{self.path}/models")]
            if names and self.model not in names:
                return f"{self.address} has no {self.model}, only {', '.join(map(str, names))}"
            return None
        if self._version < OLLAMA_REFUSES:
            return "this Ollama is too old, and would cut a long text without saying so: update it"
        model = self._listed()
        if not model:
            return f"Ollama does not have {self.model} yet: run `ollama pull {self.model}`"
        if "completion" not in model.get("capabilities", ["completion"]):
            return f"{self.model} is not a model that answers: choose another one"
        return None

    def _own_network(self) -> bool:
        with contextlib.suppress(OSError):
            found = socket.getaddrinfo(self.host, self.port or 80, type=socket.SOCK_STREAM)
            return not any(ipaddress.ip_address(item[4][0]).is_global for item in found)
        raise Refused(f"there is no computer called {self.host}")

    @property
    def _here(self) -> bool:
        with contextlib.suppress(ValueError):
            return ipaddress.ip_address(self.host).is_loopback
        return self.host == "localhost"

    @functools.cached_property
    def _reached_at(self) -> str:
        """`localhost` is two addresses, and on Windows trying the silent one takes two seconds."""
        if self.host != "localhost":
            return self.host
        for address in ("127.0.0.1", "::1"):
            with contextlib.suppress(OSError):
                socket.create_connection((address, self.port or 80), timeout=QUICK).close()
                return address
        raise Refused(f"nothing answers at {self.address}: start it first")

    @functools.cached_property
    def _version(self) -> tuple[int, ...]:
        """Of Ollama. () when something else answers at that address."""
        said = self._request("GET", "/api/version", seconds=QUICK)[1]
        version = said.get("version") if isinstance(said, dict) else None
        return tuple(map(int, re.findall(r"\d+", str(version or ""))[:3]))

    @property
    def _ollama(self) -> bool:
        return bool(self._version)

    def _models(self, field: str, path: str) -> list[dict[str, Any]]:
        status, said = self._request("GET", path, seconds=QUICK)
        found = said.get(field) if status == 200 and isinstance(said, dict) else None
        return [model for model in found or [] if isinstance(model, dict)]

    def _listed(self) -> dict[str, Any]:
        """What Ollama says about our model. {} when it does not have it."""
        wanted = (self.model, f"{self.model}:latest")
        models = self._models("models", "/api/tags")
        return next((model for model in models if model.get("name") in wanted), {})

    # --- the task

    def answer(self, task: Task, on_start: OnStart) -> Answer:
        body: dict[str, Any] = {"model": self.model, "stream": False}
        body["messages"] = [{"role": "user", "content": task.prompt}]
        if not self.safe and self._ollama:
            body["truncate"] = False
            if self.effort:
                body["think"] = False if self.effort == "none" else self.effort
            said = self._ask("/api/chat", body, on_start)
            message, end, seen = said.get("message"), said.get("done_reason"), None
        else:
            if self.effort:
                body["reasoning_effort"] = self.effort
            said = self._ask(f"{self.path}/chat/completions", body, on_start)
            choice = (said.get("choices") or [{}])[0]
            message, end = choice.get("message"), choice.get("finish_reason")
            seen = (said.get("usage") or {}).get("prompt_tokens")
        text = THOUGHTS.sub("", text_of((message or {}).get("content")))
        if not text.strip():
            why = "it had no room left for an answer" if end == "length" else "it sent no text"
            raise Refused(f"{self.label} did not answer: {why}")
        if end == "length":
            text += "\n\n(WARNING: it had no room left, so this answer stops before its end.)"
        words = len(WORD.findall(task.prompt))
        if isinstance(seen, int) and 0 < seen < words:  # a word is never less than one token
            text += f"\n\n(WARNING: it was given {words:,} words, and says it read less than that.)"
        return Answer(text, str(said.get("model") or ""))

    def _ask(self, path: str, body: dict[str, Any], on_start: OnStart) -> dict[str, Any]:
        key = self._key()
        status, said = self._request("POST", path, body, self.seconds, key, on_start)
        if status == 200 and isinstance(said, dict):
            return said
        if status in (401, 403):
            raise Refused(self._needs_key("the key was refused" if key else "a key is needed"))
        why = reason(said)
        if "truncate" in body and "context" in why:
            why = (
                f"the task is too long. Attach less, or raise the context length in Ollama ({why})"
            )
        raise Refused(f"{self.label} did not answer (error {status}): {why}")

    def _key(self) -> str:
        """A paid service needs its key. A program on this computer may have one, and works without
        it: a computer with no password store must not stop it. Another computer on the network
        never gets one, since it is reached without https."""
        if self.safe:
            return keys.read(self.address)
        if not self._here:
            return ""
        with contextlib.suppress(Refused):
            return keys.read(self.address)
        return ""

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        seconds: int = QUICK,
        key: str = "",
        on_start: OnStart = lambda stop: None,
    ) -> tuple[int, Any]:
        """(status, what it said). An answer that sends us elsewhere is an error, and not followed:
        your text and your key go to the address in the settings and nowhere else."""
        kind = http.client.HTTPSConnection if self.safe else http.client.HTTPConnection
        connection = kind(self._reached_at, self.port, timeout=seconds)
        headers = {"Content-Type": "application/json", "User-Agent": "ask-kit"}
        headers |= {"Authorization": f"Bearer {key}"} if key else {}
        stopped = threading.Event()
        try:
            connection.connect()
            line = connection.sock

            def stop() -> None:
                stopped.set()
                hang_up(line)

            on_start(stop)
            connection.request(method, path, json.dumps(body) if body else None, headers)
            answer = connection.getresponse()
            said = answer.read().decode("utf-8", "replace")
        except TimeoutError:
            raise Refused(f"{self.label} did not answer within {seconds} seconds") from None
        except ConnectionRefusedError:
            raise Refused(f"nothing answers at {self.address}: start it first") from None
        except (OSError, http.client.HTTPException) as e:
            why = "it was stopped" if stopped.is_set() else e or type(e).__name__
            raise Refused(f"no answer from {self.address}: {why}") from None
        finally:
            connection.close()
        with contextlib.suppress(ValueError):
            return answer.status, json.loads(said)
        return answer.status, said


def nearby() -> dict[str, tuple[str, list[str]]]:
    """{name: (address, models that can answer)} of what runs on this computer. Starts nothing."""
    found = {}
    for name, url, field, path in (
        ("ollama", "http://localhost:11434", "models", "/api/tags"),
        ("lmstudio", "http://localhost:1234/v1", "data", "/v1/models"),
    ):
        with contextlib.suppress(Refused):
            models = Service(name, {"url": url})._models(field, path)
            names = [
                str(model.get("name") or model.get("id"))
                for model in models
                if "completion" in model.get("capabilities", ["completion"])
                and "embed" not in str(model.get("id"))
            ]
            if names:
                found[name] = (url, names)
    return found


def hang_up(line: socket.socket) -> None:
    """Leave now. Ollama then stops working on an answer that nobody waits for."""
    with contextlib.suppress(OSError):
        line.shutdown(socket.SHUT_RDWR)
    if sys.platform == "win32" and line.fileno() >= 0:  # there, only closing it ends the wait
        socket.close(line.detach())


def text_of(content: object) -> str:
    """A text, or a list of parts where some are only the model's thoughts."""
    if isinstance(content, list):
        parts = (part for part in content if isinstance(part, dict) and part.get("type") == "text")
        return "".join(str(part.get("text") or "") for part in parts)
    return content if isinstance(content, str) else ""


def reason(said: object) -> str:
    """Each service has its own way to say what went wrong."""
    if isinstance(said, dict):
        found = said.get("error") or said.get("message") or said.get("detail") or said
        said = found.get("message", found) if isinstance(found, dict) else found
    return filters.redact(str(said).strip())[:400] or "it did not say why"
