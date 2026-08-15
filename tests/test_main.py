import unittest
from unittest.mock import MagicMock, patch

from smbmount import main


class BootPersistencePromptTests(unittest.TestCase):
    @patch.object(main.display, "warning")
    @patch.object(main.prompts, "confirm", return_value=False)
    def test_declining_repair_leaves_configuration_unchanged(
        self, confirm, warning
    ):
        mounter = MagicMock()
        mounter.fstab.get_managed_entries_missing_option.return_value = [
            object()
        ]

        main._offer_boot_persistence_repair(mounter)

        confirm.assert_called_once()
        warning.assert_called_once()
        mounter.repair_boot_persistence.assert_not_called()


if __name__ == "__main__":
    unittest.main()
