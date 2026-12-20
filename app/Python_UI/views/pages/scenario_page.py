# -*- coding: utf-8 -*-
"""仿真时间配置页。"""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..components import SectionPanel, UnitLineEdit
# todo start: stk - 安全扫描页面入口
from .secure_import import select_and_scan_files_with_results
# todo end: stk - 安全扫描页面入口


class ScenarioPage(QWidget):
    FIELD_LABEL_WIDTH = 164

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(14)

        section = SectionPanel("仿真时间配置")
        form = QGridLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(16)

        for column in range(4):
            form.setColumnStretch(column * 2, 0)
            form.setColumnStretch(column * 2 + 1, 1)

        self.start_time_edit = self._add_field(form, 0, 0, "仿真开始时间(UTCG)", "01 Jan 2025 00:00:00.000")
        self.stop_time_edit = self._add_field(form, 0, 1, "仿真结束时间 (UTCG)", "01 Jan 2025 00:15:00.000")

        section.body_layout.addLayout(form)
        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 2, 0, 0)
        action_row.addStretch()

        self.scene_button = QPushButton("场景构建")
        self.scene_button.setObjectName("importButton")
        self.scene_button.setMinimumSize(132, 38)
        self.load_scene_button = QPushButton("加载已有场景")
        self.load_scene_button.setObjectName("importButton")
        self.load_scene_button.setMinimumSize(132, 38)
        action_row.addWidget(self.load_scene_button, 0, Qt.AlignRight)
        action_row.addWidget(self.scene_button, 0, Qt.AlignRight)
        section.body_layout.addLayout(action_row)

        layout.addWidget(section)

        # todo start: stk - 安全扫描模块
        security_section = SectionPanel("安全扫描")
        security_action_row = QHBoxLayout()
        security_action_row.setContentsMargins(0, 2, 0, 0)

        self.security_scan_button = QPushButton("选择文件并扫描")
        self.security_scan_button.setObjectName("importButton")
        self.security_scan_button.setMinimumSize(152, 38)
        self.security_scan_button.clicked.connect(self._select_and_scan_files)
        security_action_row.addStretch()
        security_action_row.addWidget(self.security_scan_button, 0, Qt.AlignRight)
        security_section.body_layout.addLayout(security_action_row)
        layout.addWidget(security_section)
        # todo end: stk - 安全扫描模块
        layout.addStretch()

    # todo start: stk - 安全扫描按钮回调
    def _select_and_scan_files(self):
        """打开文件选择窗口，并仅执行离线安全扫描。"""
        select_and_scan_files_with_results(self)
    # todo end: stk - 安全扫描按钮回调

    @staticmethod
    def _add_field(grid, row, field_index, label_text, value, unit_text=None):
        label = QLabel(label_text)
        label.setFixedWidth(ScenarioPage.FIELD_LABEL_WIDTH)
        label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        editor = UnitLineEdit(value, unit_text=unit_text)
        editor.setMinimumWidth(180)

        label_column = field_index * 2
        input_column = label_column + 1
        grid.addWidget(label, row, label_column)
        grid.addWidget(editor, row, input_column)
        return editor

    def get_runtime_values(self):
        """返回当前试验链路需要的最小参数集。"""
        return {
            "start_time": self.start_time_edit.text().strip(),
            "stop_time": self.stop_time_edit.text().strip(),
        }
