import unittest

from core.phonemes import convert_vcv_project_to_cv, cv_from_vcv
from core.project import Note, Project, Track


class VcvToCvTests(unittest.TestCase):
    def test_removes_vcv_prefixes(self):
        self.assertEqual(cv_from_vcv("- ka"), "ka")
        self.assertEqual(cv_from_vcv("a ka"), "ka")
        self.assertEqual(cv_from_vcv("k a"), "k a")
        self.assertEqual(cv_from_vcv(""), "")

    def test_converts_project_and_engine(self):
        project = Project()
        project.engine = {"phonemizer": "vcv", "user_dict": "- ka = - ka\nk = k a"}
        project.tracks = [Track(notes=[
            Note(0, 1, 60, "- ka"),
            Note(1, 1, 62, "k a", "a ka"),
        ])]

        changed = convert_vcv_project_to_cv(project)

        self.assertEqual(project.engine["phonemizer"], "cv")
        self.assertEqual(project.tracks[0].notes[0].lyric, "ka")
        self.assertEqual(project.tracks[0].notes[1].lyric, "k a")
        self.assertEqual(project.tracks[0].notes[1].phonemes, "ka")
        self.assertIn("- ka = ka", project.engine["user_dict"])
        self.assertEqual(project.tracks[0].notes[1].phonemes, "ka")
        self.assertGreaterEqual(changed, 3)


if __name__ == "__main__":
    unittest.main()
