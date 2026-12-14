from pathlib import Path

import pytest

from ask_kit import settings
from ask_kit.files import write
from ask_kit.registry import assistants
from ask_kit.settings import Refused


def given(text: str) -> settings.Settings:
    write(settings.settings_file(), text)
    return settings.load()


def test_what_is_written_is_what_counts(home: Path) -> None:
    (home / "Taxes").mkdir()
    found = given(f"minutes = 5\nclosed = ['{home / 'Taxes'}']\n[claude]\nmodel = 'opus'\n")
    assert found.closed == (home / "Taxes",)
    assert found.assistants == {"claude": {"minutes": 5, "model": "opus"}}


def test_notepad_can_write_it() -> None:
    settings.settings_file().parent.mkdir(parents=True)
    settings.settings_file().write_bytes(b"\xef\xbb\xbf[vibe]\r\nmodel = 'x'\r\n")
    assert settings.load().assistants["vibe"]["model"] == "x"


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("closd = []", "unknown line `closd`"),  # a lock with a typing mistake is no lock
        ("closed = 'C:/x'", "must be a list"),
        ("closed = ['Taxes']", "full paths"),
        ('closed = ["C:\\Users\\Ana"]', "single quotes"),
        ("minutes = 0", "1 to 120"),
        ("minutes = true", "1 to 120"),
        ("[claude]\nmodle = 'x'", "unknown line `modle`"),
        ("[claude]\nmodel = 3", "wrong kind"),
        ("[claude]\nmodel = ''", "wrong kind"),
        ("[claude]\nminutes = 999", "1 to 120"),
        ('["../x"]\nurl = "http://localhost"', "small letters"),
        ("[claude", "cannot be read"),
    ],
)
def test_a_mistake_stops_everything_and_is_explained(text: str, why: str) -> None:
    with pytest.raises(Refused) as told:
        given(text)
    assert why in str(told.value)


@pytest.mark.parametrize(
    "text",
    [
        "[clade]\nmodel = 'x'",  # neither a program nor an address
        "[claude]\nurl = 'https://api.example.com'",
        "[x]\nurl = 'ftp://example.com'",
        "[x]\nurl = 'https://me:secret@example.com'",
        "[x]\nurl = 'example.com/v1'",
        "[x]\nurl = 'http://localhost:port'",
    ],
)
def test_a_section_must_be_a_program_or_an_address(text: str) -> None:
    with pytest.raises(Refused):
        assistants(given(text))


def test_no_settings_says_what_to_do() -> None:
    with pytest.raises(Refused, match="ask-kit setup"):
        settings.load()


def test_keys_and_logins_are_closed_without_asking(home: Path) -> None:
    for name in (".ssh", ".aws"):
        (home / name).mkdir()
    found = given("closed = []").everything_closed()
    assert {home / ".ssh", home / ".aws", settings.settings_file()} == set(found)
