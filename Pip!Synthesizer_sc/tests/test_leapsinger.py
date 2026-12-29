import json
import os
import tempfile
import unittest

import numpy as np

from core.leapsinger import LeapSingerBank, is_leapsinger, plan_phrases, read_meta
from core.library import Library
from core.project import Note
from core.voicebank import find_dir_image


class LeapSingerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "leapsinger"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "dsvocoder"), exist_ok=True)

        with open(os.path.join(self.root, "character.txt"), "w", encoding="utf-8") as f:
            f.write("name=Test Leap\nauthor=Tester\n")
        with open(os.path.join(self.root, "character.yaml"), "w", encoding="utf-8") as f:
            f.write("singer_type: leapsinger\nimage: avatar.png\n")
        with open(os.path.join(self.root, "avatar.png"), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\nFAKEPNG")
        with open(os.path.join(self.root, "leapsinger.yaml"), "w", encoding="utf-8") as f:
            f.write(
                "acoustic: leapsinger/acoustic.onnx\n"
                "phonemes: leapsinger/phonemes.json\n"
                "speaker_json: leapsinger/speakers.json\n"
                "speaker_id: '1'\n"
                "vocoder: dsvocoder\n"
                "sample_rate: 44100\n"
                "hop_size: 256\n"
                "dictionary: dsdict.yaml\n"
                "consonant_durations:\n  s: 95\n  k: 80\n  r: 35\n"
                "lead_consonant_durations:\n  s: 190\n"
                "prev_vowel_keep_ms: 40.0\n"
                "max_prev_share: 0.6\n"
            )
        with open(os.path.join(self.root, "dsdict.yaml"), "w", encoding="utf-8") as f:
            f.write(
                "entries:\n"
                "- grapheme: sa\n  phonemes: [s, a]\n"
                "- grapheme: ku\n  phonemes: [k, u]\n"
                "- grapheme: ra\n  phonemes: [r, a]\n"
            )
        with open(os.path.join(self.root, "leapsinger", "phonemes.json"), "w", encoding="utf-8") as f:
            json.dump({"pau": 0, "a": 1, "i": 2, "u": 3, "e": 4, "o": 5, "N": 6, "s": 7, "k": 8, "r": 9}, f)
        with open(os.path.join(self.root, "leapsinger", "speakers.json"), "w", encoding="utf-8") as f:
            json.dump({"speakers": {"0": [0.1, 0.2], "1": [0.5, 0.6]}}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def test_detection_meta_and_yaml_image(self):
        self.assertTrue(is_leapsinger(self.root))
        m = read_meta(self.root)
        self.assertEqual(m["name"], "Test Leap")
        self.assertEqual(m["author"], "Tester")
        img = find_dir_image(self.root)
        self.assertIsNotNone(img)
        self.assertTrue(img.startswith(b"\x89PNG"))

        lib = Library()
        info = lib.info(self.root)
        self.assertTrue(info.get("leapsinger"))
        self.assertEqual(info["name"], "Test Leap")

    def test_phonemize_and_ust_cleaning(self):
        bank = LeapSingerBank(self.root)
        self.assertEqual(bank.phonemize("さ"), (["s", "a"], False))
        self.assertEqual(bank.phonemize("く2"), (["k", "u"], False))
        self.assertEqual(bank.phonemize("a さ_C3"), (["s", "a"], False))
        self.assertEqual(bank.phonemize("?e R_G3"), ([], True))
        self.assertEqual(bank.phonemize("ー", prev_phs=["r", "a"]), (["a"], False))
        self.assertEqual(bank.phonemize("ん"), (["N"], False))

    def test_speaker_selection(self):
        bank = LeapSingerBank(self.root)
        np.testing.assert_allclose(bank.speaker_vector(""), np.array([0.5, 0.6], dtype=np.float32))
        np.testing.assert_allclose(bank.speaker_vector("0"), np.array([0.1, 0.2], dtype=np.float32))

    def test_timing_vowel_on_beat_and_prev_limit(self):
        bank = LeapSingerBank(self.root)
        # 120 BPM => 0.5 s per beat; short 0.1 s note (0.2 beats) followed by 'ku' (k = 80 ms)
        # max_prev_share=0.6 -> 60 ms, prev_vowel_keep_ms=40 -> 60 ms => k should be <= 60 ms
        notes = [
            Note(start=1.0, length=0.2, pitch=60, lyric="さ"),
            Note(start=1.2, length=1.0, pitch=62, lyric="く"),
        ]
        plans, missing = plan_phrases(bank, notes, 120.0, {"ls_speaker": ""})
        self.assertEqual(missing, set())
        self.assertEqual(len(plans), 1)
        p = plans[0]
        # tokens: pau, s, a, k, u, pau
        self.assertEqual(list(p["toks"]), [0, 7, 1, 8, 3, 0])
        ft_ms = 1000.0 * bank.hop / bank.sr
        k_ms = int(p["durs"][3]) * ft_ms
        a_ms = int(p["durs"][2]) * ft_ms
        self.assertLessEqual(k_ms, 66.0)
        self.assertGreaterEqual(a_ms, 34.0)


if __name__ == "__main__":
    unittest.main()
