"""What must not travel: anything shaped like a key, in a text or in a variable."""

import os
import re

SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|\b(?:sk[-_]|glpat-|(?:pk|rk|whsec|re|gsk|hf|gh[pousr]|github_pat|npm|apify_api)_)"
    r"(?=[\w-]*\d)[\w-]{16,}"
    r"|\bxox[a-z]-[\w-]{10,}|\bAKIA[A-Z0-9]{16}\b|\bAIza[\w-]{30,}|\bGOCSPX-[\w-]{10,}"
    r"|\beyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]*"
    r"|(?<=://)[^\s:/@]+:[^\s/@]+(?=@)",
    re.S,
)
ASSIGNED = re.compile(
    r"(?i)((?:password|passwd|secret|token|api[_-]?key|mot de passe)[\w-]*[\"']?\s*[:=]\s*[\"']?)"
    r"(?=[^\s\"']*\d)[^\s\"'`,;)]{8,}"
)
SECRET_VARIABLE = re.compile(
    r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL|(?:^|_)(?:AUTH|PASS|PAT|COOKIE)(?:_|$)", re.I
)


def redact(text: str) -> str:
    """Take out anything shaped like a key or a password. A net, not a guarantee."""
    return ASSIGNED.sub(r"\1[secret removed]", SECRET.sub("[secret removed]", text))


def environment(own: tuple[str, ...]) -> dict[str, str]:
    """The variables a program starts with: its own provider's, and no other key or password.

    A program that runs commands can print its variables, and its answer would carry them away.
    """
    return {
        name: value
        for name, value in os.environ.items()
        if name.startswith(own)
        or not (SECRET_VARIABLE.search(name) or redact(value) != value or name == "CLAUDECODE")
    }
