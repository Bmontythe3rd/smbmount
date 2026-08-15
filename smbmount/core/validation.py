"""Validation for values that cross credential, fstab, and mount boundaries."""

from pathlib import Path

SUPPORTED_SMB_VERSIONS = {"", "1.0", "2.1", "3.0", "3.1.1"}


def _reject_control_characters(label: str, value: str) -> None:
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{label} cannot contain control characters.")


def validate_host(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Host is required.")
    _reject_control_characters("Host", value)
    if any(char.isspace() for char in value) or "/" in value or "\\" in value:
        raise ValueError(
            "Host must be a hostname or IP address without spaces or slashes."
        )
    return value


def validate_share(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Share name is required.")
    _reject_control_characters("Share name", value)
    if "/" in value or "\\" in value:
        raise ValueError("Share name cannot contain slashes.")
    return value


def validate_mount_point(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Mount point is required.")
    _reject_control_characters("Mount point", value)
    if not Path(value).is_absolute():
        raise ValueError("Mount point must be an absolute path.")
    return value


def validate_credential(label: str, value: str) -> str:
    _reject_control_characters(label, value)
    return value


def validate_smb_version(value: str) -> str:
    if value not in SUPPORTED_SMB_VERSIONS:
        raise ValueError(f"Unsupported SMB version: {value}")
    return value
