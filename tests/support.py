from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path


def make_map(folder: Path, title: str = "你好 · Test") -> Path:
    folder.mkdir(parents=True)
    info = {
        "_version": "2.1.0", "_songName": title, "_songAuthorName": "Artist",
        "_levelAuthorName": "Mapper", "_songFilename": "audio.ogg",
        "_difficultyBeatmapSets": [
            {"_difficultyBeatmaps": [{"_beatmapFilename": "Normal.dat"}]},
            {"_difficultyBeatmaps": [{"_beatmapFilename": "Easy.dat"}]},
        ],
    }
    (folder / "iNFO.dAt").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8-sig")
    (folder / "Normal.dat").write_bytes(b'{"_notes":[]}\r\n')
    (folder / "EASY.dat").write_bytes(b'{"_notes": []}')
    (folder / "audio.ogg").write_bytes(b"placeholder")
    return folder


class Scratch(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.game = self.root / "Beat Saber"
        self.out = self.root / "Exports"
