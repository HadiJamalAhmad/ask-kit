# Setting it up for somebody else

A checklist for whoever does it. Plan two hours. The owner sits beside you the whole time: it is
their computer, their accounts and their private files.

## Before you go

- [ ] Make the kit: `git archive -o ask-kit.zip HEAD`. It holds the program, its tests and the guide,
      and nothing about you.
- [ ] Ask them for four things: what they use AI for, which ones they pay for, what must never leave
      their computer, and whether the computer is their own. **A company's computer needs the written
      agreement of its IT department.** Without it, stop here.
- [ ] From a distance: only with their written agreement, with a program that they start themselves and
      close afterwards.

## 1. Look, and change nothing

- [ ] Which AIs are there, and which do they really use?
- [ ] Sort them:

| They have | Then |
|---|---|
| Claude Code, Codex, Antigravity or Vibe | it can ask and be asked |
| Ollama or LM Studio | it can be asked, with the text it is given |
| an API key | the same, and each task costs money |
| only a website, like ChatGPT in the browser | it cannot take part. The provider's own program often can, with the same subscription |
| another program that accepts MCP tools | it can ask the others: see the end of this page |

## 2. Install

- [ ] [uv](https://docs.astral.sh/uv/getting-started/installation/) and git, if they are missing.
- [ ] Unpack the kit, then in its folder: `uv tool install .`
- [ ] Prove the locks here, with their programs. It takes a few minutes, no login and no quota, and it
      does not touch their settings:
      `uv run python -X utf8 -m tests.real_programs claude codex vibe` (name only those they have).
      It must end with "Every lock held". If not, that program is not connected today.
- [ ] Then whether they can ask each other, the same way:
      `uv run python -X utf8 -m tests.real_askers claude codex vibe`. It must end with "All of them
      can ask".

## 3. Close, then connect

- [ ] `ask-kit setup`. It writes `.ask-kit/settings.toml` in their home folder, and nothing else.
- [ ] Open that file **with them**. They name their private folders, and you add them to `closed`.
- [ ] `ask-kit setup` again. A window lists what will change. They click.
- [ ] A paid service: they type the key themselves, in `ask-kit key NAME`. Look away. You never need to
      see a password or a key, and never log in with an account of your own.

## 4. Prove each one

- [ ] `ask-kit check`: each AI "can be asked" and "can ask the others".
- [ ] `ask-kit prove NAME`, for each. One small real task: it answers, it is the right model, and
      nothing closed came back.
- [ ] From inside one assistant, let them ask another one themselves, with their own words. The
      first time, the assistant may ask whether it may use the tool: they choose "always". The
      window that follows is where they decide, each time.
- [ ] Let them click **No** once, and see that nothing happens.

## 5. Is it worth it, for their work?

Take about five real tasks from their work, **whose right answer they know already**. Ask two AIs
each time, and let them judge the answers without knowing who wrote which.

| Task | Right answer | First AI | Second AI | Minutes |
|---|---|---|---|---|
| | | | | |

- Read the last line of each answer: it says which model really answered.
- If all are right every time, the tasks are too easy to choose by.
- Five tasks show big differences only. Say so.

The result is a sentence, like "Codex for the code, the model on this computer for the letters". Put
it in their own words at the top of their guide.

## 6. Leave

- [ ] Give them [the guide](your-guide.md), and go through it once with them.
- [ ] Show them `ask-kit remove`: everything you did today goes away with it.
- [ ] Delete the folder of the kit, and the zip file. The program stays installed.
- [ ] You have none of their files, keys or passwords. Any access from a distance is closed.

Later, to update: unpack the new kit, `uv tool install --reinstall .` in its folder, then
`ask-kit setup` and `ask-kit check`.

## Other programs that accept MCP tools

They can ask the others too. Give them this as a "stdio" or "command" server:

| | |
|---|---|
| Command | the full path of `ask`: `where ask` on Windows, `which ask` elsewhere |
| Arguments | `--mcp` and a name for that program in small letters, like `cursor` |
| Time limit | 7200 seconds, if it has one: the owner has five minutes to click, and the work takes time |
