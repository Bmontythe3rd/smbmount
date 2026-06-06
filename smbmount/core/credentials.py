"""Secure credential storage for SMB shares.

Credentials are written to /etc/samba/credentials/ with mode 600 (root-only read),
so plaintext passwords are never embedded in /etc/fstab.
"""

import os
import stat
from pathlib import Path
from typing import Optional

CREDENTIALS_DIR = Path("/etc/samba/credentials")


def ensure_credentials_dir() -> None:
    """Create /etc/samba/credentials/ with strict permissions if it doesn't exist."""
    CREDENTIALS_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(CREDENTIALS_DIR, stat.S_IRWXU)       # 700 — root only
    os.chown(CREDENTIALS_DIR, 0, 0)


def _safe_name(host: str, share: str) -> str:
    """Build a filesystem-safe filename from host + share."""
    raw = f"{host}_{share}"
    return raw.replace("/", "_").replace(" ", "_").replace("\\", "_").strip("_")


def save_credentials(
    host: str,
    share: str,
    username: str,
    password: str,
    domain: str = "",
) -> Path:
    """Write credentials to a root-only file and return its path.

    File format understood by mount.cifs:
        username=...
        password=...
        domain=...  (optional)
    """
    ensure_credentials_dir()

    cred_file = CREDENTIALS_DIR / _safe_name(host, share)

    lines = [f"username={username}\n", f"password={password}\n"]
    if domain:
        lines.append(f"domain={domain}\n")

    cred_file.write_text("".join(lines))
    os.chmod(cred_file, stat.S_IRUSR | stat.S_IWUSR)  # 600
    os.chown(cred_file, 0, 0)

    return cred_file


def remove_credentials(host: str, share: str) -> bool:
    """Delete a credential file. Returns True if the file existed."""
    cred_file = CREDENTIALS_DIR / _safe_name(host, share)
    if cred_file.exists():
        cred_file.unlink()
        return True
    return False


def credential_path(host: str, share: str) -> Optional[Path]:
    """Return the credential file path if it exists, else None."""
    p = CREDENTIALS_DIR / _safe_name(host, share)
    return p if p.exists() else None
