# For whoever works on this code

`README.md` says what it does. `uv run pytest`, `uv run ruff check`, `uv run ruff format` and
`uv run mypy` must all pass before a commit.

- **A lock changed, or a program has a new version:** run `tests/real_programs.py` for it. The other
  tests use stand-ins, and cannot see whether an option still does what it did.
- **Tests never touch the real settings.** A throwaway HOME is not enough: on Windows, Codex asks the
  system where the home folder is. It has to be told with `CODEX_HOME`.
- **A new AI:** a program gets a file in `adapters/` and a line in `registry.py`. `tests/test_contract.py`
  must pass for it as it is. A model with an address needs no code, only lines in the settings.
- **No option without a reason beside it.** A line in an adapter that looks useless often closes
  something: the reason is in the comment, or in `tests/test_locks.py`.
- Nothing about a person, a folder or an account goes in this repository. It belongs in the settings
  of the one who uses it.

Not made, on purpose: a window on Linux, connections through a proxy, answers that arrive word by
word, and memory or rules shared between the assistants.
