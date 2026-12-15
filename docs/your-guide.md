# Your AIs can now ask each other

For the owner of the computer. Nothing here needs a technical background.

## How to use it

In a chat with any of your assistants, say it in your own words:

> Ask Codex to check this letter for mistakes.
>
> Ask Codex and Vibe what they think of this plan, and compare their answers.

A window opens. It shows who will be asked, where your text goes and the text itself. **Yes** sends
it. **No** stops it. If you do nothing for five minutes, that is a no.

The first time, your assistant may ask whether it may use its new tool. Choose "always": the window
is where you decide, each time, and the assistant asking as well would only add a click.

You can do the same in a terminal, in the folder of your project: `ask codex "check letter.md"`.

## What to look at before you click Yes

- **Is it what you asked for?** If the window opens and you asked for nothing, click No.
- **Is something private in the text?** Everything you see there leaves your computer, unless the
  window says "stays on this computer".
- **Which project?** Whoever is asked can read all the files in that folder, except those that
  usually hold passwords. It cannot read anything outside it.
- **May it edit?** It then works in a copy. Your own files do not change until you take the result.

## What is protected, and what is not

Protected, in every task that goes through this window:

- everything outside the one project, and the files in it that can hold passwords or keys;
- the folders that you closed: nobody can be asked about those at all;
- your passwords and keys, which are also taken out of the text before it is sent, when they look
  like one.

Not protected:

- **your own chats.** When you talk to an assistant yourself, its own settings decide what it can
  open, as before;
- what was once saved in the history of a project (git), even if you deleted the file later;
- a private thing that you write in the task yourself;
- an assistant that you allowed to use your mouse and keyboard: it could click Yes for you.

## Change something

Your choices are in one file, `.ask-kit/settings.toml` in your home folder. It explains itself.

| You want to | Do this |
|---|---|
| close a folder | add it to `closed`, then `ask-kit check` |
| see who can be asked, and why not | `ask-kit check` |
| add a paid service | add its lines to the file, then `ask-kit key NAME`: you type the key yourself, and it goes in the password store of your computer |
| take an AI out | delete its lines, then `ask-kit setup` |
| read what was asked, and the answers | the files in `.ask-kit/asked`, kept for 30 days |
| remove everything | `ask-kit remove`, then `uv tool uninstall ask-kit` |

## When it does not work

- **"The task is too long" from Ollama.** A model on your computer reads only so much at once. Attach
  less, or raise the context length in the settings of Ollama, which needs more memory.
- **An answer that ends with "Answered by X, NOT by Y".** The program used another model than the one
  in your settings. Check the name there.
- **The window does not come.** Look behind your other windows. On Linux there is none.
- **An assistant says it has no such tool.** Close it and open it again, then run `ask-kit check`.
