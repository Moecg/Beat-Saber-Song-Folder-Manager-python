from unittest.mock import patch

from bssfm.library import Pack, Scan, read_song, scan_pack
from bssfm.removal import Removal, execute, prepare
from tests.support import Scratch, make_map


def progress(_index):
    pass


class FileCleanup(Scratch):
    def setUp(self):
        super().setUp()
        self.song = make_map(self.root / "Pack" / "Map")
        self.pack = Pack("Pack", self.song.parent, scan=scan_pack(self.song.parent))
        self.request = Removal(self.pack, False, True)
        # Never invoke the OS trash API in these tests.
        mocked = patch("bssfm.removal.recycle")
        self.move = mocked.start()
        self.addCleanup(mocked.stop)

    def test_excludes_unscanned_directories_zip_duplicates_and_new_songs(self):
        make_map(self.song.parent / "Same")
        bad = self.song.parent / "Broken"
        bad.mkdir()
        (bad / "Info.dat").write_bytes(b"?")
        (self.song.parent / "Unrelated").mkdir()
        (self.song.parent / "Archive.zip").touch()
        self.pack.scan = scan_pack(self.song.parent)
        make_map(self.song.parent / "New", "Not in scan")
        plan = prepare([self.request], [], progress)
        self.assertEqual([t.path for t in plan.targets], [self.song])
        self.assertEqual(execute(plan, [], progress), [])
        self.move.assert_called_once_with(self.song)

    def test_skips_readded_or_nested_packs_and_unselected_cover(self):
        for other in (self.pack.path, self.song, self.song / "subfolder", self.root):
            kept = Pack("Keep", other)
            self.assertFalse(prepare([self.request], [kept], progress).targets)
        self.pack.cover, self.pack.auto_cover = self.song / "original.jpg", False
        self.assertFalse(prepare([self.request], [], progress).targets)
        self.assertFalse(prepare([self.request, Removal(self.pack, False, False)], [], progress).targets)

    def test_no_directory_escape_link_or_non_image_cover(self):
        outside = make_map(self.root / "Unrelated" / "Elsewhere")
        invalid = self.root / "invalid.png"
        invalid.write_bytes(b"unrelated")
        self.pack.cover, self.pack.auto_cover = invalid, False
        self.pack.scan.songs.append(read_song(outside))
        with patch("bssfm.removal.is_link", side_effect=lambda p: p == self.pack.path):
            plan = prepare([Removal(self.pack, True, True)], [], progress)
        self.assertFalse(plan.targets)
        self.assertEqual(len(plan.skipped), 3)
        self.assertTrue(invalid.is_file() and outside.is_dir())

    def test_no_songs_or_nested_contents_kept(self):
        self.pack.scan = Scan()
        self.assertFalse(prepare([self.request], [], progress).targets)
        self.pack.scan = scan_pack(self.song.parent)
        (self.song / "Do not touch").mkdir()
        self.assertFalse(prepare([self.request], [], progress).targets)

    def test_digest_or_target_changed(self):
        plan = prepare([self.request], [], progress)
        self.assertEqual(len(plan.targets), 1)
        (self.song / "Normal.dat").write_bytes(b'{"now":"different"}')
        self.assertFalse(prepare([self.request], [], progress).targets)
        self.assertTrue(execute(plan, [], progress))
        self.song.rename(self.root / "Renamed")
        make_map(self.song, "Different map with same folder name")
        self.assertTrue(execute(plan, [], progress))
        self.move.assert_not_called()

    def test_last_check_for_new_references_and_duplicate_requests(self):
        plan = prepare([self.request, self.request], [], progress)
        self.assertEqual(len(plan.targets), 1)
        self.assertTrue(execute(plan, [self.pack], progress))
        self.move.assert_not_called()
