"""Desktop controller. All expensive directory scans run outside the UI thread."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QItemSelectionModel, QSignalBlocker, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QInputDialog, QListWidgetItem, QMessageBox, QFileDialog, QProgressDialog,
)

from . import __version__, art, discovery, removal, theme
from .config import FolderConfig, validate_packs, write_new
from .export import UPSTREAM, ExportReport, export_favorites, export_packs, vacant
from .library import Pack, Scan, path_key, scan_pack, suggest_folders, unique_title
from .ui import Layout
from .widgets import ExportDialog, RemoveDialog

ROLE = Qt.ItemDataRole.UserRole
YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No
CANCEL = QMessageBox.StandardButton.Cancel


class Interrupted(Exception):
    pass


class Job(QThread):
    progress = Signal(str)

    def __init__(self, parent, action: Callable):
        super().__init__(parent)
        self.action = action
        self.result = None
        self.error = None
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        self.requestInterruption()

    def report(self, text):
        if self.cancelled or self.isInterruptionRequested():
            raise Interrupted
        self.progress.emit(text)

    def run(self):
        try:
            self.result = self.action(self.report)
        except Exception as exc:
            self.error = exc


class Manager(Layout):
    def __init__(self, state: Path | None = None):
        super().__init__()
        self.state = state or discovery.local_dir()
        self.settings = self.state / "settings.json"
        self.settings_data = {}
        try:
            data = json.loads(self.settings.read_text("utf-8"))
            if isinstance(data, dict):
                self.settings_data = {k: v for k, v in data.items() if isinstance(v, str)}
        except (OSError, ValueError):
            pass
        self.game: Path | None = None
        self.config: FolderConfig | None = None
        self.packs: list[Pack] = []
        self.removals: list[removal.Removal] = []
        self.job: Job | None = None
        self.detail_job: Job | None = None
        self._detail_target: Pack | None = None
        self._automatic = False
        self._closing = False
        self.auto_timer = QTimer(self, singleShot=True)
        self.auto_timer.timeout.connect(self._next_background_pack)
        self.auto_scan.setChecked(self.settings_data.get("background_scan", "on") == "on")
        self.auto_scan.toggled.connect(self.toggle_auto_scan)
        self.dirty = False
        self._full_location = ""
        self._message = ""
        self._showing_summary = False
        self._done = None
        self._startup_paths: list[Path] = []
        self.title_timer = QTimer(self, singleShot=True, interval=140)
        self.title_timer.timeout.connect(self.update_thumbnails)
        for key, callback in (("Ctrl+O", self.choose_pack), ("Ctrl+S", self.save_list),
                              ("Ctrl+E", self.export_lists), ("Ctrl+F", self.search.setFocus),
                              ("F5", self.rescan), ("F1", self.show_help)):
            QShortcut(QKeySequence(key), self, activated=callback)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self.listing, activated=self.remove_pack,
                  context=Qt.ShortcutContext.WidgetShortcut)
        self.sync_actions()

    @property
    def current(self) -> Pack | None:
        i = self.listing.currentRow()
        return self.packs[i] if 0 <= i < len(self.packs) else None

    def message(self, title, text, *, warning=False, details="", choices=None):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning if warning else QMessageBox.Icon.Information)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        if details:
            box.setDetailedText(details)
        if choices:
            for value, name in choices.items():
                box.addButton(value).setText(name)
            box.setDefaultButton(CANCEL if CANCEL in choices else NO)
        else:
            box.addButton(QMessageBox.StandardButton.Ok).setText("知道了")

        # QMessageBox can shrink translated buttons to the stylesheet minimum.
        # Measure after applying the font and padding, with room for DPI rounding.
        box.ensurePolished()
        buttons = box.buttons()
        width = max(button.sizeHint().width() for button in buttons) + 10
        for button in buttons:
            button.setMinimumWidth(width)
            if details and box.buttonRole(button) == QMessageBox.ButtonRole.ActionRole:
                # Qt restores its original ellipsis each time the details toggle.
                def update_caption(_checked=False, toggle=button):
                    toggle.setText(toggle.text().rstrip(".…"))

                update_caption()
                button.clicked.connect(update_caption)
        try:
            return box.exec()
        finally:
            box.deleteLater()

    def ask(self, title: str, prompt: str, confirm: str) -> bool:
        return self.message(title, prompt, choices={YES: confirm, NO: "取消"}) == YES

    def note(self, text: str):
        self._showing_summary = False
        self._message = text
        self.status.setToolTip(text)
        self._elide()

    def _elide(self):
        for item, text, mode in (
            (self.location_path, self._full_location, Qt.TextElideMode.ElideMiddle),
            (self.status, self._message, Qt.TextElideMode.ElideRight),
        ):
            item.setText(item.fontMetrics().elidedText(text, mode, max(60, item.width()-3)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_message"):
            self._elide()

    def sync_actions(self):
        busy = self.job is not None
        self.pc.setChecked(self.game is not None)
        self.local.setChecked(self.game is None)
        self.dirty_badge.setVisible(self.dirty)
        self.workspace.setEnabled(not busy)
        self.playlists.setEnabled(bool(self.packs) and not busy)
        self.favorites.setEnabled(not busy)
        self.save_button.setEnabled(self.config is not None and not busy and (bool(self.packs) or self.dirty))
        self.pages.setCurrentIndex(1 if self.packs else 0)
        self.pack_count.setText(str(len(self.packs)))
        self.setWindowTitle(("• " if self.dirty else "") + "Beat Saber 曲包管理器")
        QTimer.singleShot(0, self._elide)

    def changed(self):
        if not self.dirty:
            self.dirty = True
            self.sync_actions()
        self.note("列表有未保存的更改")

    def start_job(self, message, action, done, *, can_cancel=True):
        if self.job:
            return
        self._cancel_details()
        self.job = Job(self, action)
        self.scan_progress.hide()
        self.job.progress.connect(self.note)
        self.job.finished.connect(self.finish_job)
        self._done = done
        self.stop.setVisible(can_cancel)
        self.sync_actions()
        self.note(message)
        self.job.start()

    def cancel_job(self):
        if self.job:
            self.job.cancel()
            self.note("正在取消…")

    def finish_job(self):
        job, done = self.job, self._done
        job.wait()
        self.job = self._done = None
        job.deleteLater()
        self.stop.hide()
        self.sync_actions()
        if job.cancelled or isinstance(job.error, Interrupted):
            self.note("操作已取消")
        elif job.error:
            self.note("操作未完成")
            self.message("操作未完成", str(job.error), warning=True)
        else:
            done(job.result)
        self._schedule_background(150)

    def startup(self, game: Path | None = None, local=False, paths=()):
        self._startup_paths = list(paths)
        if game:
            if not self.load(game):
                self.load(None)
        elif local or self.settings_data.get("mode") == "local":
            self.load(None)
        else:
            self.detect(initial=True)

    def _remember(self, **settings):
        self.settings_data.update(settings)
        try:
            self.state.mkdir(parents=True, exist_ok=True)
            self.settings.write_text(json.dumps(self.settings_data, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
        except OSError:
            self.note("当前设置仅在本次运行中有效")

    def can_leave(self) -> bool:
        if self.job:
            return False
        if not self.dirty:
            return True
        choice = self.message("列表尚未保存", "离开前要保存当前曲包列表吗？",
                              choices={YES: "保存", NO: "放弃更改", CANCEL: "取消"})
        return choice == NO or (choice == YES and self.save_list())

    def closeEvent(self, event):
        if self.job:
            self.note("正在处理，请等待完成或取消扫描后再退出")
            event.ignore()
        elif self.can_leave():
            self._cancel_details()
            if self.detail_job and not self.detail_job.wait(1500):
                self.note("正在停止歌曲读取，请稍后再退出")
                event.ignore()
            else:
                self._closing = True
                event.accept()
        else:
            event.ignore()

    def detect(self, _checked=False, *, initial=False):
        if self.job:
            return
        last = self.settings_data.get("game")
        self.start_job("正在查找 Steam 和 Oculus 游戏目录…",
                       lambda report: discovery.find_games(Path(last) if last else None),
                       lambda found: self._found(found, initial), can_cancel=False)

    def _found(self, found: list[Path], initial: bool):
        if not found:
            if initial:
                self.load(None)
            else:
                self.note("未检测到游戏，请手动选择目录")
                self.choose_game()
            return
        game = found[0]
        if len(found) > 1 and not initial:
            value, ok = QInputDialog.getItem(self, "游戏目录", "选择要管理的游戏", list(map(str, found)), 0, False)
            if not ok:
                self.sync_actions()
                return
            game = Path(value)
        if not self.load(game, remember=not initial) and initial:
            self.load(None)

    def choose_game(self):
        if self.job:
            return
        start = str(self.game or self.settings_data.get("game", ""))
        chosen = QFileDialog.getExistingDirectory(self, "选择包含 Beat Saber.exe 的游戏目录", start)
        if chosen:
            self.load(Path(chosen), remember=True)
        self.sync_actions()

    def switch_pc(self):
        if self.game is None:
            self.detect()
        self.sync_actions()

    def switch_local(self):
        if self.game is not None:
            self.load(None, remember=True)
        self.sync_actions()

    def reload(self):
        self.load(self.game)

    def load(self, game: Path | None, *, remember=False) -> bool:
        if self.job:
            return False
        if game:
            game = game.absolute()
            if not discovery.valid_game(game):
                self.message("游戏目录无效", "所选目录中没有找到 Beat Saber.exe 或 SongCore 配置。", warning=True)
                return False
        if not self.can_leave():
            return False
        dest = game / discovery.CONFIG if game else self.state / "folders.xml"
        try:
            config = FolderConfig(dest, game or self.state)
        except (ValueError, OSError) as exc:
            self.message("无法载入列表", f"{dest}\n\n{exc}", warning=True)
            return False
        self._cancel_details()
        self.config = config
        self.removals.clear()
        self.game = game
        self.packs = list(config.packs)
        self.dirty = False
        if remember:
            self._remember(**({"mode": "pc", "game": str(game)} if game else {"mode": "local"}))
        self.location_kind.setText("游戏目录" if game else "本地列表")
        self.location_icon.setPixmap(art.glyph("monitor" if game else "folder", theme.TEAL).pixmap(20, 20))
        self._full_location = str(game) if game else "可直接导出歌单和收藏，保存列表不会修改游戏。"
        self.location_path.setToolTip(str(dest))
        self._refresh_mod_status()
        self.rebuild(0)
        self.summary("已载入曲包列表" if self.packs else "可拖入曲包文件夹，或直接导出收藏")
        if self._startup_paths:
            paths, self._startup_paths = self._startup_paths, []
            self.add_paths(paths)
        return True

    def _refresh_mod_status(self) -> tuple[str, str]:
        self.mod_badge.setVisible(self.game is not None)
        if self.game is None:
            return "ok", ""
        level, detail = discovery.mod_status(self.game)
        self.mod_badge.setText(detail)
        self.mod_badge.setObjectName(level)
        self.mod_badge.setToolTip(
            "在当前游戏目录找到了 SongCore.dll 和 folders.xml。实际加载情况请在游戏内确认。"
            if level == "ok" else
            "请检查当前游戏目录下的 SongCore.dll 和 folders.xml。配置读取失败的提示来自 Logs/_latest.log。")
        self.mod_badge.style().unpolish(self.mod_badge)
        self.mod_badge.style().polish(self.mod_badge)
        return level, detail

    def _cover(self, pack: Pack) -> tuple[QImage, str]:
        if not pack.auto_cover and pack.cover:
            try:
                return art.read_cover(pack.cover), str(pack.cover)
            except ValueError:
                return art.cover_art(pack.name), "自选封面无法读取，当前显示预览。点击更换或选择自动。"
        if pack.auto_cover:
            return art.cover_art(pack.name), "随名称生成。点击或拖入 JPG、PNG 更换封面。"
        return art.logo(), "未设置封面。点击更换或选择自动。"

    def update_thumbnails(self):
        pack = self.current
        if not pack:
            return
        img, info = self._cover(pack)
        self.cover.setPixmap(art.rounded(img, 138, 10))
        self.cover.setToolTip(info)
        item = self.listing.currentItem()
        if item:
            item.setData(Qt.ItemDataRole.DecorationRole, art.rounded(img, 46, 7))
            item.setToolTip(f"{pack.name}\n{pack.path}")

    def rebuild(self, row: int):
        with QSignalBlocker(self.listing):
            self.listing.clear()
            for pack in self.packs:
                item = QListWidgetItem()
                item.setData(ROLE, pack)
                item.setData(Qt.ItemDataRole.DecorationRole, art.rounded(self._cover(pack)[0], 46, 7))
                item.setData(Qt.ItemDataRole.AccessibleTextRole, pack.name)
                item.setToolTip(f"{pack.name}\n{pack.path}")
                self.listing.addItem(item)
            if self.packs:
                self.listing.setCurrentRow(max(0, min(len(self.packs)-1, row)))
        self.sync_actions()
        self.on_selected(self.listing.currentRow(), browse=False)
        self.sync_pack_actions()
        # Let the list paint before any filesystem work, including the first pack.
        self._schedule_background(150)

    def toggle_pack_selection(self):
        if len(self.listing.selectedIndexes()) == self.listing.count():
            self.listing.clearSelection()
        else:
            self.listing.selectAll()
        self.listing.setFocus()

    def sync_pack_actions(self):
        selected = self.listing.selectedIndexes()
        count = len(selected)
        active = self.listing.currentIndex()
        # Ctrl-click can deselect the current row without moving keyboard focus.
        if selected and active not in selected:
            nearest = min(selected, key=lambda index: abs(index.row() - active.row()))
            self.listing.setCurrentRow(nearest.row(), QItemSelectionModel.SelectionFlag.NoUpdate)
        row = self.listing.currentRow()
        self.up.setEnabled(count == 1 and row > 0)
        self.down.setEnabled(count == 1 and row < len(self.packs) - 1)
        self.up.setVisible(count <= 1)
        self.down.setVisible(count <= 1)
        self.select_all_button.setVisible(len(self.packs) > 1)
        all_selected = count > 0 and count == len(self.packs)
        self.select_all_button.setText("取消全选" if all_selected else "全选")
        self.select_all_button.setToolTip(
            "清除当前选择" if all_selected else "全选曲包  Ctrl+A\nCtrl 多选，Shift 连选")
        self.remove_button.setEnabled(count > 0)
        self.remove_button.setText(f"移除 ({count})" if count > 1 else "移除")

    def on_selected(self, index, *, browse=True):
        if self.title_timer.isActive():
            self.title_timer.stop()
            for i, entry in enumerate(self.packs):
                item = self.listing.item(i)
                if item and item.toolTip() != f"{entry.name}\n{entry.path}":
                    item.setToolTip(f"{entry.name}\n{entry.path}")
                    item.setData(Qt.ItemDataRole.DecorationRole, art.rounded(self._cover(entry)[0], 46, 7))
        pack = self.current
        if (self._detail_target and self._detail_target is not pack
                and (not self._automatic or self._detail_target not in self.packs)):
            self._cancel_details()
        if not pack:
            self.model.refresh(None)
            return
        self.name.setText(pack.name)
        self.path_field.setText(str(pack.path))
        self.path_field.setToolTip(str(pack.path))
        self.path_field.setCursorPosition(0)
        with QSignalBlocker(self.mode):
            self.mode.setCurrentIndex(pack.mode)
        self.wip.setChecked(pack.wip)
        self.wip.setEnabled(pack.mode == 2)
        self.cache_zips.setChecked(pack.cache_zips)
        self.update_thumbnails()
        with QSignalBlocker(self.search):
            self.search.clear()
        self.show_tracks()
        if browse:
            self.browse_item(self.listing.currentItem())

    def browse_item(self, item):
        if item and item.isSelected() and len(self.listing.selectedIndexes()) == 1:
            self.browse_current()

    def filter_tracks(self, query):
        if query and self.current and self.current.scan is None:
            self.browse_current()
        else:
            self.show_tracks()

    def show_tracks(self):
        pack = self.current
        if not pack:
            return
        query = self.search.text()
        scan = pack.scan
        self.model.refresh(scan, query)
        loading = self._detail_target is pack
        self.track_pages.setCurrentIndex(0 if scan is None else 1)
        self.song_count.setVisible(scan is not None)
        self.song_count.setText(f"{len(scan.songs)} 首" if scan is not None else "")
        self.read_tracks.setEnabled(not loading)
        self.read_tracks.setText("正在读取歌曲…" if loading else "查看歌曲明细")
        if loading:
            hint = "正在读取当前曲包，可随时切换到其他曲包。"
        elif scan is None:
            hint = "点击左侧曲包或按 F5 读取歌曲。"
        elif query:
            hint = f"找到 {len(self.model.rows)} 项"
        elif scan.archives:
            hint = f"另有 {scan.archives} 个 ZIP，导出歌单前请先解压。"
        elif not self.model.rows:
            hint = "未找到歌曲，请检查每首歌的子文件夹内是否含有 Info.dat。"
        elif scan.issues or any(song.warning for song in scan.songs):
            warnings = sum(bool(song.warning) for song in scan.songs)
            hint = f"跳过 {len(scan.issues)} 项，{warnings} 项需检查。将鼠标悬停在对应行可查看原因。"
        else:
            hint = ("双击歌曲打开所在目录，悬停可查看歌曲 ID。" if scan.songs and scan.songs[0].digest
                    else "双击歌曲打开所在目录。导出歌单时计算歌曲 ID 并去重。")
        self.table_hint.setText(hint)

    def open_song(self, index):
        path = self.model.rows[index.row()][5]
        if path.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def rename_pack(self, value: str):
        if self.current:
            self.current.name = value
            self.listing.currentItem().setData(Qt.ItemDataRole.AccessibleTextRole, value)
            self.listing.viewport().update()
            self.title_timer.start()
            self.changed()

    def update_options(self):
        pack = self.current
        if pack:
            pack.mode = self.mode.currentIndex()
            self.wip.setEnabled(pack.mode == 2)
            pack.wip = self.wip.isChecked()
            pack.cache_zips = self.cache_zips.isChecked()
            self.changed()

    def choose_cover(self):
        if self.current and not self.job:
            name, _ = QFileDialog.getOpenFileName(self, "选择封面", str(self.current.path),
                                                   "封面图片 (*.png *.jpg *.jpeg)")
            if name:
                self.set_cover(Path(name))

    def set_cover(self, path: Path):
        if not self.current:
            self.note("请先选择一个曲包，再拖入封面")
            return
        try:
            art.read_cover(path)
        except ValueError as exc:
            self.message("无法使用图片", str(exc), warning=True)
            return
        self.current.cover = path.absolute()
        self.current.auto_cover = False
        self.update_thumbnails()
        self.changed()

    def auto_cover(self):
        if self.current:
            self.current.cover = None
            self.current.auto_cover = True
            self.update_thumbnails()
            self.changed()

    def choose_pack(self):
        if self.job:
            return
        path = QFileDialog.getExistingDirectory(self, "添加已解压的曲包目录", self.settings_data.get("last", ""))
        if path:
            self._remember(last=str(Path(path).parent))
            self.add_paths([Path(path)])

    def add_paths(self, paths: list[Path]):
        if self.job or not paths:
            return
        taken = {path_key(pack.path) for pack in self.packs}
        names = [pack.name for pack in self.packs]

        def work(progress):
            pending, errors = [], []
            for source in paths:
                progress(f"识别曲包  ·  {source.name}")
                try:
                    suggestions = suggest_folders(source)
                except (ValueError, OSError) as exc:
                    errors.append(str(exc))
                    continue
                for folder in suggestions:
                    key = path_key(folder)
                    if key in taken:
                        errors.append(f"目录已添加，已跳过  {folder}")
                        continue
                    taken.add(key)
                    name = unique_title(folder.name, names)
                    names.append(name)
                    # Preview only the newly focused pack, even for a multi-folder drop.
                    scan = None if pending else scan_pack(folder, progress, with_hash=False)
                    try:
                        zipped = bool(scan.archives) if scan else any(
                            f.suffix.lower() == ".zip" and f.is_file() for f in folder.iterdir())
                    except OSError:
                        zipped = False
                    pack = Pack(name, folder, cache_zips=zipped, scan=scan)
                    pending.append(pack)
            return pending, errors

        def done(result):
            pending, errors = result
            if pending:
                first = len(self.packs)
                self.packs.extend(pending)
                self.changed()
                self.rebuild(first)
                self.summary(f"添加了 {len(pending)} 个曲包")
            if errors:
                self.note(errors[0])
                if len(errors) > 1:
                    self.message("部分目录未添加", f"已添加 {len(pending)} 个，跳过 {len(errors)} 个。",
                                 details="\n".join(errors))
        self.start_job("正在识别曲包目录…", work, done)

    def move_pack(self, step):
        selected = self.listing.selectedIndexes()
        if self.job or len(selected) != 1:
            return
        i = selected[0].row()
        if 0 <= i + step < len(self.packs):
            self.packs.insert(i + step, self.packs.pop(i))
            self.changed()
            self.rebuild(i + step)

    def _confirm_removal(self, packs: list[Pack]) -> tuple[bool, bool] | None:
        dialog = RemoveDialog(self, packs)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                return dialog.delete_covers.isChecked(), dialog.delete_songs.isChecked()
            return None
        finally:
            dialog.deleteLater()

    def remove_pack(self):
        rows = sorted(index.row() for index in self.listing.selectedIndexes())
        if self.job or not rows:
            return
        selected = [self.packs[i] for i in rows]
        options = self._confirm_removal(selected)
        if options is None:
            return

        def finish(scans):
            for pack, scan in scans:
                pack.scan = scan
            self.removals.extend(removal.Removal(pack, *options) for pack in selected)
            for row in reversed(rows):
                self.packs.pop(row)
            self.changed()
            self.rebuild(rows[0])
            hint = "保存列表时将确认文件清理范围" if any(options) else "点击「保存列表」后生效"
            self.note(f"已移除 {len(rows)} 个曲包，{hint}")

        # Capture only songs present at removal, never files added while awaiting save.
        unread = [p for p in selected if options[1] and p.scan is None]
        if unread:
            self.start_job("正在核对选中曲包的歌曲…",
                           lambda report: [(p, scan_pack(p.path, report, with_hash=False)) for p in unread],
                           finish)
        else:
            finish([])

    def replace_path(self):
        pack = self.current
        if not pack:
            return
        selected = QFileDialog.getExistingDirectory(self, "更改曲包目录", str(pack.path))
        if not selected:
            return
        folder = Path(selected).absolute()
        if any(p is not pack and path_key(folder) == path_key(p.path) for p in self.packs):
            self.message("重复目录", "这个目录已被其他曲包使用。", warning=True)
            return
        self._cancel_details()
        pack.path, pack.scan = folder, None
        self.on_selected(self.listing.currentRow(), browse=False)
        self.changed()
        self.rescan()

    def summary(self, message):
        if self.packs:
            message += f"    ·    共 {len(self.packs)} 个曲包"
            if all(p.scan is not None for p in self.packs):
                message += f"，{sum(len(p.scan.songs) for p in self.packs)} 首歌曲"
        self.note(message)
        self._showing_summary = True

    def toggle_auto_scan(self, enabled: bool):
        self._remember(background_scan="on" if enabled else "off")
        if not enabled and self._automatic:
            self._cancel_details()
        self._schedule_background()

    def _schedule_background(self, delay=0):
        """Use the live list as the queue, so removed or completed packs drop out."""
        self.auto_timer.stop()
        self.listing.itemDelegate().reading = self._detail_target
        self.listing.viewport().update()
        total = len(self.packs)
        loaded = sum(p.scan is not None for p in self.packs)
        pending = (self.auto_scan.isChecked() and not self._closing and not self.job
                   and loaded < total)
        self.scan_progress.setVisible(pending)
        if pending:
            self.scan_progress.setText(f"后台扫描  {loaded} / {total}")
            self.scan_progress.setToolTip(f"已读取 {loaded} 个曲包，共 {total} 个。点击曲包可优先读取。")
            if not self.detail_job and not self._detail_target:
                self.auto_timer.start(delay)

    def _next_background_pack(self):
        if self._closing or not self.auto_scan.isChecked() or self.job or self.detail_job:
            return
        pack = self.current
        if not pack or pack.scan is not None:
            pack = next((p for p in self.packs if p.scan is None), None)
        if pack:
            self._detail_target = pack
            self._automatic = True
            if pack is self.current:
                self.show_tracks()
            self._start_details()

    def _cancel_details(self):
        self.auto_timer.stop()
        target = self._detail_target
        self._automatic = False
        self._detail_target = None
        if self.detail_job:
            self.detail_job.cancel()
            self.listing.itemDelegate().reading = None
            self.listing.viewport().update()
            if target is self.current:
                self.show_tracks()

    def browse_current(self, *, refresh=False):
        pack = self.current
        if self.job or not pack or (pack.scan is not None and not refresh):
            return
        self._automatic = False
        if self._detail_target is pack:
            return
        self._detail_target = pack
        self.show_tracks()
        if self.detail_job:
            # Keep one reader. A rapid series of clicks only queues the latest pack.
            self.detail_job.cancel()
            self._schedule_background()
        else:
            self._start_details()

    def _start_details(self):
        folder = self._detail_target.path
        self.detail_job = Job(self, lambda report: scan_pack(folder, report, with_hash=False))
        self.detail_job.finished.connect(self._finish_details)
        self._schedule_background()
        self.detail_job.start(QThread.Priority.LowPriority if self._automatic else QThread.Priority.NormalPriority)

    def _finish_details(self):
        job = self.detail_job
        job.wait()
        job.deleteLater()
        self.detail_job = None
        pack = self._detail_target
        if job.cancelled:
            if pack is not None and not self._closing:
                self._start_details()
            else:
                self._schedule_background()
            return
        automatic = self._automatic
        self._automatic = False
        self._detail_target = None
        if pack in self.packs:
            if job.error:
                # A failed background read must not retry endlessly.
                pack.scan = Scan(issues=[(pack.path, f"无法读取歌曲，{job.error}")])
            else:
                pack.scan = job.result
            if not automatic:
                self.summary(f"已读取「{pack.name}」" if not job.error else "歌曲读取失败")
            elif self._showing_summary and all(p.scan is not None for p in self.packs):
                self.summary("后台扫描完成")
            if pack is self.current:
                self.show_tracks()
        self._schedule_background()

    def rescan(self):
        self.browse_current(refresh=True)

    def dragEnterEvent(self, event):
        if not self.job and event.mimeData().hasUrls() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.job:
            return
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if not paths:
            return
        event.acceptProposedAction()
        first = paths[0]
        if first.suffix.lower() in {".jpg", ".jpeg", ".png"} and first.is_file():
            point = self.listing.viewport().mapFrom(self, event.position().toPoint())
            index = self.listing.indexAt(point)
            if index.isValid():
                self.listing.setCurrentRow(index.row())
            self.set_cover(first)
        elif first.name.casefold() == "playerdata.dat" and first.is_file():
            self.export_likes(save=first)
        elif first.name.casefold() == discovery.GAME_EXE.casefold() and first.is_file():
            self.load(first.parent, remember=True)
        elif len(paths) == 1 and discovery.valid_game(first):
            self.load(first, remember=True)
        else:
            self.add_paths(paths)

    def _file_progress(self, title, total, action):
        bar = QProgressDialog(title, "", 0, total + 1, self)
        bar.setWindowTitle("清理曲包文件")
        bar.setWindowModality(Qt.WindowModality.WindowModal)
        bar.setCancelButton(None)
        bar.setMinimumDuration(400)
        bar.setValue(0)
        try:
            return action(bar.setValue)
        finally:
            bar.reset()
            bar.deleteLater()

    def _confirm_cleanup(self) -> removal.Plan | None:
        if not any(r.covers or r.songs for r in self.removals):
            return removal.Plan()
        count = sum(int(r.covers) + (len(r.pack.scan.songs) if r.songs and r.pack.scan else 0)
                    for r in self.removals)
        plan = self._file_progress("正在核对要清理的文件…", count,
                                   lambda report: removal.prepare(self.removals, self.packs, report))
        choices = {}
        if plan.targets:
            choices[YES] = "保存并清理"
            text = f"确认保存列表，并将以下内容移至回收站？\n\n{plan.summary}\n\n请展开详情核对文件路径。"
        else:
            text = "没有可清理的文件。可以只保存列表，保留原文件。"
        if plan.skipped:
            text += f"\n已跳过 {len(plan.skipped)} 项，可在详情中查看原因。"
        choices.update({NO: "仅保存列表", CANCEL: "取消"})
        result = self.message("确认清理曲包文件", text, warning=True, details=plan.details, choices=choices)
        if result == YES:
            return plan
        return removal.Plan() if result == NO else None

    def save_list(self) -> bool:
        if self.job or not self.config:
            return False
        try:
            validate_packs(self.packs)
            level, reason = self._refresh_mod_status()
            if level != "ok":
                if not self.ask("请检查 SongCore", f"{reason}。仍要将列表写入游戏目录吗？\n"
                                "请在重新启动游戏后确认曲包是否生效。", "仍然保存"):
                    return False
            missing = [p.name for p in self.packs if not p.path.is_dir() or
                       (p.cover and not p.auto_cover and not p.cover.is_file())]
            if missing and not self.ask("部分文件不可用", "以下曲包的目录或封面不存在，需要保留这些路径吗？\n"
                                        + "\n".join(missing[:12]), "保留并保存"):
                return False
            plan = self._confirm_cleanup()
            if plan is None:
                return False
            backup = self.config.save(self.packs, lambda title: art.png(art.cover_art(title)))
            if level != "ok":
                # Saving may have created the missing folders.xml.
                self._refresh_mod_status()
        except (ValueError, OSError) as exc:
            self.message("列表未保存", str(exc), warning=True)
            return False
        self.removals.clear()
        self.dirty = False
        self.sync_actions()
        text = "已保存，重新启动游戏后生效" if self.game else "已保存到本地列表"
        if plan.targets:
            failures = self._file_progress("正在移至回收站…", len(plan.targets),
                                           lambda report: removal.execute(plan, self.packs, report))
            text += f"  ·  已移至回收站 {len(plan.targets) - len(failures)} 项"
            if failures:
                text += f"  ·  未清理 {len(failures)} 项"
                self.message("列表已保存，部分文件未清理", text, details="\n".join(failures), warning=True)
        self.note(text + ("  ·  已备份旧配置" if backup else ""))
        self.status.setToolTip(f"{self.config.path}" + (f"\n备份文件  {backup}" if backup else ""))
        return True

    def _dialog(self, save: Path | None = None) -> ExportDialog:
        author = self.settings_data.get("author", discovery.playlist_author(self.game))
        default = self.game / "Playlists" if self.game and save is None else Path.home() / "Documents"
        location = Path(self.settings_data.get("favorites" if save else "playlists", str(default)))
        return ExportDialog(self, location, author, self.game is None, save=save, pack_count=len(self.packs))

    def _report(self, report: ExportReport, location: Path, copying=False):
        if report.scans:
            for pack, scan in report.scans.items():
                pack.scan = scan
            self.listing.viewport().update()
            self.show_tracks()
        result = f"已导出 {len(report.files)} 份歌单，共 {report.total} 首歌曲"
        if copying:
            result += f"\n已复制 {report.copied} 首收藏的本地文件"
        if report.notes:
            result += f"\n有 {len(report.notes)} 条提示，可展开详情查看"
        self.note(result.splitlines()[0])
        details = "\n".join([str(p) for p in report.files] + report.notes)
        if report.files:
            which = self.message("导出完成", f"{result}\n\n{location}", details=details,
                                 choices={YES: "打开目录", NO: "完成"})
            if which == YES:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(location)))
        else:
            self.message("没有可导出的歌单", "\n".join(report.notes[:4]) or "请检查曲包目录。", warning=True,
                         details=details)

    def export_lists(self):
        if self.job or not self.packs:
            return
        dialog = self._dialog()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        packs = [self.current] if dialog.scope.currentIndex() else self.packs
        directory, author = dialog.output.path(), dialog.author.text()
        try:
            validate_packs(packs)
            images = {}
            for pack in packs:
                if pack.auto_cover:
                    images[pack] = art.png(art.cover_art(pack.name))
                elif pack.cover:
                    images[pack] = art.png(art.read_cover(pack.cover))
                else:
                    images[pack] = None
        except (ValueError, OSError) as exc:
            self.message("无法导出", str(exc), warning=True)
            return
        ascii_names = dialog.ascii.isChecked()
        self._remember(author=author, playlists=str(directory))
        self.start_job("正在导出歌单…",
                       lambda progress: export_packs(packs, directory, author, images, ascii_names, progress),
                       lambda result: self._report(result, directory), can_cancel=False)

    def export_likes(self, _checked=False, *, save: Path | None = None):
        if self.job:
            return
        dialog = self._dialog(save or discovery.player_data())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        directory, author = dialog.output.path(), dialog.author.text()
        save = dialog.player.path()
        copy_files, ascii_names = dialog.copy.isChecked(), dialog.ascii.isChecked()
        game, folders = self.game, [p.path for p in self.packs]
        image = art.png(art.cover_art("我的收藏"))
        self._remember(author=author, favorites=str(directory))
        self.start_job("正在读取存档…",
                       lambda progress: export_favorites(save, directory, game, folders, author, image,
                                                         copy_files, ascii_names, progress),
                       lambda result: self._report(result, directory, copy_files), can_cancel=False)

    def show_help(self):
        path = str(self.config.path) if self.config else "尚未载入"
        source = Path(__file__).resolve().parents[1] / "BSSFM-Python-source.zip"
        choices = {YES: "查看原项目", NO: "关闭"}
        if source.is_file():
            choices[QMessageBox.StandardButton.Save] = "导出源码"
        choice = self.message(f"Beat Saber 曲包管理器  v{__version__}",
                     "PC 游戏\n安装 SongCore，启动一次游戏并退出。选择游戏目录，拖入已解压的曲包，"
                     "点击「保存列表」。请勿移动原歌曲文件夹。旧配置备份在同级 Backups 文件夹。\n\n"
                     "本地 / Quest\n曲包列表单独保存在本机。导出 .bplist 后复制到对应平台的歌单目录。"
                     "歌单不含音频。导出收藏时可以另行复制本地已找到的歌曲。\n\n"
                     "歌曲明细\n开启「自动扫描」后，程序会在后台逐个读取曲包，点击曲包可优先查看。"
                     "关闭后按需读取，已读明细会保留到本次退出。按 F5 可刷新当前曲包。"
                     "导出歌单时会重新读取谱面、计算歌曲 ID 并去重。\n\n"
                     "快捷操作\n拖入图片更换封面，拖入 PlayerData.dat 导出收藏。\n"
                     "按住 Ctrl 多选，Shift 连选，Ctrl+A 全选，Delete 移除。\n"
                     "默认保留全部文件。勾选删除选项后，保存列表时会再确认移至回收站的文件。\n"
                     "Ctrl+O 添加曲包    Ctrl+S 保存    Ctrl+E 导出    F5 刷新\n\n"
                     f"当前配置\n{path}\n\n原项目作者 WGzeyu   ·   Python 重写版  AGPL-3.0\n{UPSTREAM}",
                     choices=choices)
        if choice == YES:
            QDesktopServices.openUrl(QUrl(UPSTREAM))
        elif choice == QMessageBox.StandardButton.Save:
            directory = QFileDialog.getExistingDirectory(self, "选择源码保存目录")
            if directory:
                try:
                    target = vacant(Path(directory), source.stem, source.suffix)
                    write_new(target, source.read_bytes())
                    self.note(f"已导出源码  ·  {target}")
                except OSError as exc:
                    self.message("源码导出失败", str(exc), warning=True)
