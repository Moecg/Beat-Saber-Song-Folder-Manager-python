"""Start the desktop app with Python 3.12 or with the standalone Windows build."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def create_app():
    from PySide6.QtCore import QLibraryInfo, QTranslator
    from PySide6.QtWidgets import QApplication
    from bssfm.art import init_fonts
    from bssfm.theme import apply_theme

    app = QApplication([sys.argv[0]])
    app.setApplicationName("Beat Saber 曲包管理器")
    apply_theme(app)
    init_fonts(app)
    translation = QTranslator(app)
    if translation.load("qtbase_zh_CN", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translation)
    return app


def self_test(app) -> int:
    """Offline packaged-build smoke test. Never load a live game or user profile."""
    import json
    from tempfile import TemporaryDirectory
    from time import monotonic
    from xml.etree import ElementTree

    from PySide6.QtCore import QEventLoop, QTimer
    from bssfm.config import FolderConfig
    from bssfm.discovery import CONFIG, GAME_EXE
    from bssfm.window import Manager
    from bssfm.export import export_favorites, export_packs
    from bssfm.library import Pack
    from bssfm.art import cover_art, png, read_cover

    if getattr(sys, "frozen", False):
        from zipfile import ZipFile
        with ZipFile(Path(__file__).parent / "BSSFM-Python-source.zip") as source:
            if source.testzip() is not None or not {"main.py", "BSSFM.spec"}.issubset(source.namelist()):
                return 5
        if app.translate("QPlatformTheme", "Cancel") != "取消":
            return 8
    with TemporaryDirectory() as directory:
        temp = Path(directory)
        (temp / GAME_EXE).touch()
        (temp / "Plugins").mkdir()
        (temp / "Plugins/SongCore.dll").touch()
        config = temp / CONFIG
        config.parent.mkdir(parents=True)
        config.write_bytes(b"<folders/>")
        (temp / "Logs").mkdir()
        (temp / "Logs/_latest.log").write_bytes(b"[INFO | SongCore] Loaded 1 new songs (1) in CustomLevels")
        song = temp / "Example Pack/Map"
        song.mkdir(parents=True)
        info = {"_songName": "Test", "_difficultyBeatmapSets": [
            {"_difficultyBeatmaps": [{"_beatmapFilename": "Expert.dat"}]}]}
        (song / "Info.dat").write_text(json.dumps(info), encoding="utf-8")
        (song / "Expert.dat").write_bytes(b"{}")
        window = Manager(temp / "profile")
        window.show()
        window.startup(game=temp, paths=[song.parent])

        def wait_for_reads():
            deadline = monotonic() + 20
            while window.job or window.detail_job or window.auto_timer.isActive():
                if monotonic() > deadline:
                    for task in (window.job, window.detail_job):
                        if task:
                            task.cancel()
                            task.wait()
                    return False
                app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
            return True

        if not wait_for_reads():
            return 2
        if not window.current or window.model.rowCount() != 1 or not window.save_list():
            return 3
        window.reload()
        if (not window.auto_scan.isChecked() or not window.auto_timer.isActive()
                or window.job or window.detail_job or window.current.scan is not None):
            wait_for_reads()
            return 12
        if (not wait_for_reads() or window.model.rowCount() != 1
                or window.current.scan.songs[0].digest):
            return 13
        window.auto_scan.click()
        window.reload()
        if window.auto_timer.isActive() or window.current.scan is not None:
            return 14
        window.read_tracks.click()
        if not wait_for_reads() or window.model.rowCount() != 1:
            return 15
        if (window.mod_badge.text() != "SongCore 已安装"
                or window.palette().window().color().lightness() < 220):
            return 7
        packs = FolderConfig(config, temp).packs
        artwork = cover_art(packs[0].name)
        image = png(artwork)
        cover = Path(ElementTree.parse(config).findtext("folder/ImagePath"))
        if (cover.parent != temp / "UserData/Beat-Saber-Song-Folder-Manager"
                or not packs[0].auto_cover or cover.read_bytes() != image):
            return 6
        jpeg = temp / "自选封面.jpg"
        if not artwork.save(str(jpeg), "JPEG") or any(
                read_cover(path).size() != artwork.size() for path in (jpeg, cover)):
            return 9
        result = export_packs(packs, temp, "", {packs[0]: image})
        if not result.files or result.total != 1 or window.grab().isNull():
            return 4
        # A fixed favorite for the synthetic Info.dat + Expert.dat above
        # checks ID compatibility independently of the packaged hash backend.
        save = temp / "PlayerData.dat"
        favorite = "custom_level_DCFF2C61EDB660FCF2FB8923C763D4A7B7555EDD"
        save.write_text(json.dumps({"favoritesLevelIds": [favorite]}), encoding="utf-8")
        likes = export_favorites(save, temp, temp, [song.parent], "", image, copy_files=True)
        if likes.copied != 1 or not likes.files or likes.notes:
            return 10
        # Exercise batch removal on the temporary list without touching a user profile.
        window.packs.append(Pack("Second pack", temp / "Second pack"))
        window.rebuild(0)
        window.listing.selectAll()

        def confirm_list_only():
            dialog = app.activeModalWidget()
            if dialog.delete_covers.isChecked() or dialog.delete_songs.isChecked():
                dialog.reject()
            else:
                dialog.accept()

        QTimer.singleShot(0, confirm_list_only)
        window.remove_button.click()
        if (window.packs or not window.dirty or not window.save_list()
                or FolderConfig(config, temp).packs or not cover.is_file() or not (song / "Info.dat").is_file()):
            return 11
        window.close()
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Beat Saber 曲包管理器")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--game", type=Path, help="指定 PC 游戏根目录")
    mode.add_argument("--local", action="store_true", help="直接进入本地 / Quest 模式")
    mode.add_argument("--self-test", action="store_true", help="在临时目录验证桌面程序并退出")
    parser.add_argument("folders", nargs="*", type=Path, help="启动后添加的曲包目录")
    args = parser.parse_args()
    if args.self_test:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = create_app()
    if args.self_test:
        return self_test(app)

    from PySide6.QtCore import QTimer
    from bssfm.window import Manager
    window = Manager()
    area = app.primaryScreen().availableGeometry()
    window.resize(min(window.width(), area.width() - 30), min(window.height(), area.height() - 55))
    window.show()
    QTimer.singleShot(0, lambda: window.startup(args.game, args.local, args.folders))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
