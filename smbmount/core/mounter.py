"""Core SMB mounting logic.

Handles:
  - Dependency checks (cifs-utils)
  - Temporary test mounts (connection verification)
  - Permanent mounts via fstab
  - Unmounting and cleanup
"""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional, Tuple

from .credentials import save_credentials, remove_credentials
from .fstab import FstabEntry, FstabManager


# ------------------------------------------------------------------ #
# Dependency helpers                                                   #
# ------------------------------------------------------------------ #

def check_cifs_utils() -> bool:
    """Return True when mount.cifs is available on PATH."""
    return shutil.which("mount.cifs") is not None


def install_hint() -> Optional[str]:
    """Return the install command for cifs-utils based on the detected package manager."""
    candidates = [
        ("apt-get", "sudo apt-get install -y cifs-utils"),
        ("dnf",     "sudo dnf install -y cifs-utils"),
        ("pacman",  "sudo pacman -S --noconfirm cifs-utils"),
        ("zypper",  "sudo zypper install -y cifs-utils"),
        ("emerge",  "sudo emerge net-fs/cifs-utils"),
    ]
    for binary, cmd in candidates:
        if shutil.which(binary):
            return cmd
    return None


# ------------------------------------------------------------------ #
# Mount state                                                          #
# ------------------------------------------------------------------ #

def is_mounted(mount_point: str) -> bool:
    result = subprocess.run(
        ["mountpoint", "-q", mount_point], capture_output=True
    )
    return result.returncode == 0


# ------------------------------------------------------------------ #
# Ownership helpers                                                    #
# ------------------------------------------------------------------ #

def _invoking_uid() -> int:
    """UID of the user who invoked sudo (falls back to current UID)."""
    val = os.environ.get("SUDO_UID")
    return int(val) if val else os.getuid()


def _invoking_gid() -> int:
    """GID of the user who invoked sudo (falls back to current GID)."""
    val = os.environ.get("SUDO_GID")
    return int(val) if val else os.getgid()


# ------------------------------------------------------------------ #
# Connection test                                                      #
# ------------------------------------------------------------------ #

def test_connection(
    host: str,
    share: str,
    username: str,
    password: str,
    domain: str = "",
    smb_version: str = "",
    timeout: int = 15,
) -> Tuple[bool, str]:
    """Attempt a temporary mount to verify credentials and reachability.

    The mount is torn down immediately regardless of success or failure.
    Returns (success, error_message).
    """
    with tempfile.TemporaryDirectory(prefix="smbmount_test_") as tmp:
        options = f"username={username},password={password}"
        if domain:
            options += f",domain={domain}"
        if smb_version:
            options += f",vers={smb_version}"

        cmd = [
            "mount", "-t", "cifs",
            f"//{host}/{share}", tmp,
            "-o", options,
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return False, f"Connection timed out after {timeout}s"

        if result.returncode == 0:
            subprocess.run(["umount", tmp], capture_output=True)
            return True, ""

        # Tidy up the error message from mount.cifs
        err = result.stderr.strip() or result.stdout.strip() or "Unknown error"
        return False, err


# ------------------------------------------------------------------ #
# Mount / unmount                                                      #
# ------------------------------------------------------------------ #

def mount_by_fstab(mount_point: str) -> Tuple[bool, str]:
    """Mount using the fstab entry (share must already be in /etc/fstab)."""
    result = subprocess.run(
        ["mount", mount_point], capture_output=True, text=True
    )
    return result.returncode == 0, (result.stderr.strip() or result.stdout.strip())


def unmount_share(mount_point: str) -> Tuple[bool, str]:
    result = subprocess.run(
        ["umount", mount_point], capture_output=True, text=True
    )
    return result.returncode == 0, (result.stderr.strip() or result.stdout.strip())


# ------------------------------------------------------------------ #
# High-level operations                                                #
# ------------------------------------------------------------------ #

class SMBMounter:
    def __init__(self, fstab_path=None):
        self.fstab = FstabManager() if fstab_path is None else FstabManager(fstab_path)

    def add_share(
        self,
        host: str,
        share: str,
        mount_point: str,
        username: str,
        password: str,
        domain: str = "",
        read_only: bool = False,
        smb_version: str = "",
        mount_now: bool = True,
    ) -> Tuple[bool, str]:
        """Configure a new SMB share and optionally mount it now.

        Steps:
          1. Validate no duplicate device/mount point in fstab
          2. Create the mount point directory
          3. Write credentials to /etc/samba/credentials/ (mode 600)
          4. Append fstab entry referencing the credential file
          5. Optionally run `mount <mount_point>`
        """
        device = f"//{host}/{share}"

        if self.fstab.device_exists(device):
            return False, f"{device} is already in /etc/fstab."
        if self.fstab.mount_point_exists(mount_point):
            return False, f"Mount point {mount_point} is already used in /etc/fstab."

        # Create mount directory
        Path(mount_point).mkdir(parents=True, exist_ok=True)

        # Save credentials securely
        cred_file = save_credentials(host, share, username, password, domain)

        # Build fstab options
        uid = _invoking_uid()
        gid = _invoking_gid()
        option_parts = [
            f"credentials={cred_file}",
            f"uid={uid}",
            f"gid={gid}",
            "iocharset=utf8",
            "_netdev",   # wait for network before mounting
            "nofail",    # don't block boot if share is unreachable
        ]
        if read_only:
            option_parts.append("ro")
        if smb_version:
            option_parts.append(f"vers={smb_version}")

        entry = FstabEntry(
            device=device,
            mount_point=mount_point,
            fs_type="cifs",
            options=",".join(option_parts),
        )

        backup = self.fstab.add_entry(entry)

        if mount_now:
            ok, err = mount_by_fstab(mount_point)
            if not ok:
                return (
                    False,
                    f"Added to /etc/fstab (backup: {backup}) but mount failed: {err}",
                )

        return True, f"Share {device} → {mount_point} configured successfully."

    def remove_share(self, mount_point: str) -> Tuple[bool, str]:
        """Unmount (if active) and remove the fstab entry + credentials."""
        # Find the entry so we can clean up credentials
        entries = {e.mount_point: e for e in self.fstab.get_smb_entries()}
        entry = entries.get(mount_point)

        if is_mounted(mount_point):
            ok, err = unmount_share(mount_point)
            if not ok:
                return False, f"Could not unmount {mount_point}: {err}"

        removed = self.fstab.remove_entry(mount_point)
        if not removed:
            return False, f"No fstab entry found for {mount_point}."

        # Best-effort credential cleanup
        if entry:
            remove_credentials(entry.host, entry.share_name)

        return True, f"Removed {mount_point} from /etc/fstab."
