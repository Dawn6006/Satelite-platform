# -*- coding: utf-8 -*-
"""Compact scrollable dialogs for detailed UI messages."""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QStyle,
    QVBoxLayout,
)


from Result_Display.Performance_Results.system_display_names import format_system_display_text

_ICON_MAP = {
    QMessageBox.Critical: QStyle.SP_MessageBoxCritical,
    QMessageBox.Warning: QStyle.SP_MessageBoxWarning,
    QMessageBox.Information: QStyle.SP_MessageBoxInformation,
}


class ScrollableMessageDialog(QDialog):
    """Show detailed text without allowing it to expand the dialog."""

    def __init__(self, parent, title, message, icon=QMessageBox.Critical):
        super().__init__(parent)
        self.setWindowTitle(format_system_display_text(title))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setFixedSize(560, 320)

        icon_label = QLabel()
        icon_label.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        icon_label.setPixmap(self.style().standardIcon(_ICON_MAP[icon]).pixmap(36, 36))

        detail_text = QPlainTextEdit()
        detail_text.setReadOnly(True)
        detail_text.setPlainText(format_system_display_text(message))
        detail_text.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        detail_text.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        detail_text.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        content_layout = QHBoxLayout()
        content_layout.setSpacing(12)
        content_layout.addWidget(icon_label)
        content_layout.addWidget(detail_text, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.addLayout(content_layout, 1)
        layout.addWidget(buttons)


def show_scrollable_message(parent, title, message, icon=QMessageBox.Critical):
    dialog = ScrollableMessageDialog(parent, title, message, icon)
    return dialog.exec_()


def show_error_dialog(parent, title, message):
    return show_scrollable_message(parent, title, message, QMessageBox.Critical)


def show_warning_dialog(parent, title, message):
    return show_scrollable_message(parent, title, message, QMessageBox.Warning)
