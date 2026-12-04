import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import reprollc_windows as app
from indice_windows import MediaIndex


class ClipTests(unittest.TestCase):
    def test_original_and_llc_clips(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "videos"
            root.mkdir()
            dated = root / "2026-03-04_llc.mp4"
            old = root / "clip-00.01.02.111-00.01.03.222.mov"
            for name in (dated.name, old.name, "20260304.mp4", "20260230-LLC.mp4", "20260304-LLC.txt"):
                (root / name).touch()
            catalog = MediaIndex(root, Path(tmp) / "local", app.clip_year)
            self.assertEqual(catalog.update(), (2, 0))
            self.assertCountEqual(catalog.files(), [dated, old])
            self.assertEqual(catalog.files(2026, 2026), [dated])

    @unittest.skipUnless(os.name == "nt" or os.getenv("DISPLAY"), "Requiere escritorio")
    def test_windows_controls_and_player_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "videos"
            root.mkdir()
            clip = root / "20260101_LLC.mp4"
            clip.touch()
            with patch.object(app, "DATA", Path(tmp) / "local"), patch.object(app, "CONFIG", Path(tmp) / "prefs.json"), \
                 patch.object(app.player, "find_player", return_value="mpv"), patch.object(app.player, "play_videos") as played:
                window = app.App()
                try:
                    window.source.set(str(root))
                    window.index.all_button.invoke()
                    deadline = time.monotonic() + 10
                    while window.index.busy and time.monotonic() < deadline:
                        window.update()
                        time.sleep(.02)
                    self.assertIn("Añadidos: 1", window.index.notice.cget("text"))
                    with patch("os.scandir", side_effect=AssertionError("Lectura inesperada del NAS")):
                        window.play.invoke()
                        while window.play.instate(["disabled"]) and time.monotonic() < deadline:
                            window.update()
                            time.sleep(.02)
                    played.assert_called_once_with("mpv", [clip])
                finally:
                    window.destroy()
