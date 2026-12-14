from collections.abc import Iterator

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.backends import fail

from ask_kit import keys
from ask_kit.settings import Refused


class InMemory(KeyringBackend):
    priority = 1

    def __init__(self) -> None:
        super().__init__()
        self.kept: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.kept.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.kept[service, username] = password

    def delete_password(self, service: str, username: str) -> None:
        del self.kept[service, username]


@pytest.fixture(autouse=True)
def store() -> Iterator[None]:
    """Never the password store of the one who runs the tests."""
    real = keyring.get_keyring()
    keyring.set_keyring(InMemory())
    yield
    keyring.set_keyring(real)


def test_a_key_is_kept_by_address() -> None:
    assert keys.read("api.example.com") == ""
    keys.save("api.example.com", "the key")
    assert keys.read("api.example.com") == "the key"
    assert keys.read("evil.example.com") == ""
    assert keys.delete("api.example.com") is True
    assert keys.delete("api.example.com") is False


def test_a_computer_without_a_store_says_so() -> None:
    keyring.set_keyring(fail.Keyring())
    with pytest.raises(Refused, match="no password store"):
        keys.read("api.example.com")
