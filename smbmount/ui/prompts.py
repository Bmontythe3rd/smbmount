"""Interactive prompts built on questionary.

All password input uses questionary.password() which masks the input so
credentials never appear in the terminal.
"""

from typing import List, Optional

import questionary
from questionary import Choice, Style

from ..core.validation import (
    validate_credential,
    validate_host,
    validate_mount_point,
    validate_share,
)

# ------------------------------------------------------------------ #
# Style — matches the rest of the UI's cyan/blue palette              #
# ------------------------------------------------------------------ #

QSTYLE = Style([
    ("qmark",       "fg:cyan bold"),
    ("question",    "bold"),
    ("answer",      "fg:cyan bold"),
    ("pointer",     "fg:cyan bold"),
    ("highlighted", "fg:cyan bold"),
    ("selected",    "fg:green"),
    ("separator",   "fg:blue"),
    ("instruction", "fg:grey italic"),
])


def _validator(validate):
    def wrapped(value):
        try:
            validate(value)
            return True
        except ValueError as exc:
            return str(exc)

    return wrapped


def _credential_validator(label: str):
    return _validator(lambda value: validate_credential(label, value))


# ------------------------------------------------------------------ #
# Individual prompt helpers                                            #
# ------------------------------------------------------------------ #

def ask_host() -> Optional[str]:
    return questionary.text(
        "IP address or hostname of the SMB server:",
        instruction="e.g. 192.168.1.100  or  fileserver.local",
        style=QSTYLE,
        validate=_validator(validate_host),
    ).ask()


def ask_share() -> Optional[str]:
    return questionary.text(
        "Share name:",
        instruction="e.g. Documents  or  Media",
        style=QSTYLE,
        validate=_validator(validate_share),
    ).ask()


def ask_mount_point(suggested: str) -> Optional[str]:
    return questionary.text(
        "Local mount point:",
        default=suggested,
        instruction="Directory where the share will appear",
        style=QSTYLE,
        validate=_validator(validate_mount_point),
    ).ask()


def ask_username() -> Optional[str]:
    return questionary.text(
        "Username:",
        instruction="Leave blank for guest / anonymous access",
        style=QSTYLE,
        validate=_credential_validator("Username"),
    ).ask()


def ask_password() -> Optional[str]:
    """Prompt for password with input masking — never echoed to terminal."""
    return questionary.password(
        "Password:",
        style=QSTYLE,
        validate=_credential_validator("Password"),
    ).ask()


def ask_domain() -> Optional[str]:
    return questionary.text(
        "Domain (optional):",
        instruction="Leave blank if not on a Windows Active Directory domain",
        style=QSTYLE,
        validate=_credential_validator("Domain"),
    ).ask()


def ask_smb_version() -> Optional[str]:
    return questionary.select(
        "SMB protocol version:",
        choices=[
            Choice("Auto-negotiate (recommended for modern servers)", value=""),
            Choice("SMB 3.1.1  — Windows 10 / Server 2016+",          value="3.1.1"),
            Choice("SMB 3.0    — Windows 8 / Server 2012+",           value="3.0"),
            Choice("SMB 2.1    — Windows 7 / Server 2008 R2",        value="2.1"),
            Choice("SMB 1.0    — Legacy only (insecure, avoid)",       value="1.0"),
        ],
        style=QSTYLE,
    ).ask()


def ask_mount_options() -> Optional[dict]:
    """Return a dict of boolean mount options chosen by the user."""
    chosen: Optional[List[str]] = questionary.checkbox(
        "Extra options:",
        choices=[
            Choice("Test the connection before saving",   value="test",       checked=True),
            Choice("Mount the share immediately",         value="mount_now",  checked=True),
            Choice("Read-only (cannot write to share)",   value="read_only",  checked=False),
        ],
        style=QSTYLE,
    ).ask()

    if chosen is None:
        return None

    return {
        "test":      "test"      in chosen,
        "mount_now": "mount_now" in chosen,
        "read_only": "read_only" in chosen,
    }


def confirm(message: str, default: bool = True) -> Optional[bool]:
    return questionary.confirm(message, default=default, style=QSTYLE).ask()


def select_from_entries(
    prompt: str,
    entries,
    back_label: str = "← Go back",
) -> Optional[str]:
    """Display a list of fstab entries and return the chosen mount point (or None)."""
    if not entries:
        return None

    choices = [
        Choice(
            f"{e.host}/{e.share_name}  →  {e.mount_point}",
            value=e.mount_point,
        )
        for e in entries
    ]
    choices.append(Choice(back_label, value=None))

    return questionary.select(prompt, choices=choices, style=QSTYLE).ask()
