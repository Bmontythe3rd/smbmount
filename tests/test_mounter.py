import tempfile
import unittest
import subprocess
from pathlib import Path
from unittest.mock import patch

from smbmount.core.fstab import AUTOMOUNT_OPTION
from smbmount.core.mounter import SMBMounter, test_connection as check_connection


class SMBMounterAutomountTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.fstab_path = Path(self.temp_dir.name) / "fstab"
        self.fstab_path.write_text("# test fstab\n")

    @patch("smbmount.core.mounter.save_credentials")
    def test_new_share_includes_automount(self, save_credentials):
        save_credentials.return_value = Path(
            "/etc/samba/credentials/server_share"
        )
        mounter = SMBMounter(self.fstab_path)

        ok, _ = mounter.add_share(
            host="server",
            share="share",
            mount_point=str(Path(self.temp_dir.name) / "mount"),
            username="user",
            password="secret",
            mount_now=False,
        )

        self.assertTrue(ok)
        entry = mounter.fstab.get_smb_entries()[0]
        self.assertIn(AUTOMOUNT_OPTION, entry.options.split(","))
        self.assertEqual(1, entry.options.split(",").count(AUTOMOUNT_OPTION))

    @patch("smbmount.core.mounter.reload_systemd_manager")
    def test_legacy_repair_reloads_systemd(self, reload_systemd):
        self.fstab_path.write_text(
            "//server/share /mnt/share cifs "
            "credentials=/etc/samba/credentials/server_share,_netdev,nofail 0 0\n"
        )
        reload_systemd.return_value = (True, "")
        mounter = SMBMounter(self.fstab_path)

        ok, message = mounter.repair_boot_persistence()

        self.assertTrue(ok)
        self.assertIn("Enabled boot persistence for 1 share(s)", message)
        reload_systemd.assert_called_once_with()

    @patch("smbmount.core.mounter.reload_systemd_manager")
    def test_reload_failure_reports_persisted_update(self, reload_systemd):
        self.fstab_path.write_text(
            "//server/share /mnt/share cifs "
            "credentials=/etc/samba/credentials/server_share,_netdev,nofail 0 0\n"
        )
        reload_systemd.return_value = (False, "not running")
        mounter = SMBMounter(self.fstab_path)

        ok, message = mounter.repair_boot_persistence()

        self.assertFalse(ok)
        self.assertIn("Updated 1 share(s) in /etc/fstab", message)
        self.assertIn("systemd reload failed: not running", message)
        self.assertIn(AUTOMOUNT_OPTION, self.fstab_path.read_text())

    @patch("smbmount.core.mounter.remove_credentials_file")
    @patch("smbmount.core.mounter.mount_by_fstab", return_value=(False, "offline"))
    @patch("smbmount.core.mounter.save_credentials")
    def test_mount_failure_rolls_back_all_created_state(
        self, save_credentials, mount_by_fstab, remove_credentials
    ):
        credential_file = Path("/etc/samba/credentials/server_share-test")
        save_credentials.return_value = credential_file
        mount_point = Path(self.temp_dir.name) / "new-mount"
        mounter = SMBMounter(self.fstab_path)

        ok, message = mounter.add_share(
            "server", "share", str(mount_point), "user", "password"
        )

        self.assertFalse(ok)
        self.assertIn("rolled back", message)
        self.assertEqual([], mounter.fstab.get_smb_entries())
        remove_credentials.assert_called_once_with(credential_file)
        self.assertFalse(mount_point.exists())

    def test_connection_uses_private_credential_file(self):
        calls = []
        credential_path = None

        def fake_run(command, **kwargs):
            nonlocal credential_path
            calls.append(command)
            if command[0] == "mount":
                options = command[command.index("-o") + 1]
                credential_path = Path(options.split(",", 1)[0].split("=", 1)[1])
                self.assertEqual(0o600, credential_path.stat().st_mode & 0o777)
                contents = credential_path.read_text()
                self.assertIn("password=pass,word\n", contents)
                self.assertNotIn("pass,word", " ".join(command))
                self.assertNotIn("username=user", " ".join(command))
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch("smbmount.core.mounter.subprocess.run", side_effect=fake_run):
            ok, error = check_connection(
                "server", "share", "user", "pass,word", domain="WORKGROUP"
            )

        self.assertTrue(ok, error)
        self.assertEqual("mount", calls[0][0])
        self.assertEqual("umount", calls[1][0])
        self.assertIsNotNone(credential_path)
        self.assertFalse(credential_path.exists())

    def test_validation_happens_before_filesystem_changes(self):
        mounter = SMBMounter(self.fstab_path)

        ok, message = mounter.add_share(
            "bad\nhost", "share", "/mnt/share", "user", "password"
        )

        self.assertFalse(ok)
        self.assertIn("control characters", message)
        self.assertEqual([], mounter.fstab.get_smb_entries())

    @patch("smbmount.core.mounter.is_mounted")
    def test_remove_refuses_to_unmount_unmanaged_entry(self, is_mounted):
        self.fstab_path.write_text(
            "//external/share /mnt/external cifs "
            "credentials=/root/external,nofail 0 0\n"
        )
        mounter = SMBMounter(self.fstab_path)

        ok, message = mounter.remove_share("/mnt/external")

        self.assertFalse(ok)
        self.assertIn("No SMBMount-managed", message)
        is_mounted.assert_not_called()
        self.assertIn("//external/share", self.fstab_path.read_text())


if __name__ == "__main__":
    unittest.main()
