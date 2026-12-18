# ask-kit

[![ci](https://github.com/HadiJamalAhmad/ask-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/HadiJamalAhmad/ask-kit/actions/workflows/ci.yml)

People who use several AI assistants copy text from one window to the next, because the assistants
cannot reach each other. With ask-kit, each one can give another a task and get the answer back, and
nothing is sent before its owner has read it and clicked Yes.

![The window that asks before every task](docs/window.png)

In a terminal, inside a project:

```
ask codex "review my last commit"
ask codex,vibe "review my last commit"          both at the same time, each on its own
ask codex --write "add the missing tests"       it works in a copy, you keep what you want
ask ollama --file app.py "explain this file"    a model on your own computer
```

Or in the middle of a chat with any of them: *"ask Codex to check this"*.

| You can ask | Through | It can open |
|---|---|---|
| Claude Code, Codex, Antigravity, Vibe | the program and the login you have already | the one project you name |
| Ollama, LM Studio | the model on your own computer | nothing: it sees the text you send |
| any service with an API key | the format of OpenAI, which most of them share | nothing: the same |

## One decision: the lock is a program, not a sentence

An assistant reads texts that strangers wrote, like a web page or a file in a project, and such a
text can tell it to open your private files. "Please stay in this folder" does not stop that. And the
four programs each have their own way to restrict them, which changes with their versions.

So whoever is asked is locked in by a program that says **what is allowed and refuses the rest**: the
files of one project, and a few commands that only look. A new tool in a later version, a command we
did not think of or an error in the lock itself all get a no. For Codex the system does this; for the
others it is [guard.py](src/ask_kit/guard.py), which they start before each step.

A polite model never tries the closed doors, so a lock that does nothing looks perfect with it.
[tests/real_programs.py](tests/real_programs.py) therefore starts the real programs with a stand-in
for their model, which orders them to open everything that is closed. It needs no login and no
quota, and runs each program once without the lock, to show that the orders work.

To watch it with Claude Code, `uv run python -m examples.lock_demo` prints what comes back: without
the lock, three fake secrets leak; with it, each order is refused, by the lock in its own words.

## Run it

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and git.

```
uv tool install .      in this folder
ask-kit setup          finds your AIs and writes your settings. Changes nothing else
ask-kit setup          after you read them: gives each AI the tool, on your yes
ask-kit check          who can be asked, and why the others cannot
```

To work on it, in this folder:

```
uv run pytest; uv run ruff check; uv run mypy             before each change is kept
uv run python -m tests.real_programs claude codex vibe    the locks, with the real programs
uv run python -m tests.real_askers claude codex vibe      can they ask each other, the same way
uv run python tests/break_it.py . FOLDER                  does a test fail for each of 147 breaks
```

The two proofs need no login and no quota: each program talks to a stand-in for its model. Name only
the programs you have. The last one is slow, and FOLDER is an empty folder for its copies.

## Where it stands

| | Windows 11 | Linux | macOS |
|---|---|---|---|
| The tests, with stand-ins for the programs (also on every push, by [ci](.github/workflows/ci.yml)) | pass | pass | pass |
| Claude Code, Codex, Vibe: the locks, with the real programs | hold | hold | Claude Code holds; Codex, Vibe never run |
| Claude Code, Codex, Vibe: they ask another one, with the real programs | yes | yes | never run |
| Antigravity, with the real program | never run | never run | never run |
| A test fails for each of the 147 deliberate breaks | [yes](https://github.com/HadiJamalAhmad/ask-kit/actions/runs/49925604268) | never run | 140: the 7 others break code only Windows runs |

Linux means an empty Ubuntu 24.04, as an ordinary user, in a container. It has no window yet: you
type your yes in a terminal. An assistant has no keyboard, so there the assistants cannot ask each
other in daily use; the proof leaves the window out. macOS means macOS 13 on Apple silicon. The 147
breaks run on Windows by [break-it](.github/workflows/break-it.yml), started by hand: it takes
about ten minutes.

More: [the guide for the owner](docs/your-guide.md), [setting it up for somebody
else](docs/visit.md).

MIT licence: see [LICENSE](LICENSE).
