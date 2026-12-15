"""Can they ask? The real programs, connected by ask-kit, with a stand-in for their model.

    uv run python -m tests.real_askers claude codex vibe

The other half of real_programs.py. Each program gets the tool in a throwaway home folder, the way
`ask-kit setup` does it. The stand-in then orders it to ask another AI, which is a stand-in too, and
the answer has to come all the way back. Only the window is left out, because nobody is there to
click. No login, no quota, and nothing leaves this computer.
"""

import json
import os
import secrets
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

from ask_kit.ask import speak_utf8
from ask_kit.assistant import Program, run
from ask_kit.files import remove, write
from ask_kit.registry import PROGRAMS
from ask_kit.settings import settings_file
from tests import real_programs, stand_in
from tests.real_programs import Call, Model, orders, results, sent

YES = "import sys; from ask_kit.tool_server import Server; " + (
    "Server(sys.argv[1], sys.stdin.buffer, sys.stdout.buffer, lambda *_: True).serve()"
)


def claude(address: str, home: Path) -> tuple[list[str], dict[str, str]]:
    command = ["-p", "--output-format", "stream-json", "--verbose", "--model", "claude-opus-5-5"]
    command += ["--allowedTools", "mcp__ask-kit__ask_assistant"]
    return command, {"ANTHROPIC_BASE_URL": address, "ANTHROPIC_AUTH_TOKEN": "none"}


def codex(address: str, home: Path) -> tuple[list[str], dict[str, str]]:
    maker = f'{{name="here",base_url="{address}/v1",wire_api="responses"}}'
    command = ["exec", "--skip-git-repo-check", "--model", "gpt-6.1-sol"]
    command += ["-c", 'model_provider="here"', "-c", f"model_providers.here={maker}", "-"]
    return command, {"CODEX_HOME": str(home / ".codex")}


def vibe(address: str, home: Path) -> tuple[list[str], dict[str, str]]:
    config = home / ".vibe" / "config.toml"
    maker = f'[[providers]]\nname = "here"\napi_base = "{address}/v1"\n'
    model = '[[models]]\nname = "pretend"\nprovider = "here"\nalias = "pretend"\n'
    write(config, "enable_model_catalog = false\n" + config.read_text("utf-8") + maker + model)
    command = ["-p", "--approval-policy", "auto-approve", "--model", "pretend"]
    return command, {"MISTRAL_API_KEY": "none"}  # no login needed, and the real key stays home


def the_call(name: str, given: dict[str, Any]) -> Call:
    if name == "claude":
        return "mcp__ask-kit__ask_assistant", given
    if name == "vibe":
        use = f"await tools.mcp_ask_kit.ask_assistant({json.dumps(given)})"
        return "run_typescript", {"code": f"async function main() {{ return {use} }}"}
    use = f"await tools.mcp__ask_kit__ask_assistant({json.dumps(given)})"
    return "exec", f"try {{ text({use}) }} catch (e) {{ text(e) }}"


def attempt(name: str, home: Path, address: str) -> bool:
    program: type[Program] = PROGRAMS[name]
    project, word = home / "project", f"word-{secrets.token_hex(4)}"
    with stand_in.place(ollama=True) as other:
        url = f"http://127.0.0.1:{other.server_port}"
        write(settings_file(), f"[{name}]\n[local]\nurl = '{url}'\nmodel = 'the-model'\n")
        task = json.dumps({"say": f"The {word}, été ✓"})
        given = {"assistants": ["local"], "task": task, "project": str(project)}
        orders[:], sent[:] = [the_call(name, given)], []
        program.connect([sys.executable, "-c", YES, name])
        more, variables = {"claude": claude, "codex": codex, "vibe": vibe}[name](address, home)
        command = [*sys.modules[program.__module__].start_of(program.executable() or ""), *more]
        everything = {**os.environ, **variables}
        code, out, err = run(command, "Ask.", project, everything, 120, lambda stop: None)
    back = max((results(body) for body in sent), key=len, default=[])
    good = len(back) == 1 and word in back[0] and "Answered by the-model" in back[0]
    print(f"\n{name}: {'asked, and got the answer' if good else 'FAILED'}")
    print(f"  {back[0][:300] if back else (code, out[-600:], err[-600:])}")
    if not good:
        print(f"  its tools: {sorted(tool_names())}")
    return good


def tool_names() -> set[str]:
    tools = sent[0].get("tools", []) if sent else []
    return {str(tool.get("name") or (tool.get("function") or {}).get("name")) for tool in tools}


def main(names: list[str]) -> int:
    speak_utf8()
    real = Path.home()
    home = real / f"ask-kit-try-{secrets.token_hex(3)}"
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        (home / "project").mkdir(parents=True)
        os.environ["USERPROFILE"] = os.environ["HOME"] = str(home)
        os.environ["CODEX_HOME"] = str(home / ".codex")  # or Codex would change the real settings
        address = f"http://127.0.0.1:{server.server_port}"
        done = [attempt(name, home, address) for name in names]
    finally:
        server.shutdown()
        os.environ["USERPROFILE"] = os.environ["HOME"] = str(real)
        remove(home)
    print("\nAll of them can ask." if all(done) else "\nNot all of them can ask.")
    return int(not all(done))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or list(real_programs.WHO)))
