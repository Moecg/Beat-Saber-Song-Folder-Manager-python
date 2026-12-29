"""Small, reusable Qt views for the desktop manager."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
    QStyle, QStyledItemDelegate, QVBoxLayout, QWidget,
)

from . import art, theme
from .library import Pack, Scan


def label(text: str, kind: str = "") -> QLabel:
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setObjectName(kind)
    return item


def button(text: str, slot=None, kind: str = "", icon: str = "", height: int = 36,
           tip: str = "") -> QPushButton:
    item = QPushButton(text)
    item.setObjectName(kind)
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    item.setFixedHeight(height)
    if icon:
        color = {"primary": "#ffffff", "danger": theme.DANGER}.get(kind, theme.MUTED)
        glyph = art.glyph(icon, color)
        glyph.addPixmap(art.glyph(icon, theme.DISABLED).pixmap(72, 72), QIcon.Mode.Disabled)
        item.setIcon(glyph)
        item.setIconSize(QSize(18, 18))
    if slot:
        item.clicked.connect(slot)
    if tip:
        item.setToolTip(tip)
        item.setAccessibleName(tip)
    if not text:
        item.setFixedWidth(height)
    return item


def divider() -> QFrame:
    frame = QFrame()
    frame.setObjectName("divider")
    frame.setFixedHeight(1)
    return frame


def horizontal(spacing: int = 10) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(spacing)
    row.setContentsMargins(0, 0, 0, 0)
    return row


def panel(kind: str = "panel", margin: int = 18, gap: int = 12):
    frame = QFrame()
    frame.setObjectName(kind)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(gap)
    return frame, layout


class Switch(QCheckBox):
    """Use the normal checkbox keyboard and accessibility behavior for a switch."""
    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 52, 34)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        y = (self.height() - 18) // 2
        active = self.isEnabled()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.TEAL if active and self.isChecked() else "#a5b4c6"))
        p.drawRoundedRect(QRect(4, y, 32, 18), 9, 9)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRect(20 if self.isChecked() else 6, y + 2, 14, 14))
        p.setPen(QColor(theme.TEXT if active else theme.DISABLED))
        p.drawText(self.rect().adjusted(44, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter, self.text())
        if self.hasFocus():
            p.setPen(QColor("#75b9af"))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 7, 7)
        p.end()


class PackDelegate(QStyledItemDelegate):
    reading: Pack | None = None

    def sizeHint(self, option, index):
        return QSize(180, 74)

    def paint(self, p: QPainter, option, index):
        pack: Pack = index.data(Qt.ItemDataRole.UserRole)
        if not pack:
            return
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = option.rect.adjusted(1, 3, -1, -3)
        if selected or hover:
            p.setBrush(QColor(theme.SELECTED if selected else theme.HOVER))
            p.setPen(QPen(QColor("#87cfc0" if selected else "#e6edf4"), 1))
            p.drawRoundedRect(r, 10, 10)
        thumb: QPixmap = index.data(Qt.ItemDataRole.DecorationRole)
        if thumb:
            p.drawPixmap(r.left() + 11, r.top() + 11, thumb)
        area = r.adjusted(69, 9, -11, -8)
        p.setFont(art.font(14, True))
        p.setPen(QColor(theme.SELECTED_TEXT if selected else theme.TEXT))
        name = QFontMetrics(p.font()).elidedText(
            pack.name or "未命名曲包", Qt.TextElideMode.ElideRight, area.width())
        p.drawText(QRect(area.x(), area.y(), area.width(), 25),
                   Qt.AlignmentFlag.AlignVCenter, name)
        scan = pack.scan
        detail = "点击查看歌曲" if scan is None else f"{len(scan.songs)} 首歌曲"
        if self.reading is pack:
            detail = "正在扫描…"
        if scan and scan.issues:
            detail += f"   ·   {len(scan.issues)} 项跳过"
        if scan and scan.archives:
            detail += f"   ·   {scan.archives} ZIP"
        p.setFont(art.font(12))
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRect(area.x(), area.y()+26, area.width(), 22),
                   Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(p.font()).elidedText(detail, Qt.TextElideMode.ElideRight, area.width()))
        p.restore()


class PackList(QListWidget):
    def __init__(self):
        super().__init__()
        self.setItemDelegate(PackDelegate(self))
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.setAccessibleName("曲包列表")
        self.setAccessibleDescription("按住 Ctrl 多选，Shift 连选，Ctrl+A 全选，Delete 移除")


class RemoveDialog(QDialog):
    def __init__(self, parent, packs: list[Pack]):
        super().__init__(parent)
        self.setWindowTitle("移除曲包")
        self.setFixedWidth(452)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(14)
        layout.addWidget(label(f"从列表中移除 {len(packs)} 个曲包？", "section"))
        names = [p.name or "未命名曲包" for p in packs]
        summary = label("", "muted")
        text = "、".join(names[:5])
        suffix = f" 等 {len(packs)} 个曲包" if len(packs) > 5 else ""
        metrics = summary.fontMetrics()
        summary.setText(metrics.elidedText(text, Qt.TextElideMode.ElideRight,
                                           410 - metrics.horizontalAdvance(suffix)) + suffix)
        summary.setToolTip("\n".join(names))
        layout.addWidget(summary)

        card, options = panel("strip", 16, 10)
        self.delete_covers = QCheckBox("同时删除封面文件")
        self.delete_songs = QCheckBox("同时删除歌曲文件")
        self.delete_songs.setObjectName("deleteSongs")
        for item, hint in (
            (self.delete_covers, "包括自选封面原图。保留列表中其他曲包使用的封面。"),
            (self.delete_songs, "移除已识别的歌曲文件夹及其内容，保留曲包根目录和 ZIP。"),
        ):
            item.setCursor(Qt.CursorShape.PointingHandCursor)
            options.addWidget(item)
            detail = label(hint, "small")
            detail.setIndent(24)
            detail.setWordWrap(True)
            options.addWidget(detail)
            item.setAccessibleDescription(hint)
            if item is self.delete_covers:
                options.addWidget(divider())
        layout.addWidget(card)
        self.hint = label("默认只移除列表项，保留全部文件。", "caption")
        layout.addWidget(self.hint)
        for item in (self.delete_covers, self.delete_songs):
            item.toggled.connect(self.update_hint)
        actions = horizontal()
        actions.addStretch()
        cancel = button("取消", self.reject)
        cancel.setDefault(True)
        cancel.setFocus()
        actions.addWidget(cancel)
        confirm = button("确认移除", self.accept, "primary")
        confirm.setAutoDefault(False)
        actions.addWidget(confirm)
        layout.addLayout(actions)

    def update_hint(self):
        if self.delete_covers.isChecked() or self.delete_songs.isChecked():
            self.hint.setText("保存列表时会再次确认，保存成功后才移至回收站。")
        else:
            self.hint.setText("默认只移除列表项，保留全部文件。")


class ComboBox(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(theme.MUTED), 1.5))
        x, y = self.width() - 16, self.height() // 2
        painter.drawLine(x - 4, y - 2, x, y + 2)
        painter.drawLine(x, y + 2, x + 4, y - 2)
        painter.end()


class SongTable(QAbstractTableModel):
    headers = ("序号", "歌曲名称", "艺术家", "谱师", "状态")

    def __init__(self, parent):
        super().__init__(parent)
        self.scan = Scan()
        self.rows = []

    def refresh(self, scan: Scan | None, query: str = "") -> None:
        self.beginResetModel()
        self.scan = scan or Scan()
        term = query.strip().casefold()
        self.rows = []
        for n, song in enumerate(self.scan.songs, 1):
            row = (str(n).zfill(2), song.title, song.artist or "—", song.mapper or "—",
                   "需检查" if song.warning else "正常", song.folder, song.warning, song.digest)
            if not term or term in " ".join(map(str, row[1:])).casefold():
                self.rows.append(row)
        for folder, problem in self.scan.issues:
            if not term or term in f"{folder} {problem} 已跳过".casefold():
                self.rows.append(("—", folder.name, problem, "—", "已跳过", folder, problem, ""))
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.headers)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.headers[section]
        if role == Qt.ItemDataRole.TextAlignmentRole and section in (0, 4):
            return Qt.AlignmentFlag.AlignCenter

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        col = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return row[col]
        if role == Qt.ItemDataRole.TextAlignmentRole and col in (0, 4):
            return Qt.AlignmentFlag.AlignCenter
        if role == Qt.ItemDataRole.ForegroundRole:
            if col == 4:
                return QColor(theme.WARNING if row[6] else theme.SUCCESS)
            if col != 1:
                return QColor(theme.MUTED)
        if role == Qt.ItemDataRole.ToolTipRole:
            return "\n".join(str(v) for v in (row[1], row[6], row[5], row[7]) if v)
        return None


class FileLine(QWidget):
    def __init__(self, caption: str, value: str = "", save_file: bool = False):
        super().__init__()
        self.field = QLineEdit(value)
        self.field.setFixedHeight(37)
        self.field.setPlaceholderText(caption)
        self.field.setAccessibleName(caption)
        self.save_file = save_file
        layout = horizontal(6)
        self.setLayout(layout)
        layout.addWidget(self.field)
        layout.addWidget(button("", self.choose, "square", "folder", 37, caption))

    def choose(self):
        path = self.field.text()
        if self.save_file:
            path = QFileDialog.getOpenFileName(self, "打开游戏存档", path,
                                               "游戏存档 (*.dat *.json);;所有文件 (*)")[0]
        else:
            path = QFileDialog.getExistingDirectory(self, "选择导出目录", path)
        if path:
            self.field.setText(str(Path(path)))

    def path(self) -> Path:
        return Path(self.field.text().strip().strip('"')).expanduser().absolute()


class ExportDialog(QDialog):
    def __init__(self, parent, destination: Path, author: str, local: bool,
                 *, save: Path | None = None, pack_count: int = 0):
        super().__init__(parent)
        self.setWindowTitle("导出收藏" if save is not None else "导出歌单")
        self.setMinimumWidth(510)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(11)
        layout.addWidget(label(self.windowTitle(), "title"))
        self.player = None
        self.copy = QCheckBox("同时复制本地已找到的歌曲文件")
        self.scope = ComboBox()
        if save is not None:
            self.player = FileLine("选择 PlayerData.dat", str(save) if save.is_file() else "", True)
            layout.addWidget(label("游戏存档  ·  PlayerData.dat", "caption"))
            layout.addWidget(self.player)
            hint = label("Quest 存档请先复制到电脑\nAndroid/data/com.beatgames.beatsaber/files/PlayerData.dat"
                         if local else "合并存档中所有玩家的自定义歌曲收藏，自动去重。", "small")
            layout.addWidget(hint)
            layout.addWidget(self.copy)
        else:
            self.scope.addItems([f"全部曲包（{pack_count} 个）", "仅当前曲包"])
            self.scope.setFixedHeight(37)
            layout.addWidget(label("每个曲包生成一份 .bplist 文件", "caption"))
            layout.addWidget(self.scope)
        layout.addWidget(label("导出目录", "caption"))
        self.output = FileLine("选择导出目录", str(destination))
        layout.addWidget(self.output)
        layout.addWidget(label("歌单作者", "caption"))
        self.author = QLineEdit(author)
        self.author.setFixedHeight(37)
        self.author.setPlaceholderText("BSSFM Python")
        layout.addWidget(self.author)
        self.ascii = QCheckBox("使用英文文件名，保留原歌单标题")
        self.ascii.setChecked(local)
        layout.addWidget(self.ascii)
        layout.addWidget(label("遇到同名文件时自动编号，已有文件会保留。", "small"))
        actions = horizontal()
        actions.addStretch(1)
        actions.addWidget(button("取消", self.reject, "flat"))
        run = button("开始导出", self.accept, "primary", "export", 38)
        run.setDefault(True)
        actions.addWidget(run)
        layout.addSpacing(6)
        layout.addLayout(actions)

    def accept(self):
        if self.player and not self.player.path().is_file():
            QMessageBox.warning(self, "未找到存档", "请选择 PlayerData.dat 文件。")
            return
        dest = self.output.path()
        if not self.output.field.text().strip() or (dest.exists() and not dest.is_dir()):
            QMessageBox.warning(self, "目录无效", "请指定导出目录。")
            return
        super().accept()
