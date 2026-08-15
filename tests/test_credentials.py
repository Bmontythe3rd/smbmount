import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from smbmount.core import credentials


class CredentialTests(unittest.TestCase):
    def test_names_are_collision_resistant_and_filesystem_safe(self):
        first = credentials._safe_name("a_b", "c")
        second = credentials._safe_name("a", "b_c")

        self.assertNotEqual(first, second)
        self.assertNotIn("/", first)
        self.assertEqual(first, credentials._safe_name("a_b", "c"))

    def test_credential_content_allows_commas_but_rejects_controls(self):
        contents = credentials.credential_contents("user", "pass,word", "domain")
        self.assertIn("password=pass,word\n", contents)

        with self.assertRaisesRegex(ValueError, "control characters"):
            credentials.credential_contents("user", "bad\npassword")

    @patch("smbmount.core.credentials.os.chown")
    def test_save_is_atomic_and_mode_600(self, chown):
        with tempfile.TemporaryDirectory() as tmp:
            credential_dir = Path(tmp) / "credentials"
            with patch.object(credentials, "CREDENTIALS_DIR", credential_dir):
                saved = credentials.save_credentials(
                    "server", "share", "user", "secret"
                )

            self.assertEqual(0o600, saved.stat().st_mode & 0o777)
            self.assertEqual("username=user\npassword=secret\n", saved.read_text())
            self.assertEqual([], list(credential_dir.glob(".*")))
            chown.assert_called()

    def test_remove_refuses_unmanaged_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside"
            outside.write_text("keep")

            self.assertFalse(credentials.remove_credentials_file(outside))
            self.assertTrue(outside.exists())
