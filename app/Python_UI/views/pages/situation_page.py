# -*- coding: utf-8 -*-
"""态势展示页。"""

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QStyle, QVBoxLayout, QWidget

from ..components import SectionPanel, UnitLineEdit


RESULT_BUTTON_WIDTH = 180
RESULT_BUTTON_HEIGHT = 40

NODE_TYPE_DISPLAY_NAMES = {
    "flying_terminal": "飞行终端",
    "fixed_terminal": "固定终端",
    "ground_station": "地面站",
    "ttc_station": "测控站",
    "satellite": "卫星",
}


class SituationPage(QWidget):
    """态势展示页，提供三维动态结果展示入口。"""

    export_requested = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result_buttons = {}
        self._end_to_end_nodes = {}
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(14)

        panel = SectionPanel("态势展示", self)
        panel.body_layout.addWidget(self._build_result_area())
        panel.body_layout.addStretch()

        layout.addWidget(panel)
        layout.addStretch()

    def _build_result_area(self):
        container = QWidget()
        container.setObjectName("transparentPanel")

        grid = QGridLayout(container)
        grid.setContentsMargins(92, 8, 0, 0)
        grid.setHorizontalSpacing(62)
        grid.setVerticalSpacing(18)

        dynamic_title = QLabel("三维动态结果")
        dynamic_title.setObjectName("majorSubSectionTitle")
        grid.addWidget(dynamic_title, 0, 0, 1, 4)
        grid.addWidget(self._build_inline_text_field_cell("发送节点类型：", "sender_node_type_edit"), 1, 0)
        grid.addWidget(self._build_inline_text_field_cell("发送节点ID：", "sender_node_id_edit"), 1, 1)
        grid.addWidget(self._build_inline_text_field_cell("接收节点类型：", "receiver_node_type_edit"), 2, 0)
        grid.addWidget(self._build_inline_text_field_cell("接收节点ID：", "receiver_node_id_edit"), 2, 1)
        grid.addWidget(self._build_action_button("三维动态结果展示", "display_3d_dynamic"), 3, 0)
        grid.addWidget(self._build_animation_controls(), 3, 1, 1, 3)
        grid.addWidget(self._build_log_view(), 4, 0, 1, 4)

        grid.setRowStretch(5, 1)
        return container

    def _build_inline_text_field_cell(self, label_text, attr_name):
        container = QWidget()
        container.setObjectName("fieldCell")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        label = QLabel(label_text)
        label.setFixedWidth(110)
        layout.addWidget(label)

        editor = UnitLineEdit()
        editor.setFixedSize(180, 40)
        editor.setReadOnly(True)
        editor.setFocusPolicy(Qt.NoFocus)
        editor.setStyleSheet("QLineEdit { padding-top: 2px; padding-bottom: 6px; }")
        setattr(self, attr_name, editor)
        layout.addWidget(editor)
        layout.addStretch()
        return container

    def _build_action_button(self, button_text, action_key):
        button = QPushButton(button_text)
        button.setObjectName("importButton")
        button.setFixedSize(RESULT_BUTTON_WIDTH, RESULT_BUTTON_HEIGHT)
        button.clicked.connect(
            lambda _checked=False, key=action_key, text=button_text: self.export_requested.emit(
                {"action": key, "title": text, **self.get_current_config()}
            )
        )
        self.result_buttons[action_key] = button
        return button

    def _build_animation_controls(self):
        """Build compact STK-style playback controls."""
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        controls = (
            ("play_3d_dynamic", "播放", QStyle.SP_MediaPlay, False),
            ("pause_3d_dynamic", "暂停", QStyle.SP_MediaPause, False),
            ("reset_3d_dynamic", "回退到起点", QStyle.SP_MediaSkipBackward, True),
        )
        for action_key, tooltip, icon_type, is_danger in controls:
            button = QPushButton()
            button.setFixedSize(44, 40)
            button.setIcon(self.style().standardIcon(icon_type))
            button.setIconSize(QSize(22, 22))
            button.setToolTip(tooltip)
            button.setEnabled(False)
            button.clicked.connect(
                lambda _checked=False, key=action_key: self.export_requested.emit(
                    {"action": key, **self.get_current_config()}
                )
            )
            if is_danger:
                button.setStyleSheet(
                    "QPushButton { background-color: #d32f2f; border: 1px solid #b71c1c; "
                    "border-radius: 6px; padding: 4px; }"
                    "QPushButton:hover { background-color: #b71c1c; }"
                    "QPushButton:pressed { background-color: #8e0000; }"
                    "QPushButton:disabled { background-color: #ef9a9a; border-color: #ef9a9a; }"
                )
            else:
                button.setObjectName("importButton")
                button.setStyleSheet("QPushButton { padding: 4px; }")
            self.result_buttons[action_key] = button
            layout.addWidget(button)

        layout.addStretch()
        return container

    def _build_log_view(self):
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        title = QLabel("链路状态")
        title.setObjectName("subSectionTitle")
        layout.addWidget(title)

        self.dynamic_log_edit = QPlainTextEdit()
        self.dynamic_log_edit.setReadOnly(True)
        self.dynamic_log_edit.setMinimumHeight(360)
        layout.addWidget(self.dynamic_log_edit)
        return container

    def get_current_config(self):
        return dict(self._end_to_end_nodes)

    def set_end_to_end_config(self, config):
        """同步端到端性能评估页的发送/接收节点信息。"""
        nodes = (config or {}).get("nodes", {}) or {}
        self._end_to_end_nodes = {
            "sender_node_type": (config or {}).get(
                "sender_node_type",
                nodes.get("sender_node_type", (config or {}).get("source_node_type", "")),
            ),
            "sender_node_id": (config or {}).get(
                "sender_node_id",
                nodes.get("sender_node_id", (config or {}).get("source_node_id", "")),
            ),
            "receiver_node_type": (config or {}).get(
                "receiver_node_type",
                nodes.get("receiver_node_type", (config or {}).get("target_node_type", "")),
            ),
            "receiver_node_id": (config or {}).get(
                "receiver_node_id",
                nodes.get("receiver_node_id", (config or {}).get("target_node_id", "")),
            ),
        }

        self.sender_node_type_edit.setText(self._display_node_type(self._end_to_end_nodes["sender_node_type"]))
        self.sender_node_id_edit.setText(str(self._end_to_end_nodes["sender_node_id"] or ""))
        self.receiver_node_type_edit.setText(self._display_node_type(self._end_to_end_nodes["receiver_node_type"]))
        self.receiver_node_id_edit.setText(str(self._end_to_end_nodes["receiver_node_id"] or ""))

    @staticmethod
    def _display_node_type(node_type):
        node_type = str(node_type or "").strip()
        return NODE_TYPE_DISPLAY_NAMES.get(node_type, node_type)
