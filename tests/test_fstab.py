import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from smbmount.core.fstab import AUTOMOUNT_OPTION, FstabEntry, FstabManager


class FstabManagerAutomountTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.fstab_path = Path(self.temp_dir.name) / "fstab"

    def _manager_with(self, content: str) -> FstabManager:
        self.fstab_path.write_text(content)
        return FstabManager(self.fstab_path)

    def test_detects_only_managed_entries_missing_automount(self):
        manager = self._manager_with(
            "//managed/one /mnt/one cifs "
            "credentials=/etc/samba/credentials/managed_one,_netdev,nofail 0 0\n"
            "//managed/two /mnt/two cifs "
            "credentials=/etc/samba/credentials/managed_two,_netdev,nofail,"
            "x-systemd.automount 0 0\n"
            "//external/share /mnt/external cifs credentials=/root/external 0 0\n"
            "/dev/sda1 /data ext4 defaults 0 2\n"
        )

        entries = manager.get_managed_entries_missing_option(AUTOMOUNT_OPTION)

        self.assertEqual(["/mnt/one"], [entry.mount_point for entry in entries])

    def test_repairs_managed_entries_and_preserves_unrelated_lines(self):
        original_external = (
            "//external/share    /mnt/external    cifs    "
            "credentials=/root/external,nofail    0 0\n"
        )
        manager = self._manager_with(
            "# administrator comment\n"
            "//managed/one\t/mnt/one\tcifs\t"
            "credentials=/etc/samba/credentials/managed_one,_netdev,nofail\t0\t0\n"
            + original_external
        )

        changed, backup = manager.add_option_to_managed_entries(AUTOMOUNT_OPTION)

        self.assertEqual(1, changed)
        self.assertIsNotNone(backup)
        self.assertEqual(
            "# administrator comment\n"
            "//managed/one\t/mnt/one\tcifs\t"
            "credentials=/etc/samba/credentials/managed_one,_netdev,nofail,"
            "x-systemd.automount\t0\t0\n"
            + original_external,
            self.fstab_path.read_text(),
        )
        self.assertEqual(
            "# administrator comment\n"
            "//managed/one\t/mnt/one\tcifs\t"
            "credentials=/etc/samba/credentials/managed_one,_netdev,nofail\t0\t0\n"
            + original_external,
            backup.read_text(),
        )

    def test_repair_is_idempotent(self):
        manager = self._manager_with(
            "//managed/one /mnt/one cifs "
            "credentials=/etc/samba/credentials/managed_one,_netdev,nofail,"
            "x-systemd.automount 0 0\n"
        )

        changed, backup = manager.add_option_to_managed_entries(AUTOMOUNT_OPTION)

        self.assertEqual(0, changed)
        self.assertIsNone(backup)

    def test_round_trip_escapes_fields_and_tolerates_malformed_numbers(self):
        entry = FstabEntry.from_line(
            r"//server/My\040Share /mnt/My\040Files cifs defaults invalid nope"
        )

        self.assertIsNotNone(entry)
        self.assertEqual("//server/My Share", entry.device)
        self.assertEqual("/mnt/My Files", entry.mount_point)
        self.assertEqual(0, entry.dump)
        self.assertEqual(0, entry.pass_num)
        self.assertIn(r"//server/My\040Share", entry.to_line())
        self.assertIn(r"/mnt/My\040Files", entry.to_line())

    def test_unmanaged_entry_cannot_be_removed(self):
        original = (
            "//external/share /mnt/external cifs "
            "credentials=/root/external,nofail 0 0\n"
        )
        manager = self._manager_with(original)

        self.assertFalse(manager.remove_entry("/mnt/external"))
        self.assertEqual(original, self.fstab_path.read_text())

    @patch("smbmount.core.fstab.datetime")
    def test_backup_names_do_not_collide(self, mocked_datetime):
        manager = self._manager_with("# original\n")
        mocked_datetime.now.return_value.strftime.return_value = "fixed"

        first = manager.backup()
        second = manager.backup()

        self.assertNotEqual(first, second)
        self.assertEqual("# original\n", first.read_text())
        self.assertEqual("# original\n", second.read_text())

    def test_atomic_write_preserves_mode(self):
        manager = self._manager_with(
            "//managed/one /mnt/one cifs "
            "credentials=/etc/samba/credentials/managed_one,_netdev,nofail 0 0\n"
        )
        self.fstab_path.chmod(0o640)

        manager.add_option_to_managed_entries(AUTOMOUNT_OPTION)

        self.assertEqual(0o640, self.fstab_path.stat().st_mode & 0o777)


if __name__ == "__main__":
    unittest.main()
