"""Read, write, and manage /etc/fstab entries for CIFS/SMB shares.

A timestamped backup of /etc/fstab is created before every write so changes
are always recoverable.
"""

import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from .credentials import CREDENTIALS_DIR

FSTAB_PATH = Path("/etc/fstab")

# Marker written above the first SMB entry we add so the block is easy to find.
SECTION_HEADER = "# SMB/CIFS shares — managed by smbmount"
AUTOMOUNT_OPTION = "x-systemd.automount"

_FSTAB_ESCAPE = {
    "\\": r"\134",
    " ": r"\040",
    "\t": r"\011",
    "\n": r"\012",
}
_FSTAB_UNESCAPE = {value[1:]: key for key, value in _FSTAB_ESCAPE.items()}


def escape_fstab_field(value: str) -> str:
    """Escape a device or mount-point field for safe fstab serialization."""
    return "".join(_FSTAB_ESCAPE.get(char, char) for char in value)


def unescape_fstab_field(value: str) -> str:
    """Decode the standard octal escapes used in fstab path fields."""
    return re.sub(
        r"\\(040|011|012|134)",
        lambda match: _FSTAB_UNESCAPE[match.group(1)],
        value,
    )


def _optional_int(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        return 0


@dataclass
class FstabEntry:
    device: str       # e.g.  //192.168.1.10/Documents
    mount_point: str  # e.g.  /mnt/documents
    fs_type: str      # always "cifs" for SMB
    options: str      # comma-separated mount options
    dump: int = 0
    pass_num: int = 0

    # ------------------------------------------------------------------ #
    # Parsing                                                              #
    # ------------------------------------------------------------------ #

    @classmethod
    def from_line(cls, line: str) -> Optional["FstabEntry"]:
        line = line.strip()
        if not line or line.startswith("#"):
            return None
        parts = line.split()
        if len(parts) < 4:
            return None
        return cls(
            device=unescape_fstab_field(parts[0]),
            mount_point=unescape_fstab_field(parts[1]),
            fs_type=parts[2],
            options=parts[3],
            dump=_optional_int(parts[4]) if len(parts) > 4 else 0,
            pass_num=_optional_int(parts[5]) if len(parts) > 5 else 0,
        )

    def to_line(self) -> str:
        return (
            f"{escape_fstab_field(self.device)}\t"
            f"{escape_fstab_field(self.mount_point)}\t"
            f"{self.fs_type}\t"
            f"{self.options}\t"
            f"{self.dump}\t"
            f"{self.pass_num}"
        )

    # ------------------------------------------------------------------ #
    # Convenience properties                                               #
    # ------------------------------------------------------------------ #

    @property
    def host(self) -> str:
        m = re.match(r"//([^/]+)/", self.device)
        return m.group(1) if m else self.device

    @property
    def share_name(self) -> str:
        m = re.match(r"//[^/]+/(.+)", self.device)
        return m.group(1) if m else ""

    @property
    def credential_file(self) -> Optional[Path]:
        for option in self.options.split(","):
            key, separator, value = option.partition("=")
            if separator and key == "credentials":
                return Path(value)
        return None


class FstabManager:
    def __init__(self, path: Path = FSTAB_PATH):
        self.path = path

    # ------------------------------------------------------------------ #
    # Backup                                                               #
    # ------------------------------------------------------------------ #

    def backup(self) -> Path:
        """Copy /etc/fstab to /etc/fstab.backup.<timestamp>."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        dst = self.path.parent / f"fstab.backup.{ts}"
        counter = 1
        while dst.exists():
            dst = self.path.parent / f"fstab.backup.{ts}_{counter}"
            counter += 1
        shutil.copy2(self.path, dst)
        return dst

    def _atomic_write(self, contents: str) -> None:
        """Replace fstab atomically while preserving its permission mode."""
        mode = stat.S_IMODE(self.path.stat().st_mode) if self.path.exists() else 0o644
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{self.path.name}.", dir=self.path.parent
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(contents)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp_path, mode)
            os.replace(tmp_path, self.path)
            directory_fd = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    # ------------------------------------------------------------------ #
    # Read                                                                 #
    # ------------------------------------------------------------------ #

    def _lines(self) -> List[str]:
        if not self.path.exists():
            return []
        return self.path.read_text(encoding="utf-8").splitlines(keepends=True)

    def get_smb_entries(self) -> List[FstabEntry]:
        entries = []
        for line in self._lines():
            entry = FstabEntry.from_line(line)
            if entry and entry.fs_type == "cifs":
                entries.append(entry)
        return entries

    def get_managed_entries(self) -> List[FstabEntry]:
        """Return only CIFS entries whose credential files SMBMount owns."""
        return [
            entry
            for entry in self.get_smb_entries()
            if self.is_managed_entry(entry)
        ]

    def device_exists(self, device: str) -> bool:
        return any(e.device == device for e in self.get_smb_entries())

    def mount_point_exists(self, mount_point: str) -> bool:
        return any(e.mount_point == mount_point for e in self.get_smb_entries())

    @staticmethod
    def is_managed_entry(entry: FstabEntry) -> bool:
        """Return whether an entry uses smbmount's credentials directory."""
        credential_file = entry.credential_file
        return credential_file is not None and credential_file.parent == CREDENTIALS_DIR

    def get_managed_entries_missing_option(self, option: str) -> List[FstabEntry]:
        """Return app-managed CIFS entries that do not contain *option*."""
        return [
            entry
            for entry in self.get_smb_entries()
            if self.is_managed_entry(entry)
            and option not in entry.options.split(",")
        ]

    # ------------------------------------------------------------------ #
    # Write                                                                #
    # ------------------------------------------------------------------ #

    def add_entry(self, entry: FstabEntry) -> Path:
        """Append entry to fstab (after backing up). Returns the backup path."""
        backup = self.backup()
        lines = self._lines()

        # Ensure file ends with a newline
        if lines and not lines[-1].endswith("\n"):
            lines.append("\n")

        # Add section header the first time we write an SMB entry
        if not self.get_smb_entries():
            lines.append(f"\n{SECTION_HEADER}\n")

        lines.append(f"{entry.to_line()}\n")
        self._atomic_write("".join(lines))
        return backup

    def remove_entry(self, mount_point: str, managed_only: bool = True) -> bool:
        """Remove a matching entry, refusing non-managed CIFS entries by default."""
        lines = self._lines()
        new_lines: List[str] = []
        removed = False

        for line in lines:
            entry = FstabEntry.from_line(line)
            if (
                entry
                and entry.fs_type == "cifs"
                and entry.mount_point == mount_point
                and (not managed_only or self.is_managed_entry(entry))
            ):
                removed = True
                continue
            new_lines.append(line)

        if removed:
            self.backup()
            self._atomic_write("".join(new_lines))

        return removed

    def add_option_to_managed_entries(
        self, option: str
    ) -> Tuple[int, Optional[Path]]:
        """Add *option* to every app-managed CIFS entry that is missing it.

        Unrelated lines are preserved byte-for-byte. All matching entries are
        changed in a single write and share one pre-change backup.
        """
        lines = self._lines()
        new_lines: List[str] = []
        changed = 0
        pattern = re.compile(r"^(\s*\S+\s+\S+\s+cifs\s+)(\S+)(.*)$")

        for line in lines:
            line_body = line.rstrip("\r\n")
            line_ending = line[len(line_body):]
            match = pattern.match(line_body)
            if not match:
                new_lines.append(line)
                continue

            entry = FstabEntry.from_line(line)
            if (
                entry is None
                or not self.is_managed_entry(entry)
                or option in entry.options.split(",")
            ):
                new_lines.append(line)
                continue

            updated_options = f"{entry.options},{option}"
            new_lines.append(
                f"{match.group(1)}{updated_options}{match.group(3)}{line_ending}"
            )
            changed += 1

        if not changed:
            return 0, None

        backup = self.backup()
        self._atomic_write("".join(new_lines))
        return changed, backup
