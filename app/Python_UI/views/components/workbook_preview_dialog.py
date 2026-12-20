# -*- coding: utf-8 -*-
"""Read-only in-app workbook viewer backed by an immutable memory snapshot."""

from PyQt5.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableView,
    QVBoxLayout,
)

from .message_dialog import show_warning_dialog
from ..runtime.workbook_preview import WorkbookPreviewError, read_system_workbook_preview


def _column_name(column):
    name = ""
    column += 1
    while column:
        column, remainder = divmod(column - 1, 26)
        name = chr(ord("A") + remainder) + name
    return name


class WorksheetTableModel(QAbstractTableModel):
    def __init__(self, sheet, parent=None):
        super().__init__(parent)
        self.sheet = sheet

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self.sheet.row_count

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self.sheet.column_count

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return self.sheet.cells[index.row()][index.column()]
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        return _column_name(section) if orientation == Qt.Horizontal else str(section + 1)

    def flags(self, index):
        if not index.isValid():
            return Qt.NoItemFlags
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable


class WorkbookPreviewDialog(QDialog):
    def __init__(self, preview, title, parent=None):
        super().__init__(parent)
        self.preview = preview
        self.setWindowTitle(title)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.resize(1000, 640)
        self.setMinimumSize(600, 360)

        file_label = QLabel("文件：" + preview.file_name)
        file_label.setWordWrap(True)
        file_label.setTextFormat(Qt.PlainText)
        file_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        file_label.setToolTip(preview.file_path)

        self.sheet_combo = QComboBox()
        self.sheet_combo.setMinimumWidth(160)
        self.sheet_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.sheet_combo.addItems([sheet.name for sheet in preview.sheets])
        self.sheet_info = QLabel()
        sheet_row = QHBoxLayout()
        sheet_row.addWidget(QLabel("工作表："))
        sheet_row.addWidget(self.sheet_combo, 1)
        sheet_row.addStretch()
        sheet_row.addWidget(self.sheet_info)

        self.table = QTableView()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.table.setSortingEnabled(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setDefaultSectionSize(130)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self._model = None

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("关闭")
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(12)
        layout.addWidget(file_label)
        layout.addLayout(sheet_row)
        layout.addWidget(self.table, 1)
        layout.addWidget(buttons)
        self.sheet_combo.currentIndexChanged.connect(self._show_sheet)
        self._show_sheet(0)

    def _show_sheet(self, index):
        if not 0 <= index < len(self.preview.sheets):
            return
        sheet = self.preview.sheets[index]
        previous = self._model
        self.table.clearSpans()
        self._model = WorksheetTableModel(sheet, self)
        self.table.setModel(self._model)
        if previous is not None:
            previous.deleteLater()
        for row_start, row_end, col_start, col_end in sheet.merged_ranges:
            if (0 <= row_start < row_end <= sheet.row_count
                    and 0 <= col_start < col_end <= sheet.column_count
                    and (row_end - row_start > 1 or col_end - col_start > 1)):
                self.table.setSpan(row_start, col_start, row_end - row_start, col_end - col_start)
        self.table.scrollToTop()
        self.table.horizontalScrollBar().setValue(0)
        self.sheet_info.setText(f"行数：{sheet.row_count}    列数：{sheet.column_count}")
        self.sheet_combo.setToolTip(sheet.name)


def show_system_workbook_preview(parent, project_root, file_key, title):
    """Read afresh on each click; keep no file or workbook handle in the dialog."""
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        try:
            preview = read_system_workbook_preview(project_root, file_key)
        finally:
            QApplication.restoreOverrideCursor()
    except WorkbookPreviewError as exc:
        show_warning_dialog(parent, "文件查看失败", str(exc))
        return False

    dialog = WorkbookPreviewDialog(preview, title, parent)
    try:
        dialog.exec_()
    finally:
        dialog.deleteLater()
    return True
