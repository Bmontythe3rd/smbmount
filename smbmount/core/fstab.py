"""Read, write, and manage /etc/fstab entries for CIFS/SMB shares.

A timestamped backup of /etc/fstab is created before every write so changes
are always recoverable.
"""

import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional

FSTAB_PATH = Path("/etc/fstab")

# Marker written above the first SMB entry we add so the block is easy to find.
SECTION_HEADER = "# SMB/CIFS shares — managed by smbmount"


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
            device=parts[0],
            mount_point=parts[1],
            fs_type=parts[2],
            options=parts[3],
            dump=int(parts[4]) if len(parts) > 4 else 0,
            pass_num=int(parts[5]) if len(parts) > 5 else 0,
        )

    def to_line(self) -> str:
        return (
            f"{self.device}\t"
            f"{self.mount_point}\t"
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


class FstabManager:
    def __init__(self, path: Path = FSTAB_PATH):
        self.path = path

    # ------------------------------------------------------------------ #
    # Backup                                                               #
    # ------------------------------------------------------------------ #

    def backup(self) -> Path:
        """Copy /etc/fstab to /etc/fstab.backup.<timestamp>."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = self.path.parent / f"fstab.backup.{ts}"
        shutil.copy2(self.path, dst)
        return dst

    # ------------------------------------------------------------------ #
    # Read                                                                 #
    # ------------------------------------------------------------------ #

    def _lines(self) -> List[str]:
        if not self.path.exists():
            return []
        return self.path.read_text().splitlines(keepends=True)

    def get_smb_entries(self) -> List[FstabEntry]:
        entries = []
        for line in self._lines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            parts = stripped.split()
            if len(parts) >= 3 and parts[2] == "cifs":
                entry = FstabEntry.from_line(stripped)
                if entry:
                    entries.append(entry)
        return entries

    def device_exists(self, device: str) -> bool:
        return any(e.device == device for e in self.get_smb_entries())

    def mount_point_exists(self, mount_point: str) -> bool:
        return any(e.mount_point == mount_point for e in self.get_smb_entries())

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
        self.path.write_text("".join(lines))
        return backup

    def remove_entry(self, mount_point: str) -> bool:
        """Remove the fstab line whose mount point matches. Returns True if found."""
        lines = self._lines()
        new_lines: List[str] = []
        removed = False

        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                parts = stripped.split()
                if len(parts) >= 2 and parts[1] == mount_point:
                    removed = True
                    continue
            new_lines.append(line)

        if removed:
            self.backup()
            self.path.write_text("".join(new_lines))

        return removed
