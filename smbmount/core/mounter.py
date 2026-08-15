"""Core SMB mounting logic.

Handles:
  - Dependency checks (cifs-utils)
  - Temporary test mounts (connection verification)
  - Permanent mounts via fstab
  - Unmounting and cleanup
"""

import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Optional, Tuple

from .credentials import (
    credential_contents,
    remove_credentials_file,
    save_credentials,
)
from .fstab import AUTOMOUNT_OPTION, FstabEntry, FstabManager
from .validation import (
    validate_credential,
    validate_host,
    validate_mount_point,
    validate_share,
    validate_smb_version,
)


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
    try:
        host = validate_host(host)
        share = validate_share(share)
        validate_credential("Username", username)
        validate_credential("Password", password)
        validate_credential("Domain", domain)
        smb_version = validate_smb_version(smb_version)
    except ValueError as exc:
        return False, str(exc)

    with tempfile.TemporaryDirectory(prefix="smbmount_test_") as tmp:
        temp_root = Path(tmp)
        mount_point = temp_root / "mount"
        mount_point.mkdir()
        credential_file = temp_root / "credentials"
        credential_file.write_text(
            credential_contents(username, password, domain), encoding="utf-8"
        )
        credential_file.chmod(stat.S_IRUSR | stat.S_IWUSR)

        options = f"credentials={credential_file}"
        if smb_version:
            options += f",vers={smb_version}"

        cmd = [
            "mount", "-t", "cifs",
            f"//{host}/{share}", str(mount_point),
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
            subprocess.run(
                ["umount", "-l", str(mount_point)], capture_output=True, text=True
            )
            return False, f"Connection timed out after {timeout}s"

        if result.returncode == 0:
            unmount = subprocess.run(
                ["umount", str(mount_point)], capture_output=True, text=True
            )
            if unmount.returncode == 0:
                return True, ""
            subprocess.run(
                ["umount", "-l", str(mount_point)], capture_output=True, text=True
            )
            err = unmount.stderr.strip() or unmount.stdout.strip()
            return False, f"Connection succeeded, but test unmount failed: {err}"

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


def reload_systemd_manager() -> Tuple[bool, str]:
    """Reload systemd units after changing fstab, when systemd is available."""
    if shutil.which("systemctl") is None:
        return True, ""

    result = subprocess.run(
        ["systemctl", "daemon-reload"], capture_output=True, text=True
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
        try:
            host = validate_host(host)
            share = validate_share(share)
            mount_point = validate_mount_point(mount_point)
            validate_credential("Username", username)
            validate_credential("Password", password)
            validate_credential("Domain", domain)
            smb_version = validate_smb_version(smb_version)
        except ValueError as exc:
            return False, str(exc)

        device = f"//{host}/{share}"

        if self.fstab.device_exists(device):
            return False, f"{device} is already in /etc/fstab."
        if self.fstab.mount_point_exists(mount_point):
            return False, f"Mount point {mount_point} is already used in /etc/fstab."

        mount_path = Path(mount_point)
        mount_point_created = not mount_path.exists()
        cred_file: Optional[Path] = None
        fstab_added = False

        try:
            mount_path.mkdir(parents=True, exist_ok=True)
            cred_file = save_credentials(host, share, username, password, domain)

            uid = _invoking_uid()
            gid = _invoking_gid()
            option_parts = [
                f"credentials={cred_file}",
                f"uid={uid}",
                f"gid={gid}",
                "iocharset=utf8",
                "_netdev",   # wait for network before mounting
                "nofail",    # don't block boot if share is unreachable
                AUTOMOUNT_OPTION,  # mount on first access after boot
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

            self.fstab.add_entry(entry)
            fstab_added = True
        except Exception as exc:
            rollback_errors = self._rollback_add(
                mount_point, cred_file, fstab_added, mount_point_created
            )
            detail = (
                f" Configuration rollback warnings: {'; '.join(rollback_errors)}"
                if rollback_errors
                else ""
            )
            return False, f"Could not configure share: {exc}.{detail}"

        if mount_now:
            ok, err = mount_by_fstab(mount_point)
            if not ok:
                rollback_errors = self._rollback_add(
                    mount_point, cred_file, True, mount_point_created
                )
                detail = (
                    f" Rollback warnings: {'; '.join(rollback_errors)}"
                    if rollback_errors
                    else ""
                )
                return (
                    False,
                    f"Mount failed and configuration was rolled back: {err}.{detail}",
                )

        return True, f"Share {device} → {mount_point} configured successfully."

    def _rollback_add(
        self,
        mount_point: str,
        credential_file: Optional[Path],
        fstab_added: bool,
        mount_point_created: bool,
    ) -> list:
        """Best-effort rollback for a partially completed add operation."""
        errors = []
        if fstab_added:
            try:
                if not self.fstab.remove_entry(mount_point):
                    errors.append("fstab entry could not be removed")
            except OSError as exc:
                errors.append(f"fstab entry could not be removed ({exc})")
        if credential_file is not None:
            try:
                remove_credentials_file(credential_file)
            except OSError as exc:
                errors.append(f"credential file could not be removed ({exc})")
        if mount_point_created:
            try:
                Path(mount_point).rmdir()
            except FileNotFoundError:
                pass
            except OSError as exc:
                errors.append(f"mount point could not be removed ({exc})")
        return errors

    def repair_boot_persistence(self) -> Tuple[bool, str]:
        """Enable systemd automount for legacy entries created by smbmount."""
        changed, backup = self.fstab.add_option_to_managed_entries(
            AUTOMOUNT_OPTION
        )
        if not changed:
            return True, "All managed shares already have boot persistence enabled."

        ok, err = reload_systemd_manager()
        if not ok:
            return (
                False,
                f"Updated {changed} share(s) in /etc/fstab (backup: {backup}), "
                f"but systemd reload failed: {err}",
            )

        return (
            True,
            f"Enabled boot persistence for {changed} share(s) "
            f"(backup: {backup}).",
        )

    def remove_share(self, mount_point: str) -> Tuple[bool, str]:
        """Unmount (if active) and remove the fstab entry + credentials."""
        # Find the entry so we can clean up credentials
        entries = {e.mount_point: e for e in self.fstab.get_managed_entries()}
        entry = entries.get(mount_point)

        if entry is None:
            return False, f"No SMBMount-managed fstab entry found for {mount_point}."

        if is_mounted(mount_point):
            ok, err = unmount_share(mount_point)
            if not ok:
                return False, f"Could not unmount {mount_point}: {err}"

        removed = self.fstab.remove_entry(mount_point)
        if not removed:
            return False, f"No fstab entry found for {mount_point}."

        # Best-effort credential cleanup
        if entry.credential_file:
            try:
                remove_credentials_file(entry.credential_file)
            except OSError as exc:
                return (
                    False,
                    f"Removed {mount_point} from /etc/fstab, but could not "
                    f"delete its credential file: {exc}",
                )

        return True, f"Removed {mount_point} from /etc/fstab."
