import importlib.util
import os
import tempfile
import unittest

import numpy as np
import yaml

from core.nnsvs_bank import NNSVSBank, is_nnsvs, read_meta


class _InputScaler:
    min_ = np.array([-1.0, -2.0])
    scale_ = np.array([0.5, 0.25])


class _OutputScaler:
    mean_ = np.array([1.0, 2.0])
    var_ = np.array([4.0, 9.0])
    scale_ = np.array([2.0, 3.0])


@unittest.skipUnless(importlib.util.find_spec("joblib"), "joblib is an optional NNSVS dependency")
class EnunuBankTests(unittest.TestCase):
    def setUp(self):
        import joblib

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = self.temp.name
        os.makedirs(os.path.join(self.root, "models", "timelag"))
        os.makedirs(os.path.join(self.root, "models", "duration"))
        os.makedirs(os.path.join(self.root, "models", "acoustic"))
        os.makedirs(os.path.join(self.root, "stats"))
        os.makedirs(os.path.join(self.root, "hed"))
        with open(os.path.join(self.root, "hed", "questions.hed"), "w", encoding="utf-8") as f:
            f.write("")
        with open(os.path.join(self.root, "kana.table"), "w", encoding="utf-8") as f:
            f.write("あ a\n")
        with open(os.path.join(self.root, "character.yaml"), "w", encoding="utf-8") as f:
            yaml.safe_dump({"name": "Voice name"}, f)
        for kind in ("timelag", "duration", "acoustic"):
            model_dir = os.path.join(self.root, "models", kind)
            with open(os.path.join(model_dir, "model.yaml"), "w", encoding="utf-8") as f:
                yaml.safe_dump({"netG": {"_target_": "nnsvs.model.MDN"}}, f)
            with open(os.path.join(model_dir, "latest.pth"), "wb") as f:
                f.write(b"checkpoint")
            joblib.dump(_InputScaler(), os.path.join(self.root, "stats", f"in_{kind}_scaler.joblib"))
            joblib.dump(_OutputScaler(), os.path.join(self.root, "stats", f"out_{kind}_scaler.joblib"))
        config = {
            "model_dir": "models",
            "stats_dir": "stats",
            "question_path": "hed/questions.hed",
            "table_path": "kana.table",
            "sample_rate": 48000,
            "timelag": {"allowed_range": [-20, 19], "allowed_range_rest": [-40, 39]},
        }
        with open(os.path.join(self.root, "enuconfig.yaml"), "w", encoding="utf-8") as f:
            yaml.safe_dump(config, f)

    def test_detects_native_enunu_layout(self):
        self.assertTrue(is_nnsvs(self.root))

    def test_reads_voice_name_from_character_yaml(self):
        self.assertEqual(read_meta(self.root)["name"], "Voice name")

    def test_adapts_models_and_scalers_without_changing_voicebank(self):
        bank = NNSVSBank(self.root)
        self.addCleanup(bank._adapter_tmp.cleanup)
        model_dir = bank.model_dir
        self.assertTrue(os.path.isfile(os.path.join(model_dir, "qst.hed")))
        self.assertTrue(os.path.isfile(os.path.join(model_dir, "timelag_model.pth")))
        self.assertTrue(os.path.isfile(os.path.join(model_dir, "duration_model.pth")))
        self.assertTrue(os.path.isfile(os.path.join(model_dir, "acoustic_model.pth")))
        np.testing.assert_array_equal(
            np.load(os.path.join(model_dir, "in_timelag_scaler_min.npy")),
            _InputScaler.min_,
        )
        np.testing.assert_array_equal(
            np.load(os.path.join(model_dir, "out_acoustic_scaler_mean.npy")),
            _OutputScaler.mean_,
        )
        self.assertTrue(bank.table.endswith("kana.table"))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "models", "acoustic", "latest.pth")))

    def test_legacy_layout_takes_precedence_over_enuconfig(self):
        with tempfile.TemporaryDirectory() as root:
            for name in ("qst.hed", "timelag_model.pth"):
                with open(os.path.join(root, name), "wb") as f:
                    f.write(b"")
            with open(os.path.join(root, "enuconfig.yaml"), "w", encoding="utf-8") as f:
                yaml.safe_dump({"sample_rate": 48000}, f)

            self.assertTrue(is_nnsvs(root))
            bank = NNSVSBank(root)
            self.assertEqual(bank.model_dir, root)
            self.assertIsNone(bank._adapter_tmp)


if __name__ == "__main__":
    unittest.main()
