"""Light palette shared by Qt widgets and custom-painted controls."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

TEXT = "#17263b"
MUTED = "#52647b"
DISABLED = "#8996a8"
TEAL = "#00796e"
SUCCESS = "#067355"
WARNING = "#995006"
DANGER = "#ba3548"
SELECTED = "#e1f6f0"
SELECTED_TEXT = "#075e55"
HOVER = "#f2f6fa"


def apply_theme(app: QApplication) -> None:
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyle("Fusion")
    role = QPalette.ColorRole
    palette = app.style().standardPalette()
    for key, color in (
        (role.Window, "#f3f6fa"), (role.WindowText, TEXT),
        (role.Base, "#ffffff"), (role.AlternateBase, HOVER), (role.Text, TEXT),
        (role.Button, "#ffffff"), (role.ButtonText, "#31445c"),
        (role.Highlight, TEAL), (role.HighlightedText, "#ffffff"), (role.Accent, TEAL),
        (role.PlaceholderText, "#687990"), (role.Link, "#086c93"),
        (role.ToolTipBase, "#ffffff"), (role.ToolTipText, TEXT),
    ):
        palette.setColor(key, QColor(color))
    for key in (role.WindowText, role.ButtonText, role.Text):
        palette.setColor(QPalette.ColorGroup.Disabled, key, QColor(DISABLED))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)


STYLE = """
QMainWindow, QDialog, QMessageBox, QInputDialog { background: palette(window); }
QWidget { color: palette(window-text); font-size: 14px; }
QToolTip { background: #ffffff; color: #26394e; padding: 6px; border: 1px solid #cad6e3; }
QLabel { background: transparent; border: none; }
QFrame#panel, QFrame#strip, QFrame#segment { background: #ffffff; border: 1px solid #d9e2ec; }
QFrame#panel { border-radius: 15px; }
QFrame#strip { border-radius: 11px; }
QFrame#segment { border-radius: 10px; }
QFrame#divider { background: #e1e8f0; border: none; }
QLabel#title { font-size: 22px; font-weight: 700; }
QLabel#section { font-size: 17px; font-weight: 700; }
QLabel#caption, QLabel#muted { color: #52647b; }
QLabel#caption { font-size: 13px; }
QLabel#small { color: #5c6e85; font-size: 12px; }
QLabel#ok, QLabel#warn { padding: 4px 9px; border-radius: 7px; font-size: 12px; font-weight: 600; }
QLabel#ok { background: #def7ed; color: #067355; }
QLabel#warn { background: #fff1da; color: #995006; }
QLabel#count { background: #edf2f8; color: #455b76; border-radius: 7px; padding: 2px 8px; font-size: 13px; }
QPushButton {
    padding: 0 14px; border: 1px solid #c8d4e1; border-radius: 8px;
    background: #ffffff; color: #31445c; font-weight: 500;
}
QPushButton:hover { background: #f2f6fa; border-color: #9eb2c9; }
QPushButton:pressed { background: #e7eef6; }
QPushButton:focus { border-color: #00796e; }
QPushButton#primary { background: #00796e; color: white; font-weight: 700; border: 1px solid transparent; }
QPushButton#primary:hover { background: #006c62; }
QPushButton#primary:pressed { background: #00584f; }
QPushButton#primary:focus { border-color: #004e47; }
QPushButton#flat, QPushButton#danger, QPushButton#choice {
    background: transparent; color: #40556e; border: 1px solid transparent; padding: 0 9px;
}
QPushButton#flat:hover, QPushButton#choice:hover { background: #eaf0f6; color: #17263b; }
QPushButton#flat:focus, QPushButton#choice:focus, QPushButton#danger:focus { border-color: #75b9af; }
QPushButton#danger { color: #ba3548; }
QPushButton#danger:hover { background: #fff0f1; }
QPushButton#choice { padding: 0 14px; font-size: 13px; border-radius: 7px; }
QPushButton#choice:checked { background: #dbf4ee; color: #075e55; font-weight: 600; }
QPushButton#square { padding: 0; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#danger:disabled, QPushButton#flat:disabled {
    color: #8996a8; background: #f4f7fa; border-color: #e5ebf2;
}
QLineEdit, QComboBox, QPlainTextEdit, QTextEdit {
    background: #ffffff; color: #17263b; border: 1px solid #c8d4e1; border-radius: 7px;
    padding: 6px 10px; selection-background-color: #00796e; selection-color: white;
}
QLineEdit:read-only { color: #40556e; background: #f7f9fc; }
QLineEdit:hover, QComboBox:hover { border-color: #9eb2c9; }
QLineEdit:focus, QComboBox:focus { border-color: #00796e; }
QLineEdit#packName { font-size: 16px; font-weight: 600; }
QComboBox { padding-right: 20px; }
QComboBox::drop-down { width: 24px; border: none; background: transparent; }
QComboBox QAbstractItemView {
    background: #ffffff; border: 1px solid #c8d4e1; padding: 5px; outline: none;
    selection-background-color: #e1f6f0; selection-color: #075e55;
}
QCheckBox { spacing: 7px; color: #31445c; }
QCheckBox#deleteSongs { color: #ba3548; font-weight: 600; }
QCheckBox:disabled { color: #8996a8; }
QCheckBox::indicator { width: 16px; height: 16px; }
QListWidget, QTableView { border: none; background: transparent; outline: none; }
QTableView { gridline-color: #e6edf4; selection-background-color: #e1f6f0; selection-color: #075e55; }
QTableView::item { border-bottom: 1px solid #e6edf4; padding: 0 6px; }
QTableView::item:hover:!selected { background: #f2f6fa; }
QHeaderView { background: #f2f6fa; border: none; }
QHeaderView::section { background: #f2f6fa; font-size: 12px; color: #52647b; font-weight: 600; border: none; padding: 8px; }
QScrollBar:vertical { width: 9px; background: transparent; border: none; }
QScrollBar:horizontal { height: 9px; background: transparent; border: none; }
QScrollBar::handle { border-radius: 4px; background: #bac9d9; min-height: 24px; min-width: 24px; }
QScrollBar::handle:hover { background: #91a6bc; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; border: none; height: 0; width: 0; }
QMessageBox QPushButton, QInputDialog QPushButton { min-width: 66px; min-height: 32px; }
QMenu { padding: 5px; border-radius: 5px; background: #ffffff; border: 1px solid #c8d4e1; }
QMenu::item { padding: 6px 20px; }
QMenu::item:selected { background: #e1f6f0; color: #075e55; }
"""
