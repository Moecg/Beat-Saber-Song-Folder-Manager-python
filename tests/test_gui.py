import base64
import json
import os
import time
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QMimeData, QPointF, QTimer, QUrl, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton, QStyle, QStyleOptionButton

from bssfm import art, theme
from bssfm.config import FolderConfig
from bssfm.discovery import CONFIG, GAME_EXE
from bssfm.library import read_song
from bssfm.window import CANCEL, NO, YES, Manager
from main import create_app
from tests.support import Scratch, make_map


class Desktop(Scratch):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or create_app()

    def setUp(self):
        super().setUp()
        self.window = Manager(self.root / "profile")
        self.window.show()
        self.window.startup(local=True)
        self.window.message = lambda title, text, **kwargs: self.fail(f"{title} {text}")
        self.app.processEvents()
        self.addCleanup(self.close)

    def close(self):
        if self.window.job:
            self.window.cancel_job()
            self.wait()
        self.window.dirty = False
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def wait(self):
        deadline = time.monotonic() + 8
        while self.window.job:
            self.app.processEvents()
            time.sleep(0.005)
            if time.monotonic() > deadline:
                self.fail("GUI worker did not finish")
        self.app.processEvents()

    def drop(self, *paths):
        payload = QMimeData()
        payload.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
        point = self.window.rect().center()
        flags = Qt.DropAction.CopyAction, payload, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        start = QDragEnterEvent(point, *flags)
        self.app.sendEvent(self.window, start)
        self.assertTrue(start.isAccepted())
        end = QDropEvent(QPointF(point), *flags)
        self.app.sendEvent(self.window, end)
        self.assertTrue(end.isAccepted())
        self.wait()

    def test_drag_multiple_edit_cover_search_move_save_reload(self):
        win = self.window
        path = make_map(self.root / "一组/Map 1")
        make_map(path.parent / "Map 2", "B")
        extra = make_map(self.root / "二组/Map 3", "C")
        self.drop(path, extra)
        self.assertEqual(win.model.rowCount(), 2)
        self.assertEqual(win.listing.count(), 2)
        self.assertTrue(win.dirty)
        self.drop(path.parent)
        self.assertEqual(len(win.packs), 2)
        win.search.setText("你好")
        self.assertEqual(win.model.rowCount(), 1)
        win.search.setText("not here")
        self.assertEqual(win.model.rowCount(), 0)
        win.search.clear()
        win.name.selectAll()
        QTest.keyClicks(win.name, "Jazz")
        win.wip.click()
        win.cache_zips.click()
        image = self.root / "custom.jpg"
        self.assertTrue(art.cover_art("图").save(str(image)))
        self.drop(image)
        self.assertEqual(win.current.cover, image)
        self.assertFalse(win.current.auto_cover)
        win.down.click()
        self.assertEqual(win.packs[1].name, "Jazz")
        win.save_button.click()
        self.assertFalse(win.dirty)
        win.reload_button.click()
        self.wait()
        current = win.packs[1]
        self.assertTrue(current.wip and current.cache_zips)
        self.assertEqual(current.cover, image)
        self.assertEqual(len(current.scan.songs), 2)
        win.listing.setCurrentRow(1)
        win.auto_cover()
        self.assertTrue(win.current.auto_cover)
        self.assertIsNone(win.current.cover)
        win.resize(950, 618)
        self.assertFalse(win.grab().isNull())
        self.assertGreater(win.table.viewport().height(), 50)

    def test_light_window_and_export_dialog(self):
        win = self.window
        dialog = win._dialog()
        self.addCleanup(dialog.deleteLater)
        for widget in (win, dialog):
            self.assertGreater(widget.grab().toImage().pixelColor(2, 2).lightness(), 220)
            self.assertLess(widget.palette().windowText().color().lightness(), 100)
        self.assertGreater(dialog.author.palette().base().color().lightness(), 220)
        self.assertLess(dialog.author.palette().text().color().lightness(), 100)

    def test_songcore_badge_on_save_and_reload(self):
        win = self.window
        (self.game / "Plugins").mkdir(parents=True)
        (self.game / GAME_EXE).touch()
        (self.game / "Plugins/SongCore.dll").touch()
        log = self.game / "Logs/_latest.log"
        log.parent.mkdir()
        log.write_bytes(b"[INFO | SongCore] Loaded 2 new songs (2) in CustomLevels")
        self.assertTrue(win.load(self.game))
        self.assertTrue(win.mod_badge.isVisible())
        self.assertIn("待初始化", win.mod_badge.text())
        self.drop(make_map(self.root / "Pack/Song"))
        with patch.object(win, "ask", return_value=True):
            self.assertTrue(win.save_list())
        self.assertEqual(win.mod_badge.text(), "SongCore 已安装")
        self.assertEqual(win.mod_badge.objectName(), "ok")
        log.write_bytes(b"[WARN | SongCore] Error reading folders.xml!")
        win.reload()
        self.wait()
        self.assertEqual(win.mod_badge.objectName(), "warn")
        self.assertIn("读取失败", win.mod_badge.text())
        win.local.click()
        self.wait()
        self.assertFalse(win.mod_badge.isVisible())

    def test_export_both_dialogs_and_report(self):
        win = self.window
        song = make_map(self.root / "A/Map")
        save = self.root / "PlayerData.dat"
        save.write_text(json.dumps({"localPlayers": [{"favoritesLevelIds": [
            "custom_level_" + read_song(song).digest]}]}), encoding="utf-8")
        self.drop(song.parent)
        results = []
        win._report = lambda report, *args: results.append(report)
        def accept():
            dialog = self.app.activeModalWidget()
            dialog.output.field.setText(str(self.out))
            dialog.author.setText("Tester")
            if dialog.player:
                dialog.copy.setChecked(True)
            dialog.accept()
        QTimer.singleShot(0, accept)
        win.playlists.click()
        self.wait()
        self.assertEqual(results[0].total, 1)
        playlist = json.loads(results[0].files[0].read_text("utf-8"))
        self.assertEqual(playlist["playlistAuthor"], "Tester")
        payload = base64.b64decode(playlist["image"].split(",")[1])
        self.assertEqual(payload, art.png(art.cover_art("A")))
        image = QImage.fromData(payload)
        self.assertEqual(image.width(), 512)
        QTimer.singleShot(0, accept)
        self.drop(save)
        self.assertEqual(results[1].copied, 1)
        favorites = json.loads((self.out / "Favorites.bplist").read_text("utf-8"))
        self.assertEqual(base64.b64decode(favorites["image"].split(",")[1]), art.png(art.cover_art("我的收藏")))

    def test_red_blue_cover_has_only_a_centered_white_title(self):
        image = art.cover_art("2. 萌新包")
        points = [(x, y, image.pixelColor(x, y)) for x in range(0, 512, 4) for y in range(0, 512, 4)]
        # Style E places the two broad, subdued lights near the outer edges.
        rose = image.pixelColor(256, 37)
        blue = image.pixelColor(256, 425)
        self.assertTrue(78 <= rose.red() <= 96 and 30 <= rose.green() <= 45)
        self.assertTrue(140 <= blue.blue() <= 165 and 80 <= blue.green() <= 95)
        white = [(x, y) for x, y, c in points if min(c.red(), c.green(), c.blue()) > 245]
        self.assertGreater(len(white), 200)
        for axis in zip(*white):
            self.assertAlmostEqual((min(axis) + max(axis))/2, 256, delta=8)
        self.assertTrue(all(175 < y < 337 for _, y in white))
        # The two corners where the reference had text must stay smooth, even
        # where colored light reaches the edge of the image.
        for x, y, c in points:
            if (x < 120 and y < 55) or (x > 392 and y > 457):
                neighbor = image.pixelColor(x+2, y+2)
                self.assertLess(max(abs(a-b) for a, b in zip(c.getRgb(), neighbor.getRgb())), 12)

    def test_all_packs_share_a_subdued_gradient(self):
        backdrop = art._cover_background()
        for title in ("2. 萌新包", "我的收藏", "FUTURE BASS"):
            image = art.cover_art(title)
            self.assertEqual(image.copy(0, 0, 512, 160), backdrop.copy(0, 0, 512, 160))
            self.assertEqual(image.copy(0, 352, 512, 160), backdrop.copy(0, 352, 512, 160))
        colors = [backdrop.pixelColor(x, y) for x in range(0, 512, 8) for y in range(0, 512, 8)]
        # Keep the peaks below the original E preview (104, 106, 185).
        self.assertLessEqual(max(c.red() for c in colors), 96)
        self.assertLessEqual(max(c.green() for c in colors), 96)
        self.assertLessEqual(max(c.blue() for c in colors), 165)

    def test_style_e_has_a_smooth_top_to_bottom_transition(self):
        background = art._cover_background()
        for x in (24, 128, 256, 384, 487):
            upper = background.pixelColor(x, 37)
            middle = background.pixelColor(x, 256)
            lower = background.pixelColor(x, 425)
            self.assertGreater(upper.red(), upper.green() + 30)
            self.assertGreater(upper.red(), middle.red() + 25)
            self.assertGreater(lower.blue(), middle.blue() + 20)
            self.assertGreater(lower.blue(), lower.red() + 70)
            column = [background.pixelColor(x, y).getRgb() for y in range(0, 512, 4)]
            for a, b in zip(column, column[1:]):
                self.assertLessEqual(max(abs(i-j) for i, j in zip(a, b)), 5)

    def test_saved_auto_covers_refresh_and_user_images_are_preserved(self):
        win = self.window
        self.drop(make_map(self.root / "2. 萌新包/Map").parent)
        config = win.config
        with patch("bssfm.art.png", return_value=b"previous auto cover"):
            self.assertTrue(win.save_list())

        def image_path():
            return Path(ElementTree.parse(config.path).findtext("folder/ImagePath"))

        previous = image_path()
        win.reload()
        self.wait()
        self.assertTrue(win.current.auto_cover)
        self.assertTrue(win.save_list())
        expected = art.png(art.cover_art("2. 萌新包"))
        self.assertEqual(image_path().read_bytes(), expected)
        self.assertEqual(previous.read_bytes(), b"previous auto cover")
        custom = self.root / "custom.png"
        custom.write_bytes(art.png(art.logo()))
        win.set_cover(custom)
        self.assertTrue(win.save_list())
        self.assertEqual(image_path(), custom)
        self.assertFalse(FolderConfig(config.path, config.base).packs[0].auto_cover)

    def test_switch_game_and_local_keep_separate(self):
        win = self.window
        song = make_map(self.root / "Offline/Map")
        self.drop(song)
        self.assertTrue(win.save_list())
        self.game.mkdir()
        (self.game / GAME_EXE).touch()
        (self.game / CONFIG).parent.mkdir(parents=True)
        (self.game / CONFIG).write_bytes(b"<folders/>")
        (self.game / "Plugins").mkdir()
        (self.game / "Plugins/SongCore.dll").touch()
        with patch("bssfm.discovery.find_games", return_value=[self.game]):
            win.pc.click()
            self.wait()
        self.assertEqual(win.game, self.game)
        self.assertFalse(win.packs)
        self.assertTrue(win.pc.isChecked())
        pc_map = make_map(self.root / "PC Pack/Song")
        self.drop(pc_map.parent)
        self.assertTrue(win.save_list())
        win.local.click()
        self.wait()
        self.assertIsNone(win.game)
        self.assertEqual(win.current.path, song.parent)
        self.assertIn("PC Pack", (self.game / CONFIG).read_text("utf-8"))
        self.assertNotIn("Offline", (self.game / CONFIG).read_text("utf-8"))

    def test_remove_does_not_delete_maps_and_cancel_preserves_dirty(self):
        song = make_map(self.root / "A/Map")
        win = self.window
        self.drop(song.parent)
        win.message = lambda *args, **kwargs: CANCEL
        self.assertFalse(win.can_leave())
        self.assertFalse(win.close())
        self.assertTrue(win.isVisible())
        win.message = lambda *args, **kwargs: YES
        self.set_removal_dialog()
        win.remove_pack()
        self.assertFalse(win.packs)
        self.assertTrue((song / "iNFO.dAt").is_file())
        self.assertTrue(win.save_list())

    def click_pack(self, row, modifiers=Qt.KeyboardModifier.NoModifier):
        listing = self.window.listing
        pos = listing.visualItemRect(listing.item(row)).center()
        QTest.mouseClick(listing.viewport(), Qt.MouseButton.LeftButton, modifiers, pos)
        self.app.processEvents()

    def set_removal_dialog(self, covers=False, songs=False, *, accept=True):
        observed = {}

        def respond():
            dialog = self.app.activeModalWidget()
            try:
                observed["text"] = "\n".join(label.text() for label in dialog.findChildren(QLabel))
                observed["defaults"] = dialog.delete_covers.isChecked(), dialog.delete_songs.isChecked()
                observed["color"] = dialog.delete_songs.palette().windowText().color().name()
                observed["default_button"] = next(b.text() for b in dialog.findChildren(QPushButton)
                                                  if b.isDefault())
                dialog.delete_covers.setChecked(covers)
                dialog.delete_songs.setChecked(songs)
                observed["hint"] = dialog.hint.text()
            finally:
                dialog.accept() if accept else dialog.reject()

        QTimer.singleShot(0, respond)
        return observed

    def test_whole_pack_row_behaves_like_a_single_item(self):
        win = self.window
        self.drop(*(make_map(self.root / name / "Map") for name in "ABCD"))
        listing = win.listing
        for row in (3, 0, 1, 1, 3):
            rect = listing.visualItemRect(listing.item(row))
            point = rect.center()
            point.setX(rect.right() - 21)
            QTest.mouseClick(listing.viewport(), Qt.MouseButton.LeftButton, pos=point)
            self.assertEqual([i.row() for i in listing.selectedIndexes()], [row])
            self.assertIsNone(listing.item(row).data(Qt.ItemDataRole.CheckStateRole))
        self.click_pack(0)
        self.click_pack(3, Qt.KeyboardModifier.ControlModifier)
        self.click_pack(2)
        self.assertEqual([i.row() for i in listing.selectedIndexes()], [2])
        self.assertTrue(win.up.isEnabled() and win.down.isEnabled())

    def test_ctrl_remove_confirms_once_and_keeps_files_and_order(self):
        win = self.window
        paths = [make_map(self.root / name / "Map") for name in ("Pop", "Jazz", "EDM", "Rock")]
        self.drop(*paths)
        self.assertTrue(win.save_list())
        before = win.config.path.read_bytes()
        covers = [Path(node.text) for node in ElementTree.parse(win.config.path).findall("folder/ImagePath")]
        self.click_pack(1)
        self.click_pack(3, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(win.remove_button.text(), "移除 (2)")
        self.assertFalse(win.up.isEnabled() or win.down.isEnabled())
        dialog = self.set_removal_dialog(True, True, accept=False)
        win.remove_button.click()
        self.assertEqual(dialog["defaults"], (False, False))
        self.assertEqual(dialog["default_button"], "取消")
        self.assertEqual(dialog["color"], theme.DANGER)
        self.assertIn("回收站", dialog["hint"])
        prompt = dialog["text"]
        for part in ("2 个曲包", "Jazz", "Rock", "保留"):
            self.assertIn(part, prompt)
        self.assertNotIn("EDM", prompt)
        self.assertFalse(win.dirty)
        self.assertEqual(len(win.listing.selectedItems()), 2)
        dialog = self.set_removal_dialog()
        win.remove_button.click()
        self.assertEqual(dialog["defaults"], (False, False))
        self.assertEqual([p.name for p in win.packs], ["Pop", "EDM"])
        self.assertEqual(win.current.name, "EDM")
        self.assertEqual(len(win.listing.selectedItems()), 1)
        self.assertTrue(win.dirty)
        self.assertEqual(win.config.path.read_bytes(), before)
        self.assertTrue(win.save_list())
        win.reload()
        self.wait()
        self.assertEqual([p.name for p in win.packs], ["Pop", "EDM"])
        self.assertTrue(all((path / "iNFO.dAt").exists() for path in paths))
        self.assertTrue(all(cover.is_file() for cover in covers))

    def test_shift_range_and_deselected_current_are_respected_by_delete(self):
        win = self.window
        self.drop(*(make_map(self.root / name / "Map") for name in "ABCD"))
        self.click_pack(0)
        self.click_pack(3, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(len(win.listing.selectedItems()), 4)
        self.click_pack(3, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(win.listing.selectedItems()), 3)
        self.assertTrue(win.listing.currentItem().isSelected())
        with patch.object(win, "_confirm_removal", return_value=(False, False)) as ask:
            QTest.keyClick(win.listing, Qt.Key.Key_Delete)
        ask.assert_called_once()
        self.assertEqual([p.name for p in win.packs], ["D"])
        self.assertEqual(win.name.text(), "D")

    def test_cleanup_button_text_fits_before_and_after_expanding_details(self):
        snapshots = []

        def inspect_dialog():
            box = self.app.activeModalWidget()
            try:
                toggle = next(b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.ActionRole)
                for step in range(3):
                    if step:
                        toggle.click()
                    self.app.processEvents()
                    margins = {}
                    for button in box.buttons():
                        option = QStyleOptionButton()
                        button.initStyleOption(option)
                        content = button.style().subElementRect(
                            QStyle.SubElement.SE_PushButtonContents, option, button)
                        margins[button.text()] = content.width() - button.fontMetrics().horizontalAdvance(button.text())
                    snapshots.append((box.defaultButton().text(), margins))
            finally:
                box.button(CANCEL).click()

        QTimer.singleShot(0, inspect_dialog)
        result = Manager.message(
            self.window, "确认清理曲包文件", "确认保存列表，并将以下内容移至回收站？\n\n"
            "6 个封面文件\n\n请展开详情核对文件路径。", warning=True, details="封面  ·  cover.png",
            choices={YES: "保存并清理", NO: "仅保存列表", CANCEL: "取消"})
        self.assertEqual(result, CANCEL)
        self.assertEqual(len(snapshots), 3)
        for (default, margins), caption in zip(snapshots, ("显示详情", "隐藏详情", "显示详情")):
            self.assertEqual(default, "取消")
            self.assertEqual(set(margins), {"保存并清理", "仅保存列表", "取消", caption})
            self.assertGreaterEqual(min(margins.values()), 4, margins)

    def test_cleanup_batch_only_after_confirm_and_successful_save(self):
        win = self.window
        songs = [make_map(self.root / name / "Map") for name in ("A", "B", "C")]
        self.drop(*songs)
        self.assertTrue(win.save_list())
        covers = [p.cover_file for p in win.packs]
        before = win.config.path.read_bytes()
        other = songs[0].parent / "notes.txt"
        other.write_text("untouched")
        archive = songs[0].parent / "other.zip"
        archive.touch()
        self.click_pack(2, Qt.KeyboardModifier.ControlModifier)
        self.set_removal_dialog(True, True)
        win.remove_button.click()
        self.assertEqual([p.name for p in win.packs], ["B"])
        self.assertTrue(all(p.exists() for p in songs + covers))
        self.assertEqual(win.config.path.read_bytes(), before)
        moved = []

        def stash(path):
            self.assertEqual([p.name for p in FolderConfig(win.config.path, win.state).packs], ["B"])
            moved.append(path)
            path.rename(self.root / f"recycled-{len(moved)}")

        with patch("bssfm.removal.recycle", side_effect=stash):
            with patch.object(win, "message", return_value=CANCEL) as prompt:
                self.assertFalse(win.save_list())
            self.assertIn("2 个封面文件", prompt.call_args.args[1])
            self.assertIn("2 个歌曲文件夹", prompt.call_args.args[1])
            self.assertIn(str(covers[0]), prompt.call_args.kwargs["details"])
            self.assertNotIn(str(songs[1]), prompt.call_args.kwargs["details"])
            self.assertTrue(win.dirty)
            self.assertEqual(win.config.path.read_bytes(), before)
            self.assertFalse(moved)
            with patch.object(win, "message", return_value=YES), \
                    patch.object(win.config, "save", side_effect=OSError("locked")):
                self.assertFalse(win.save_list())
            self.assertFalse(moved)
            self.assertTrue(win.dirty)
            with patch.object(win, "message", return_value=YES):
                self.assertTrue(win.save_list())
            self.assertTrue(win.save_list())
        self.assertCountEqual(moved, [covers[0], covers[2], songs[0], songs[2]])
        self.assertTrue(all(p.exists() for p in [other, archive, songs[1], covers[1], songs[2].parent]))
        self.assertFalse(win.removals)

    def test_only_cover_from_reloaded_auto_pack_in_legacy_directory(self):
        win = self.window
        song = make_map(self.root / "A/Map")
        self.drop(song)
        self.assertTrue(win.save_list())
        image = win.current.cover_file
        legacy = image.parent / "PythonCovers" / image.name
        legacy.parent.mkdir()
        legacy.write_bytes(image.read_bytes())
        xml = win.config.path.read_text("utf-8")
        win.config.path.write_text(xml.replace(str(image), str(legacy)), encoding="utf-8")
        win.reload()
        self.wait()
        self.assertTrue(win.current.auto_cover)
        self.assertEqual(win.current.cover_file, legacy)
        win.rename_pack("Unsaved name")
        self.set_removal_dialog(covers=True)
        win.remove_pack()
        with patch("bssfm.removal.recycle") as move, patch.object(win, "message", return_value=YES):
            self.assertTrue(win.save_list())
        move.assert_called_once_with(legacy)
        self.assertTrue(song.is_dir())

    def test_song_only_and_shared_custom_cover(self):
        win = self.window
        songs = [make_map(self.root / name / "Map") for name in "ABCD"]
        self.drop(*songs)
        custom = self.root / "chosen.jpg"
        self.assertTrue(art.cover_art("test").save(str(custom), "JPEG"))
        for row in (1, 2):
            self.click_pack(row)
            win.set_cover(custom)
        self.assertTrue(win.save_list())
        self.click_pack(0)
        cover = win.current.cover_file
        self.set_removal_dialog(songs=True)
        win.remove_pack()
        self.assertEqual(win.current.name, "B")
        self.set_removal_dialog(covers=True)
        win.remove_pack()
        with patch("bssfm.removal.recycle") as move, patch.object(win, "message", return_value=YES) as prompt:
            self.assertTrue(win.save_list())
        move.assert_called_once_with(songs[0])
        self.assertIn("跳过", prompt.call_args.kwargs["details"])
        self.assertTrue(cover.is_file())
        self.assertTrue(custom.is_file())
        self.assertEqual(win.current.name, "C")
        self.set_removal_dialog(covers=True)
        win.remove_pack()
        with patch("bssfm.removal.recycle") as move, patch.object(win, "message", return_value=YES):
            self.assertTrue(win.save_list())
        move.assert_called_once_with(custom)

    def test_discard_or_save_list_only_clears_cleanup(self):
        win = self.window
        song = make_map(self.root / "A/Map")
        self.drop(song)
        self.assertTrue(win.save_list())
        cover = win.current.cover_file
        with patch("bssfm.removal.recycle") as move, patch.object(win, "message", return_value=NO):
            self.set_removal_dialog(True, True)
            win.remove_pack()
            win.reload()
            self.wait()
            self.assertFalse(win.removals)
            self.assertEqual(len(win.packs), 1)
            self.set_removal_dialog(True, True)
            win.remove_pack()
            self.assertTrue(win.save_list())
            self.assertFalse(win.removals)
            self.assertFalse(win.config.packs)
        move.assert_not_called()
        self.assertTrue(song.is_dir() and cover.is_file())

    def test_recycle_error_reports_path_without_retrying_or_deleting(self):
        win = self.window
        song = make_map(self.root / "A/Map")
        self.drop(song)
        self.set_removal_dialog(songs=True)
        win.remove_pack()
        with patch("bssfm.removal.QFile") as file, patch.object(win, "message", return_value=YES) as prompt:
            file.return_value.moveToTrash.return_value = False
            file.return_value.errorString.return_value = "Access denied"
            self.assertTrue(win.save_list())
            self.assertTrue(win.save_list())
        file.return_value.moveToTrash.assert_called_once_with()
        self.assertEqual(prompt.call_count, 2)
        self.assertIn(str(song), prompt.call_args.kwargs["details"])
        self.assertIn("Access denied", prompt.call_args.kwargs["details"])
        self.assertTrue((song / "iNFO.dAt").is_file())
        self.assertFalse(win.dirty)

    def test_select_all_clear_and_save_empty_pc_list(self):
        win = self.window
        (self.game / "Plugins").mkdir(parents=True)
        (self.game / GAME_EXE).touch()
        (self.game / "Plugins/SongCore.dll").touch()
        config = self.game / CONFIG
        config.parent.mkdir(parents=True)
        config.write_bytes(b"<folders><folder><Name>Example</Name></folder></folders>")
        self.assertTrue(win.load(self.game))
        self.drop(*(make_map(self.root / name / "Map") for name in "ABCDEFG"))
        self.assertTrue(win.save_list())
        win.select_all_button.click()
        self.assertEqual(len(win.listing.selectedItems()), 7)
        win.select_all_button.click()
        self.assertFalse(win.listing.selectedItems())
        self.assertFalse(win.remove_button.isEnabled())
        QTest.keyClick(win.listing, Qt.Key.Key_Delete)
        self.assertFalse(win.dirty)
        QTest.keyClick(win.listing, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(win.listing.selectedItems()), 7)
        dialog = self.set_removal_dialog()
        win.remove_button.click()
        self.assertIn("7 个曲包", dialog["text"])
        self.assertIn("等 7 个曲包", dialog["text"])
        self.assertFalse(win.packs)
        self.assertIsNone(win.current)
        self.assertTrue(win.save_button.isEnabled())
        self.assertTrue(win.save_list())
        self.assertEqual([e.text for e in ElementTree.parse(config).findall("folder/Name")], ["Example"])
        win.reload()
        self.wait()
        self.assertFalse(win.packs)
        self.assertEqual(win.pages.currentIndex(), 0)

    def test_delete_in_text_fields_never_removes_packs(self):
        win = self.window
        self.drop(*(make_map(self.root / name / "Map") for name in ("Left", "Right")))
        win.listing.selectAll()
        with patch.object(win, "_confirm_removal") as ask:
            for editor in (win.name, win.search):
                editor.setFocus()
                editor.setText("test")
                editor.selectAll()
                QTest.keyClick(editor, Qt.Key.Key_Delete)
                self.assertEqual(editor.text(), "")
        ask.assert_not_called()
        self.assertEqual(len(win.packs), 2)

    def test_startup_without_game_and_invalid_xml_preserve_data(self):
        win = self.window
        with patch("bssfm.discovery.find_games", return_value=[]):
            win.startup()
            self.wait()
        self.assertTrue(win.local.isChecked())
        self.assertEqual(win.pages.currentIndex(), 0)
        target = self.game / CONFIG
        target.parent.mkdir(parents=True)
        target.write_bytes(b"<invalid>")
        win.message = lambda *args, **kwargs: NO
        self.assertFalse(win.load(self.game))
        self.assertEqual(target.read_bytes(), b"<invalid>")
        self.assertTrue(win.local.isChecked())

    def test_confirmation_buttons(self):
        win = self.window
        del win.message
        for code in (YES, NO):
            QTimer.singleShot(0, lambda: self.app.activeModalWidget().button(code).click())
            self.assertEqual(win.ask("A", "B", "C"), code == YES)

    def test_unicode_cover_and_compact_window(self):
        win = self.window
        song = make_map(self.root / "测试/Map")
        self.drop(song)
        win.resize(900, 568)
        self.app.processEvents()
        self.assertTrue(win.save_button.isVisible())
        self.assertGreater(win.table.viewport().height(), 35)
        self.assertTrue(win.name.rect().width() > 160)
        self.assertFalse(win.grab().isNull())
        for name in ("夜色 / Twilight", "中文封面 " * 40, "E" * 300):
            image = art.cover_art(name)
            self.assertEqual((image.width(), image.height()), (512, 512))
            self.assertTrue(art.png(image).startswith(b"\x89PNG"))
