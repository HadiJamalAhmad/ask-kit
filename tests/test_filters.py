import pytest

from ask_kit.filters import redact

# Put together here, so that no tool takes this file for one that leaks keys.
KEYS = [
    "sk-" + "proj-abcdefghij1234567890",
    "ghp_" + "abcdefghijklmnop1234",
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "xoxb-" + "1234567890-abc",
    "eyJ" + "hbGciOiJIUzI1.eyJzdWIiOiIxMjM0.abc-def",
    "-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----",
    "password = 'hunter2hunter2'",
    '"api_key": "a1b2c3d4e5f6"',
    "mot de passe : Soleil2026",
    "postgres://me:s3cret@example.com/db",
]


@pytest.mark.parametrize("key", KEYS)
def test_a_key_is_taken_out(key: str) -> None:
    said = redact(f"before {key} after")
    assert "[secret removed]" in said
    assert key not in said
    assert said.startswith("before ")
    assert said.endswith(" after")


@pytest.mark.parametrize(
    "text",
    [
        "The token is read from the variable OPENAI_API_KEY.",
        "password = os.environ['PASSWORD']",
        "git show 3f4edbc5d6a7",
        "https://example.com:8080/a@b",
        "sk-learn and the risk-averse",
    ],
)
def test_ordinary_text_stays(text: str) -> None:
    assert redact(text) == text
