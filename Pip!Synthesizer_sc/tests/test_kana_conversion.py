import unittest

from core.phonemizers import kana_to_romaji, romaji_to_hiragana


class KanaConversionTests(unittest.TestCase):
    def test_romaji_to_hiragana(self):
        self.assertEqual(romaji_to_hiragana("konnichiwa"), "こんにちわ")
        self.assertEqual(romaji_to_hiragana("kyou"), "きょう")
        self.assertEqual(romaji_to_hiragana("kakko"), "かっこ")

    def test_hiragana_to_romaji(self):
        self.assertEqual(kana_to_romaji("こんにちは"), "konnichiha")
        self.assertEqual(kana_to_romaji("きょう"), "kyou")

    def test_katakana_to_romaji(self):
        self.assertEqual(kana_to_romaji("コンニチハ"), "konnichiha")


if __name__ == "__main__":
    unittest.main()
