import unittest

from smbmount.core.validation import (
    validate_credential,
    validate_host,
    validate_mount_point,
    validate_share,
    validate_smb_version,
)


class ValidationTests(unittest.TestCase):
    def test_valid_values_are_normalized(self):
        self.assertEqual("server", validate_host(" server "))
        self.assertEqual("My Share", validate_share(" My Share "))
        self.assertEqual("/mnt/My Share", validate_mount_point(" /mnt/My Share "))
        self.assertEqual("pass,word", validate_credential("Password", "pass,word"))
        self.assertEqual("3.1.1", validate_smb_version("3.1.1"))

    def test_invalid_boundary_values_are_rejected(self):
        for validator, value in (
            (validate_host, "bad host"),
            (validate_share, "nested/share"),
            (validate_mount_point, "relative/path"),
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validator(value)

        with self.assertRaises(ValueError):
            validate_credential("Username", "bad\tname")
        with self.assertRaises(ValueError):
            validate_smb_version("9.9")
