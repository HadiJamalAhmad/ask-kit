"""The keys of paid services, in the password store of the system and in no file of ours.

A key is saved for an address, not for a name: whoever changes the `url` in the settings does not
get the key sent to the new place.
"""

from types import ModuleType

from ask_kit.settings import Refused

STORE = "ask-kit"


def read(address: str) -> str:
    """ "" when there is none."""
    return _keyring().get_password(STORE, address) or ""


def save(address: str, key: str) -> None:
    _keyring().set_password(STORE, address, key)


def delete(address: str) -> bool:
    """Was there one?"""
    if not read(address):
        return False
    _keyring().delete_password(STORE, address)
    return True


def _keyring() -> ModuleType:
    import keyring  # only here: it is slow to start, and most tasks need no key
    from keyring.backends import fail

    if isinstance(keyring.get_keyring(), fail.Keyring):
        raise Refused(
            "this computer has no password store to keep a key in. On Linux, install GNOME "
            "Keyring or KWallet"
        )
    return keyring
