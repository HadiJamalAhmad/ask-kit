# ask-kit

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

## Run it

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and git.

```
uv tool install .      in this folder
ask-kit setup          finds your AIs and writes your settings. Changes nothing else
ask-kit setup          after you read them: gives each AI the tool, on your yes
ask-kit check          who can be asked, and why the others cannot
```

To work on it: `uv run pytest`, `uv run ruff check`, `uv run mypy`.

## Where it stands

| | Windows 11 | macOS | Linux |
|---|---|---|---|
| The tests, with stand-ins for the programs | pass | never run | TODO |
| Claude Code, Codex, Vibe: the locks, with the real programs | hold | never run | never run |
| Antigravity: the lock, with the real program | never run | never run | never run |

On Linux there is no window yet: you type your yes in a terminal, so the assistants cannot ask each
other there.

More: [the guide for the owner](docs/your-guide.md), [setting it up for somebody
else](docs/visit.md).
