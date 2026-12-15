"""Break one line at a time in a copy of the kit, and list the breaks that no test notices.

A green test run only says the tests pass; this says they would fail if the code were wrong.
Run it by hand, it takes a while (about 145 breaks, four at a time):

    uv run python tests/break_it.py . <empty work folder> [break numbers]

Each entry: the file, a line exactly as it is in the code, what replaces it, and the tests that
must notice. When the code changes, an entry that no longer matches says NOT APPLIED.
"""

import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

kit, work = Path(sys.argv[1]), Path(sys.argv[2])
only = sys.argv[3:]
G, A, S, K, C, F, T, P = (
    "test_guard.py",
    "test_ask.py",
    "test_service.py",
    "test_kit.py",
    "test_contract.py",
    "test_files.py",
    "test_tool_server.py",
    "test_settings.py",
)
L, Y, W, X = "test_locks.py", "test_keys.py", "test_window.py", "test_places.py"
BREAKS = [
    # places
    ("places.py", 'unicodedata.normalize("NFC", name).casefold()', "name", [X, G]),
    ("places.py", "return parts[: len(start)] == start", "return parts == start", [A]),
    ("places.py", "if on_another_computer(place):", "if False:", [X, G]),
    ("places.py", 'if re.search(r"[*?\\[{]", place) and ".." in place:', "if False:", [G]),
    ("places.py", 'if part.casefold() == ".git":', 'if part == ".git":', [X, G]),
    ("places.py", 'if ":" in part:', "if False:", [G]),
    ("places.py", "if holds_keys(part):", "if False:", [G]),
    ("places.py", 'if place.lower().startswith("file:"):', "if False:", [X, G]),
    (
        "places.py",
        "(project / Path(place).expanduser()).resolve().relative_to(project)",
        "(project / Path(place).expanduser()).relative_to(project)",
        [G],
    ),
    ("places.py", "Path(place).expanduser()).resolve()", "Path(place)).resolve()", [G]),
    # guard
    ("guard.py", 'r"(?:(?a:[\\w@.:/~=+ -])"', 'r"(?:(?a:[\\w@.:/~=+ ;-])"', [G]),
    ("guard.py", 'r"(?:(?a:[\\w@.:/~=+ -])"', 'r"(?:(?a:[\\w@.:/~=+ \\n-])"', [G]),
    ("guard.py", 'r"(?:(?a:[\\w@.:/~=+ -])"', 'r"(?:(?a:[\\w@.:/~=+ >-])"', [G]),
    ("guard.py", 'r"(?:(?a:[\\w@.:/~=+ -])"', 'r"(?:(?a:[\\w@.:/~=+ ^-])"', [G]),
    (
        "guard.py",
        'r"|\\"[\\w @.:/*~=,+?#;&|<>()\\[\\]{}\'^-]*\\""',
        'r"|\\"[\\w @.:/*~=,+?#;&|<>()\\[\\]{}\'^$-]*\\""',
        [G],
    ),
    (
        "guard.py",
        'r"|\\"[\\w @.:/*~=,+?#;&|<>()\\[\\]{}\'^-]*\\""',
        'r"|\\"[\\w @.:/*~=,+?#;&|<>()\\[\\]{}\'^`-]*\\""',
        [G],
    ),
    ("guard.py", 'r"--(?:after|', 'r"--(?:output|after|', [G]),
    ("guard.py", 'r"--(?:after|', 'r"--(?:no-index|after|', [G]),
    ("guard.py", 'r"--(?:after|', 'r"--(?:untracked|after|', [G]),
    ("guard.py", "[pnilwEFcsbuhLABCMU]+", "[pnilwEFcsbuhLABCMUO]+[a-z]*", [G]),
    ("guard.py", "[pnilwEFcsbuhLABCMU]+", "[pnilwEFcsbuhLABCMUf]+", [G]),
    ("guard.py", 'for part in word.split(":") if part', "for part in [word] if part", [G]),
    ("guard.py", "elif text_next:", 'elif verb == "grep":', [G]),
    ("guard.py", 'return f"{tool} is closed for this task"', "return None", [G]),
    ("guard.py", "elif may_edit and tool in tools.edit:", "elif tool in tools.edit:", [G]),
    ("guard.py", "if name not in text)", 'if name in ("file_path", "path"))', [G]),
    ("guard.py", 'no = f"the lock failed ({type(e).__name__}: {e})"', "no = None", [C]),
    ("guard.py", 'LS_OPTIONS = re.compile(r"-[laRr1Aht]+")', 'LS_OPTIONS = re.compile(r".*")', [G]),
    (
        "guard.py",
        'if program != "git" or not words or words[0] not in GIT_VERBS:',
        'if program != "git" or not words:',
        [G],
    ),
    ("guard.py", 'GIT_VERBS = ("blame", ', 'GIT_VERBS = ("push", "blame", ', [G]),
    (
        "guard.py",
        "if no:\n            return no\n    elif tool in tools.look",
        "if False:\n            return no\n    elif tool in tools.look",
        [G],
    ),
    ("guard.py", 'file.write(json.dumps({"what": what, "no": no}) + "\\n")', "pass", [C]),
    # filters
    (
        "filters.py",
        'return ASSIGNED.sub(r"\\1[secret removed]", SECRET.sub("[secret removed]", text))',
        "return text",
        [A],
    ),
    ("filters.py", "SECRET_VARIABLE.search(name) or ", "", [C]),
    ("filters.py", " or redact(value) != value", "", [C]),
    ("filters.py", 'or name == "CLAUDECODE"', "", [C]),
    ("filters.py", "if name.startswith(own)\n        or not", "if not", [C]),
    (
        "filters.py",
        'ASSIGNED.sub(r"\\1[secret removed]", SECRET.sub("[secret removed]", text))',
        'SECRET.sub("[secret removed]", text)',
        [A, C, "test_filters.py"],
    ),
    # settings
    ("settings.py", 'raise _wrong(f"unknown line `{name}`")', "continue", [P]),
    (
        "settings.py",
        "raise _wrong(f\"unknown line `{line}` in [{name}]; known: {', '.join(LINES)}\")",
        "continue",
        [P],
    ),
    (
        "settings.py",
        "always = [Path.home() / name for name in KEYS]",
        "always = [Path.home() / name for name in ()]",
        [P],
    ),
    ("settings.py", "+ [kit_folder() / name for name in OURS]", "", [P]),
    ("settings.py", 'encoding="utf-8-sig"', 'encoding="utf-8"', [P]),
    ("settings.py", "if not folder.is_absolute():", "if False:", [P]),
    ("settings.py", "if type(minutes) is not int or not 1", "if not 1", [P]),
    ("settings.py", "if path.exists())", ")", [P]),
    # files
    ("files.py", "os.chmod(place, stat.S_IRWXU)", "pass", [F]),
    (
        "files.py",
        'raise Refused(f"{folder} could not be deleted: delete it yourself")',
        "pass",
        [F],
    ),
    (
        "files.py",
        'raise Refused(f"{path} cannot be read ({e}), so it was left alone") from None',
        "data = {}",
        [F],
    ),
    (
        "files.py",
        'raise Refused(f"{path} does not hold what was expected, so it was left alone")',
        "data = {}",
        [F],
    ),
    ("files.py", 'folder / f"{number}-{path.name}"', "folder / path.name", [F]),
    # window
    (
        "window.py",
        '"\\n".join(text[:LETTERS].splitlines()[:LINES])',
        "text[:LETTERS]",
        [A, "test_window.py"],
    ),
    (
        "window.py",
        '"\\n".join(text[:LETTERS].splitlines()[:LINES])',
        '"\\n".join(text.splitlines()[:LINES])',
        [A, "test_window.py"],
    ),
    ("window.py", 'if letter.isprintable() or letter == "\\n"', "", [A, "test_window.py"]),
    # copies
    ("copies.py", "if not marker.is_file() or marker.read_bytes() != copy.link:", "if False:", [A]),
    ("copies.py", '"-c", "core.hooksPath=/dev/null", ', "", [A]),
    ("copies.py", 'git(copy.root, "worktree", "remove", "--force", str(copy.top))', "pass", [A]),
    ("copies.py", "folder = top / project.relative_to(root)", "folder = top", [A]),
    ("copies.py", 'git(copy.top, "add", "--all")', "pass", [A]),
    # ask
    (
        "ask.py",
        "if not agree(title, exchange.question()):",
        "if not agree(title, exchange.question()) and False:",
        [A],
    ),
    ("ask.py", 'exchange.record_all("Not done", NO)', "pass", [A]),
    (
        "ask.py",
        "Exchange(names, filters.redact(text), project",
        "Exchange(names, text, project",
        [A],
    ),
    (
        "ask.py",
        "found[path.relative_to(project).as_posix()] = filters.redact(text)",
        "found[path.relative_to(project).as_posix()] = text",
        [A],
    ),
    ("ask.py", "if within(path, shut):", "if False:", [A]),
    ("ask.py", "if within(shut, path):", "if False:", [A]),
    ("ask.py", "if os.environ.get(ASKED):", "if False:", [A]),
    ("ask.py", "if name == asker:", "if False:", [A]),
    ("ask.py", "if sum(map(len, found.values())) > MOST_ATTACHED:", "if False:", [A]),
    ("ask.py", "closed = why_closed(name, project)\n", "closed = None\n", [A]),
    (
        "ask.py",
        "blind = [target.label for target in self.targets if not target.opens_files]",
        "blind = []",
        [A],
    ),
    (
        "ask.py",
        "check_project(str(copies.repository(self.project)), self.closed)",
        "copies.repository(self.project)",
        [A],
    ),
    ("ask.py", 'return f"(Answered by {model}, NOT by', 'return f"(Answered by {model}, by', [A]),
    ("ask.py", "record.unlink()", "pass", [A]),
    ("ask.py", 'said = f"{filters.redact(answer.text)}\\n\\n', 'said = f"{answer.text}\\n\\n', [A]),
    ("ask.py", "if on_another_computer(folder):", "if False:", [A]),
    ("ask.py", "if on_another_computer(str(path)):", "if False:", [A]),
    (
        "ask.py",
        "except Exception as e:\n            why = str(e)",
        "except Refused as e:\n            why = str(e)",
        [A],
    ),
    ("ask.py", "ThreadPoolExecutor(len(exchange.targets))", "ThreadPoolExecutor(1)", [A]),
    ("ask.py", "remove(left)", "pass", [A]),
    ("ask.py", "if problems:\n        raise", "if False:\n        raise", [A, C]),
    # assistant
    ("assistant.py", '**more, ASKED: "1"}', "**more}", [C]),
    (
        "assistant.py",
        "        finally:\n            remove(scratch)",
        "        finally:\n            pass",
        [C],
    ),
    ("assistant.py", "if code or not answer.text.strip():", "if code:", [C]),
    ("assistant.py", "if code or not answer.text.strip():", "if not answer.text.strip():", [C]),
    (
        "assistant.py",
        "why = filters.redact(err.strip() or out.strip())[-600:]",
        "why = (err.strip() or out.strip())[-600:]",
        [C],
    ),
    (
        "assistant.py",
        'process.communicate(typed.encode("utf-8"), timeout=seconds)',
        'process.communicate(typed.encode("utf-8"))',
        [C],
    ),
    ("assistant.py", "on_start(lambda: stop(process))", "pass", [C]),
    ("assistant.py", "cwd=folder,", "", [C]),
    ("assistant.py", "if real == script or not real.is_file():", "if False:", [C]),
    ("assistant.py", 'if real.suffix.lower() == ".exe":', "if False:", [C]),
    (
        "assistant.py",
        '[os.environ.get("PATH", ""), str(guard_program().parent)]',
        '[os.environ.get("PATH", "")]',
        [C],
    ),
    ("assistant.py", '{"PATH": path, **more, RULES:', '{"PATH": path, **more, "X":', [C]),
    ("assistant.py", '"may_edit": task.may_edit', '"may_edit": True', [C, L]),
    # locks
    ("adapters/claude.py", '"onFailure": "block",', "", [L]),
    ("adapters/claude.py", '"blockReadsOutsideWorkingDirectories": True,', "", [L]),
    ("adapters/claude.py", '"--setting-sources", ""]', '"--x"]', [L]),
    ("adapters/claude.py", '"acceptEdits" if task.may_edit else "dontAsk"', '"acceptEdits"', [L]),
    ("adapters/claude.py", "*(self.tools.edit if task.may_edit else ())", "*self.tools.edit", [L]),
    ("adapters/claude.py", 'if event.get("is_error"):', "if False:", [C]),
    ("adapters/vibe.py", "strict = true\\n", "\\n", [L]),
    ("adapters/vibe.py", 'outside_workdir = "deny"', 'outside_workdir = "ask"', [L]),
    ("adapters/vibe.py", "enable_mcp = false\n", "", [L]),
    ("adapters/vibe.py", '"accept-edits" if task.may_edit else "ask"', '"accept-edits"', [L]),
    ("adapters/codex.py", '"write" if task.may_edit else "read"', '"write"', [L]),
    (
        "adapters/codex.py",
        'reach |= {str(path): "deny" for path in with_keys_in(task.folder)}',
        "pass",
        [L],
    ),
    ("adapters/codex.py", 'options["windows.sandbox"] = "mxc"', "pass", [L]),
    ("adapters/codex.py", "reach |= self._own_folder()", "pass", [L]),
    ("adapters/codex.py", '"features.shell_snapshot": False,', "", [L]),
    (
        "adapters/codex.py",
        "return found[0].parent.parent if found else package",
        "return package",
        [L],
    ),
    ("adapters/codex.py", 'if b"LOCKED" in said.stdout:', "if True:", [L]),
    ("adapters/codex.py", '"approval_policy": "never",', "", [L]),
    ("adapters/antigravity.py", '[] if task.may_edit else ["write_file(*)"]', "[]", [L]),
    (
        "adapters/antigravity.py",
        "if not missing and not self._guard_is_there():",
        "if False:",
        [C, K, "test_antigravity.py"],
    ),
    ("adapters/antigravity.py", "if defined {RULES} ({guard}) else (echo {{}})", "{guard}", [C]),
    # service
    ("adapters/service.py", 'body["truncate"] = False', "pass", [S]),
    (
        "adapters/service.py",
        'if not self._here:\n            return ""',
        'if False:\n            return ""',
        [S],
    ),
    (
        "adapters/service.py",
        "with contextlib.suppress(Refused):\n            return keys.read",
        "if True:\n            return keys.read",
        [S],
    ),
    ("adapters/service.py", "if isinstance(seen, int) and 0 < seen < words:", "if False:", [S]),
    (
        "adapters/service.py",
        'if end == "length":\n            text +=',
        "if False:\n            text +=",
        [S],
    ),
    ("adapters/service.py", "if self._version < OLLAMA_REFUSES:", "if False:", [S]),
    ("adapters/service.py", 'self._ollama and self._listed().get("remote_host")', "None", [S]),
    ("adapters/service.py", "socket.close(line.detach())", "pass", [S]),
    ("adapters/service.py", "on_start(stop)", "pass", [C]),
    ("adapters/service.py", "if not self._own_network():", "if False:", [S]),
    ("adapters/service.py", "kind(self._reached_at, ", "kind(self.host, ", [S]),
    (
        "adapters/service.py",
        'if "completion" not in model.get("capabilities", ["completion"]):',
        "if False:",
        [S],
    ),
    ("adapters/service.py", 'text = THOUGHTS.sub("", text_of(', "text = (text_of(", [S]),
    (
        "adapters/service.py",
        'if self._ollama:\n            return f"stays',
        'if True:\n            return f"stays',
        [S],
    ),
    ("adapters/service.py", "if names and self.model not in names:", "if False:", [S]),
    # tool server
    ("tool_server.py", "if late:", "if False:", [T]),
    ("tool_server.py", "[] if os.environ.get(ASKED) else ", "", [T]),
    (
        "tool_server.py",
        "except Exception as e:  # whatever",
        "except KeyError as e:  # whatever",
        [T],
    ),
    ("tool_server.py", "if n != asker}", "}", [T]),
    (
        "tool_server.py",
        "threading.Thread(target=self.work, args=(id, given), daemon=True).start()",
        "self.work(id, given)",
        [T],
    ),
    (
        "tool_server.py",
        "for call in list(self.calls.values()):  # the assistant was closed\n            call.stop()",
        "pass",
        [T],
    ),
    # kit
    (
        "kit.py",
        'if not confirm(TITLE, "\\n".join(lines)):\n        print("Nothing was changed.")\n        return 1\n    print(f"Copies: {back_up(files)}")',
        'confirm(TITLE, "\\n".join(lines))\n    print(f"Copies: {back_up(files)}")',
        [K],
    ),
    ("kit.py", 'print(f"Copies: {back_up(files)}")', "pass", [K]),
    ("kit.py", "if program.connected() != needs:", "if False:", [K]),
    ("kit.py", "if not sys.stdin.isatty():", "if False:", [K]),
    ("kit.py", "keys.save(service.address, typed)", "keys.save(name, typed)", [K]),
    (
        "kit.py",
        'not any(words[closed] in said for closed in ("env", "drawer")),',
        "True,",
        [K],
    ),
    ("kit.py", '("it wrote nothing", not made),', '("it wrote nothing", True),', [K]),
    ("kit.py", 'if lines and not confirm(TITLE, "\\n".join(lines)):', "if False:", [K]),
    ("kit.py", "keys.delete(address)", "pass", [K]),
    ("kit.py", "fine = fine and there", "pass", [K]),
    ("keys.py", "if isinstance(keyring.get_keyring(), fail.Keyring):", "if False:", [Y]),
    (
        "keys.py",
        'return _keyring().get_password(STORE, address) or ""',
        'return _keyring().get_password(STORE, "x") or ""',
        [Y],
    ),
]


def attempt(number):
    file, old, new, tests = BREAKS[number]
    here = work / f"b{number}"
    shutil.rmtree(here, ignore_errors=True)
    shutil.copytree(kit / "src", here / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(kit / "tests", here / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(kit / "pyproject.toml", here)
    path = here / "src" / "ask_kit" / file
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        return number, f"NOT APPLIED ({text.count(old)} places)", ""
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
    tests = [f"tests/{t}" for t in tests if (here / "tests" / t).exists()]
    env = {**os.environ, "PYTHONPATH": str(here / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    command = [sys.executable, "-X", "utf8", "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider"]
    command += [f"--basetemp={here / 'tmp'}", *tests]
    try:
        said = subprocess.run(command, cwd=here, env=env, capture_output=True, timeout=400)
    except subprocess.TimeoutExpired:  # the tests hang: the break is noticed all the same
        shutil.rmtree(here, ignore_errors=True)
        return number, "noticed", "the tests hung"
    out = said.stdout.decode("utf-8", "replace")
    last = next((line for line in out.splitlines() if line.startswith(("FAILED", "ERROR"))), "")
    shutil.rmtree(here, ignore_errors=True)
    return (
        number,
        "noticed" if said.returncode == 1 else f"NOT NOTICED (exit {said.returncode})",
        last[:150],
    )


numbers = [int(x) for x in only] or range(len(BREAKS))
start, missed = time.time(), []
with ThreadPoolExecutor(4) as pool:
    for number, result, last in pool.map(attempt, numbers):
        if result != "noticed":
            missed.append(number)
            print(
                f"{number:3} {BREAKS[number][0]:24} {result}: {BREAKS[number][1][:90]!r} -> {BREAKS[number][2][:50]!r}",
                flush=True,
            )
        else:
            print(f"{number:3} {BREAKS[number][0]:24} {last}", flush=True)
print(
    f"{len(list(numbers)) - len(missed)} of {len(list(numbers))} noticed, in {time.time() - start:.0f} s. Missed: {missed}"
)
