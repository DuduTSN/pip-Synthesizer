import unittest
from unittest.mock import patch

import numpy as np

from core.engine import render_project_chunks
from core.project import Note, Project, Track
from core.synth import SR


class StreamRenderTests(unittest.TestCase):
    def test_calls_chunk_callback_in_groups_of_twenty(self):
        project = Project(tempo=120)
        project.tracks = [Track(notes=[
            Note(i * 0.5, 0.5, 60, "a") for i in range(45)
        ])]
        chunks = []
        local_starts = []
        chunk_starts = []

        def fake_render(project_arg, banks, progress=None, from_sec=0.0, cancel=None):
            notes = project_arg.tracks[0].notes
            local_starts.append(notes[0].start)
            return np.zeros((int((max(n.end for n in notes) * 0.5 + 1) * SR), 2),
                            dtype=np.float32), set(), []

        def capture(value):
            chunks.append(value)
            chunk_starts.append(value[1])

        with patch("core.engine.render_project", side_effect=fake_render):
            result = render_project_chunks(
                project, {}, chunk_size=20, chunk_callback=capture
            )

        self.assertEqual(len(chunks), 3)
        self.assertEqual([len(chunk[0]) for chunk in chunks], [5 * SR, 5 * SR, int(1.75 * SR)])
        self.assertEqual(chunk_starts, [0.0, 5.0, 10.0])
        self.assertEqual(local_starts, [0, 0, 0])
        self.assertEqual(result[1], set())


if __name__ == "__main__":
    unittest.main()
