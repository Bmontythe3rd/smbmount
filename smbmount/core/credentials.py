"""Secure credential storage for SMB shares.

Credentials are written to /etc/samba/credentials/ with mode 600 (root-only read),
so plaintext passwords are never embedded in /etc/fstab.
"""

import hashlib
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Optional

from .validation import validate_credential, validate_host, validate_share

CREDENTIALS_DIR = Path("/etc/samba/credentials")


def ensure_credentials_dir() -> None:
    """Create /etc/samba/credentials/ with strict permissions if it doesn't exist."""
    CREDENTIALS_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(CREDENTIALS_DIR, stat.S_IRWXU)       # 700 — root only
    os.chown(CREDENTIALS_DIR, 0, 0)


def _safe_name(host: str, share: str) -> str:
    """Build a readable, collision-resistant filename from host + share."""
    raw = f"{host}_{share}"
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._-")[:64]
    slug = slug or "share"
    digest = hashlib.sha256(f"{host}\0{share}".encode()).hexdigest()[:16]
    return f"{slug}-{digest}"


def credential_contents(username: str, password: str, domain: str = "") -> str:
    """Return mount.cifs credential-file content after validating each value."""
    validate_credential("Username", username)
    validate_credential("Password", password)
    validate_credential("Domain", domain)

    lines = [f"username={username}\n", f"password={password}\n"]
    if domain:
        lines.append(f"domain={domain}\n")
    return "".join(lines)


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
    host = validate_host(host)
    share = validate_share(share)
    contents = credential_contents(username, password, domain)
    ensure_credentials_dir()

    cred_file = CREDENTIALS_DIR / _safe_name(host, share)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{cred_file.name}.", dir=CREDENTIALS_DIR)
    tmp_file = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(contents)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_file, stat.S_IRUSR | stat.S_IWUSR)
        os.chown(tmp_file, 0, 0)
        os.replace(tmp_file, cred_file)
    except Exception:
        tmp_file.unlink(missing_ok=True)
        raise

    return cred_file


def remove_credentials(host: str, share: str) -> bool:
    """Delete a credential file. Returns True if the file existed."""
    cred_file = CREDENTIALS_DIR / _safe_name(host, share)
    if cred_file.exists():
        cred_file.unlink()
        return True
    return False


def remove_credentials_file(path: Path) -> bool:
    """Delete a credential file only when it is directly managed by SMBMount."""
    path = Path(path)
    if path.parent != CREDENTIALS_DIR:
        return False
    if path.exists() or path.is_symlink():
        path.unlink()
        return True
    return False


def credential_path(host: str, share: str) -> Optional[Path]:
    """Return the credential file path if it exists, else None."""
    p = CREDENTIALS_DIR / _safe_name(host, share)
    return p if p.exists() else None
