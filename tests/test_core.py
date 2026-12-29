import base64
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from bssfm.config import FolderConfig, validate_packs
from bssfm.discovery import CACHE, CONFIG, GAME_EXE, find_games, mod_status, playlist_author, steam_libraries
from bssfm.export import (
    copy_song, export_favorites, export_packs, favorite_hashes, find_favorites, safe_name,
)
from bssfm.library import Pack, read_song, scan_pack, suggest_folders, unique_title
from tests.support import Scratch, make_map


def windows_lock(code=5):
    error = PermissionError("file temporarily locked")
    error.winerror = code
    return error


class Maps(Scratch):
    def test_v2_raw_bom_declared_order_case_and_metadata(self):
        path = make_map(self.root / "曲包" / "A")
        raw = (path / "iNFO.dAt").read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        expected = hashlib.sha1(raw + b'{"_notes":[]}\r\n{"_notes": []}').hexdigest().upper()
        song = read_song(path)
        self.assertEqual((song.title, song.mapper, song.artist), ("你好 · Test", "Mapper", "Artist"))
        self.assertEqual(song.digest, expected)
        (path / "audio.ogg").write_bytes(b"changed")
        self.assertEqual(read_song(path).digest, expected)
        (path / "Normal.dat").write_bytes(b"{}")
        self.assertNotEqual(read_song(path).digest, expected)

    def test_v4_includes_audio_data_and_repeated_lightshows(self):
        info = {
            "version": "4.0.0",
            "song": {"title": "v4 Title", "author": "Artist"},
            "audio": {"audioDataFilename": "AudioData.dat"},
            "difficultyBeatmaps": [
                {"beatmapDataFilename": f"{key}.dat", "lightshowDataFilename": "L.dat",
                 "beatmapAuthors": {"mappers": ["A", key]}} for key in ("A", "B")
            ],
        }
        raw = json.dumps(info).encode("utf-8")
        (self.root / "Info.dat").write_bytes(raw)
        for name in ("A", "B", "L", "AudioData"):
            (self.root / f"{name}.dat").write_bytes(name.encode())
        song = read_song(self.root)
        self.assertEqual(song.digest, hashlib.sha1(raw + b"AudioDataALBL").hexdigest().upper())
        self.assertEqual(song.mapper, "A, B")
        self.assertEqual(song.title, "v4 Title")
        (self.root / "L.dat").unlink()
        self.assertEqual(read_song(self.root).digest, hashlib.sha1(raw + b"AudioDataAB").hexdigest().upper())
        self.assertIn("L.dat", read_song(self.root).warning)

    def test_correction_both_directions_multiple_packs(self):
        folder = make_map(self.root / "一" / "歌曲")
        make_map(self.root / "二" / "歌曲")
        (self.root / "empty").mkdir()
        self.assertEqual(suggest_folders(folder), [folder.parent])
        self.assertEqual(suggest_folders(folder / "iNFO.dAt"), [folder.parent])
        self.assertEqual(suggest_folders(folder.parent), [folder.parent])
        self.assertCountEqual(suggest_folders(self.root), [self.root / "一", self.root / "二"])
        self.assertEqual(suggest_folders(self.root / "empty"), [self.root / "empty"])

    def test_browsing_opens_only_info_and_does_not_deduplicate_empty_ids(self):
        for name in ("A", "B", "Broken"):
            make_map(self.root / name)
        (self.root / "Broken/Normal.dat").unlink()
        original = Path.open
        opened = []

        def trace(path, *args, **kwargs):
            opened.append(path.name.casefold())
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", trace), patch("bssfm.library.hashlib.sha1") as sha:
            preview = scan_pack(self.root, with_hash=False)
        sha.assert_not_called()
        self.assertEqual(opened, ["info.dat"] * 3)
        self.assertEqual([s.digest for s in preview.songs], ["", ""])
        self.assertEqual([p.name for p, _ in preview.issues], ["Broken"])
        exported = scan_pack(self.root)
        self.assertEqual(len(exported.songs), 1)
        self.assertTrue(exported.songs[0].digest)
        self.assertIn("重复", exported.issues[0][1])

    def test_invalid_legacy_missing_duplicate_and_zip(self):
        make_map(self.root / "01")
        make_map(self.root / "02")
        bad = make_map(self.root / "03")
        (bad / "Normal.dat").unlink()
        for name, info, data in (("04", "Info.dat", "{"), ("05", "info.json", "{}"),
                                 ("06", "Info.dat", '{"_difficultyBeatmapSets":[]}')):
            (self.root / name).mkdir()
            (self.root / name / info).write_text(data)
        (self.root / "archive.ZIP").touch()
        (self.root / "unrelated").mkdir()
        report = scan_pack(self.root)
        self.assertEqual(len(report.songs), 1)
        self.assertEqual(len(report.issues), 5)
        self.assertEqual(report.archives, 1)
        self.assertIn("重复", report.issues[0][1])
        self.assertEqual(len(scan_pack(self.root / "missing").issues), 1)

    def test_out_of_folder_references_are_rejected(self):
        folder = make_map(self.root / "map")
        (self.root / "outside.dat").write_bytes(b"{}")
        path = folder / "iNFO.dAt"
        raw = path.read_text(encoding="utf-8-sig")
        for unsafe in ("../outside.dat", r"..\outside.dat", "C:/input.dat", "abc:stream"):
            with self.subTest(unsafe):
                path.write_text(raw.replace("Normal.dat", unsafe.replace("\\", "\\\\")), encoding="utf-8")
                with self.assertRaises(ValueError):
                    read_song(folder)

    def test_duplicate_names_and_paths(self):
        self.assertEqual(unique_title("A", ["a", "A (2)"]), "A (3)")
        self.assertNotEqual(unique_title("Example", []), "Example")
        with self.assertRaisesRegex(ValueError, "目录重复"):
            validate_packs([Pack("A", self.root), Pack("B", self.root / "child/..")])
        with self.assertRaisesRegex(ValueError, "名称重复"):
            validate_packs([Pack("A", self.root), Pack("a", self.out)])
        with self.assertRaises(ValueError):
            validate_packs([Pack("Example", self.root)])


class Config(Scratch):
    def setUp(self):
        super().setUp()
        self.file = self.game / CONFIG
        self.file.parent.mkdir(parents=True)
        self.original = b'''<!-- header --><folders attr="keep"><!-- retain -->
        <folder><Name>Example</Name><Path>ExamplePath</Path><Pack>0</Pack></folder>
        <folder id="original"><Name>Rock &amp; Pop</Name><Path>Maps</Path><Pack>2</Pack>
        <WIP>True</WIP><ImagePath>icon.jpg</ImagePath><CacheZIPs>True</CacheZIPs>
        <Other enabled="true">x</Other></folder></folders>'''
        self.file.write_bytes(self.original)

    def test_roundtrip_old_config_unicode_backup_new_fields_and_order(self):
        config = FolderConfig(self.file, self.game)
        self.assertEqual(len(config.packs), 1)
        old = config.packs[0]
        self.assertEqual(old.path, self.game / "Maps")
        self.assertTrue(old.wip and old.cache_zips)
        self.assertEqual(old.cover, self.game / "icon.jpg")
        self.assertFalse(old.auto_cover)
        old.name = "中文 & <Rock>"
        new = Pack("练习", self.root / "歌&包", mode=1)
        backup = config.save([new, old], lambda name: b"cover")
        self.assertEqual(backup.read_bytes(), self.original)
        content = self.file.read_text(encoding="utf-8")
        self.assertIn("<!-- header -->", content)
        self.assertIn("<!-- retain -->", content)
        doc = ET.fromstring(content)
        self.assertEqual(doc.get("attr"), "keep")
        self.assertEqual([p.findtext("Name") for p in doc.findall("folder")],
                         ["Example", "练习", "中文 & <Rock>"])
        self.assertEqual(doc[2].get("id"), "original")
        self.assertEqual(doc[2].findtext("Other"), "x")
        self.assertEqual(Path(doc[1].findtext("ImagePath")).read_bytes(), b"cover")
        again = FolderConfig(self.file, self.game)
        self.assertTrue(again.packs[0].auto_cover)
        self.assertEqual(again.packs[1].cover, old.cover)
        self.assertIsNone(again.save(again.packs, lambda name: b"cover"))
        again.save([], lambda name: b"cover")
        self.assertEqual(len(ET.parse(self.file).getroot().findall("folder")), 1)
        self.assertEqual(FolderConfig(self.file, self.game).packs, [])

    def test_invalid_data_never_overwritten(self):
        for content in (b"", b"<bad>", b"<x/>", b"<folders><folder/></folders>",
                        b'<!DOCTYPE foo SYSTEM "file:///x"><folders/>'):
            self.file.write_bytes(content)
            with self.assertRaises(ValueError):
                FolderConfig(self.file, self.game)
            self.assertEqual(self.file.read_bytes(), content)

    def test_concurrent_edits_abort(self):
        config = FolderConfig(self.file, self.game)
        self.file.write_bytes(b"<folders/>")
        with self.assertRaisesRegex(ValueError, "其他程序"):
            config.save([], lambda name: b"x")
        self.assertEqual(self.file.read_bytes(), b"<folders/>")

    def test_failed_replace_preserves_config(self):
        config = FolderConfig(self.file, self.game)
        with patch("bssfm.config.os.replace", side_effect=PermissionError("denied")):
            with self.assertRaises(PermissionError):
                config.save([], lambda name: b"cover")
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assertEqual(len(list(self.file.parent.glob("tmp*"))), 0)

    def test_locked_config_retries_only_the_move(self):
        config = FolderConfig(self.file, self.game)
        original_replace = os.replace
        attempts = []

        def locked_once(source, target):
            attempts.append(source)
            if len(attempts) == 1:
                raise windows_lock(32)
            return original_replace(source, target)

        with patch("bssfm.config.os.replace", side_effect=locked_once):
            backup = config.save([], lambda name: b"cover")
        self.assertGreaterEqual(len(attempts), 2)
        self.assertEqual(len(set(attempts)), 1)
        self.assertEqual(backup.read_bytes(), self.original)
        self.assertEqual(len(list(backup.parent.iterdir())), 1)
        self.assertEqual(FolderConfig(self.file, self.game).packs, [])

    def test_edit_during_retry_is_not_overwritten(self):
        config = FolderConfig(self.file, self.game)
        edited = b'<folders changed="true"/>'
        with patch("bssfm.config.os.replace", side_effect=windows_lock()) as move:
            with patch("bssfm.config.time.sleep", side_effect=lambda _: self.file.write_bytes(edited)):
                with self.assertRaisesRegex(ValueError, "发生变化"):
                    config.save([], lambda name: b"cover")
        self.assertEqual(move.call_count, 1)
        self.assertEqual(self.file.read_bytes(), edited)

    def test_persistent_windows_lock_still_reports_failure(self):
        config = FolderConfig(self.file, self.game)
        with patch("bssfm.config.os.replace", side_effect=windows_lock()) as move:
            with patch("bssfm.config.time.sleep"):
                with self.assertRaises(PermissionError):
                    config.save([], lambda name: b"cover")
        self.assertEqual(move.call_count, 4)
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assertFalse(list(self.file.parent.glob("tmp*")))

    def test_new_file_and_automatic_cover_reuse(self):
        file = self.out / "folders.xml"
        config = FolderConfig(file, self.out)
        pack = Pack("A", self.root)
        self.assertIsNone(config.save([pack], lambda title: b"image"))
        pack.mode = 0
        self.assertTrue(config.save([pack], lambda title: b"image").exists())
        self.assertEqual(len(list(config.images.glob("*.png"))), 1)
        cover = Path(ET.parse(file).findtext("folder/ImagePath"))
        self.assertEqual(cover.parent, self.out / "UserData/Beat-Saber-Song-Folder-Manager")
        self.assertFalse((cover.parent / "PythonCovers").exists())
        self.assertEqual(FolderConfig(file, self.out).packs[0].mode, 0)

    def test_legacy_automatic_cover_moves_on_save_and_old_backup_still_works(self):
        root = self.game / "UserData/Beat-Saber-Song-Folder-Manager"
        data = b"old generated cover"
        legacy = root / "PythonCovers" / f"auto-{hashlib.sha256(data).hexdigest()[:24]}.png"
        legacy.parent.mkdir(parents=True)
        legacy.write_bytes(data)
        doc = ET.fromstring(self.original)
        doc[1].find("ImagePath").text = str(legacy)
        before = ET.tostring(doc, encoding="utf-8")
        self.file.write_bytes(before)
        config = FolderConfig(self.file, self.game)
        self.assertTrue(config.packs[0].auto_cover)
        self.assertFalse((root / legacy.name).exists())
        backup = config.save(config.packs, lambda name: data)
        self.assertEqual(backup.read_bytes(), before)
        self.assertEqual(legacy.read_bytes(), data)
        current = Path(ET.parse(self.file).getroot()[1].findtext("ImagePath"))
        self.assertEqual(current, root / legacy.name)
        self.assertEqual(current.read_bytes(), data)
        again = FolderConfig(self.file, self.game)
        self.assertTrue(again.packs[0].auto_cover)
        self.assertIsNone(again.save(again.packs, lambda name: data))

    def test_manual_covers_in_either_directory_keep_their_paths(self):
        root = self.game / "UserData/Beat-Saber-Song-Folder-Manager"
        for folder in (root, root / "PythonCovers"):
            with self.subTest(folder=folder):
                folder.mkdir(parents=True, exist_ok=True)
                custom = folder / "自选封面.png"
                custom.write_bytes(b"user image")
                doc = ET.fromstring(self.original)
                doc[1].find("ImagePath").text = str(custom)
                self.file.write_bytes(ET.tostring(doc, encoding="utf-8"))
                config = FolderConfig(self.file, self.game)
                self.assertFalse(config.packs[0].auto_cover)
                config.save(config.packs, lambda name: self.fail("Manual image regenerated"))
                self.assertEqual(ET.parse(self.file).getroot()[1].findtext("ImagePath"), str(custom))
                self.assertEqual(custom.read_bytes(), b"user image")


class Exports(Scratch):
    def setUp(self):
        super().setUp()
        self.folder = make_map(self.game / "Beat Saber_Data" / "CustomLevels" / "Map")
        self.song = read_song(self.folder)
        self.save = self.root / "PlayerData.dat"
        self.missing = "5A" * 20
        data = {"localPlayers": [
            {"favoritesLevelIds": ["OST_01", "custom_level_" + self.song.digest.lower(), "custom_level_bad"]},
            {"favoritesLevelIds": ["custom_level_" + self.missing, "custom_level_" + self.song.digest + "_WIP"]},
        ]}
        self.save.write_text(json.dumps(data), encoding="utf-8-sig")

    def test_export_playlist_overwrite_prevention_and_metadata(self):
        pack = Pack("测试: \"A\"?", self.folder.parent)
        args = [pack], self.out, "作者", {pack: b"abc"}
        first = export_packs(*args)
        second = export_packs(*args)
        self.assertEqual(first.total, 1)
        self.assertNotEqual(first.files, second.files)
        value = json.loads(first.files[0].read_text("utf-8"))
        self.assertEqual(value["playlistTitle"], pack.name)
        self.assertEqual(value["playlistAuthor"], "作者")
        self.assertEqual(base64.b64decode(value["image"].split(",")[1]), b"abc")
        self.assertEqual(value["songs"][0]["hash"], self.song.digest)
        self.assertEqual(value["songs"][0]["songName"], self.song.title)
        self.assertEqual(value["songs"][0]["levelid"], "custom_level_" + self.song.digest)
        self.assertTrue(export_packs(*args, ascii_names=True).files[0].name.isascii())
        self.assertEqual(safe_name("CON"), "_CON")
        self.assertEqual(safe_name("Nul.txt"), "_Nul.txt")
        self.assertEqual(safe_name(".."), "Playlist")

    def test_rescan_and_skip_empty(self):
        pack = Pack("A", self.folder.parent, scan=scan_pack(self.folder.parent))
        (self.folder / "Normal.dat").unlink()
        report = export_packs([pack], self.out, "", {})
        self.assertFalse(report.files)
        self.assertTrue(report.notes)

    def test_temporary_lock_during_favorites_copy(self):
        rename = Path.rename
        attempts = []

        def locked_once(source, target):
            attempts.append(source)
            if len(attempts) == 1:
                raise windows_lock()
            return rename(source, target)

        with patch.object(Path, "rename", locked_once):
            target = copy_song(self.folder, self.out)
        self.assertGreaterEqual(len(attempts), 2)
        self.assertEqual(len(set(attempts)), 1)
        self.assertEqual(list(self.out.iterdir()), [target])
        self.assertEqual((target / "audio.ogg").read_bytes(), (self.folder / "audio.ogg").read_bytes())

    def test_favorites_copy_preserves_missing_ids_and_source(self):
        original = self.save.read_bytes()
        self.assertEqual(favorite_hashes(self.save), [self.song.digest, self.missing])
        result = export_favorites(self.save, self.out, self.game, [], "", b"png", True)
        self.assertEqual(result.total, 2)
        self.assertEqual(result.copied, 1)
        self.assertIn(self.missing, result.notes[0])
        files = list(self.out.rglob("audio.ogg"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_bytes(), (self.folder / "audio.ogg").read_bytes())
        self.assertEqual(self.save.read_bytes(), original)
        data = json.loads(result.files[0].read_text("utf-8"))
        self.assertEqual([s["hash"] for s in data["songs"]], [self.song.digest, self.missing])

    def test_offline_favorites_no_cache_required(self):
        self.save.write_text(json.dumps({"favoritesLevelIds": ["custom_level_" + self.missing]}))
        result = export_favorites(self.save, self.out, None, [], "", b"png", False, True)
        self.assertEqual((result.total, result.copied), (1, 0))
        self.assertEqual(result.files[0].name, "Favorites.bplist")
        self.assertEqual(len(list(self.out.iterdir())), 1)
        self.save.write_text("{}")
        with self.assertRaises(ValueError):
            favorite_hashes(self.save)

    def test_cache_relative_path_and_stale_entry(self):
        extra = make_map(self.game / "Extra/Other", "Extra")
        digest = read_song(extra).digest
        cache = self.game / CACHE
        cache.parent.mkdir(parents=True)
        cache.write_text(json.dumps({r".\Extra\Other": {"songHash": digest.lower()}}))
        self.assertIn(digest, find_favorites([digest], self.game, []))
        (extra / "Normal.dat").write_bytes(b"updated")
        self.assertNotIn(digest, find_favorites([digest], self.game, []))
        current = read_song(extra).digest
        self.assertIn(current, find_favorites([current], None, [extra.parent]))

    def test_copy_does_not_merge_or_recurse(self):
        with self.assertRaises(ValueError):
            copy_song(self.folder, self.folder / "Exports")
        first = copy_song(self.folder, self.out)
        second = copy_song(self.folder, self.out)
        self.assertNotEqual(first, second)
        self.assertTrue((first / "Normal.dat").is_file())


class Discovery(Scratch):
    def test_steam_library_formats_and_mod_status(self):
        steam = self.root / "Steam"
        (steam / "steamapps").mkdir(parents=True)
        folder = str(self.root / "Library").replace("\\", "\\\\")
        for key in ("path", "1"):
            (steam / "steamapps/libraryfolders.vdf").write_text(f'"{key}" "{folder}"', encoding="utf-8")
            self.assertEqual(list(steam_libraries(steam)), [steam, self.root / "Library"])
        self.game.mkdir()
        (self.game / GAME_EXE).touch()
        with patch("bssfm.discovery._candidates", return_value=[self.game, self.game, self.out]):
            self.assertEqual(find_games(), [self.game])
        self.assertEqual(mod_status(self.game)[0], "warn")
        pending = self.game / "IPA/Pending/Plugins/SongCore.dll"
        pending.parent.mkdir(parents=True)
        pending.touch()
        self.assertIn("待启用", mod_status(self.game)[1])
        dll = self.game / "Plugins/SongCore.dll"
        dll.parent.mkdir()
        pending.rename(dll)
        self.assertEqual(mod_status(self.game), ("warn", "SongCore 已安装 · 待初始化"))
        (self.game / CONFIG).parent.mkdir(parents=True)
        (self.game / CONFIG).write_bytes(b"<folders/>")
        self.assertEqual(mod_status(self.game)[0], "ok")
        (self.game / "UserData/PlaylistManager.json").write_text('{"AuthorName":"Tester"}')
        self.assertEqual(playlist_author(self.game), "Tester")

    def test_mod_status_checks_songcore_log_only(self):
        for path in (self.game / "Plugins/SongCore.dll", self.game / CONFIG):
            path.parent.mkdir(parents=True)
            path.touch()
        log = self.game / "Logs/_latest.log"
        log.parent.mkdir()
        installed = ("ok", "SongCore 已安装")
        self.assertEqual(mod_status(self.game), installed)
        log.write_bytes(b"[WARN | OtherMod] Error reading folders.xml!")
        self.assertEqual(mod_status(self.game), installed)
        log.write_bytes(b"[INFO | SongCore] Loaded 2 new songs (2) in CustomLevels")
        self.assertEqual(mod_status(self.game), installed)
        log.write_bytes(b"[WARN | SongCore] Error reading folders.xml!")
        self.assertEqual(mod_status(self.game), ("warn", "SongCore 配置读取失败"))
