import json
import os
import tempfile
import unittest
from unittest.mock import patch

from core.library import Library


class BundledVoiceTests(unittest.TestCase):
    def test_load_adds_bundled_chrvoice_without_duplicates(self):
        with tempfile.TemporaryDirectory() as temp:
            library_file = os.path.join(temp, "library.json")
            portrait_file = os.path.join(temp, "portraits.json")
            user_voice = os.path.join(temp, "user.chrvoice")
            bundled_voice = os.path.join(temp, "bundled.chrvoice")
            with open(user_voice, "wb") as f:
                f.write(b"")
            with open(bundled_voice, "wb") as f:
                f.write(b"")
            with open(library_file, "w", encoding="utf-8") as f:
                json.dump([user_voice, bundled_voice], f)

            with patch("core.library.LIB_FILE", library_file), \
                    patch("core.library.OLD_LIB_FILE", os.path.join(temp, "missing.json")), \
                    patch("core.library.PORTRAITS_FILE", portrait_file), \
                    patch("core.library.bundled_voice_paths", return_value=[bundled_voice]):
                library = Library()

            self.assertEqual(library.paths, [user_voice, bundled_voice])


if __name__ == "__main__":
    unittest.main()
