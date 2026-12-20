# -*- coding: utf-8 -*-
"""底部统一操作栏。"""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from Result_Display.Performance_Results.system_display_names import format_system_display_text


class FooterActionBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 6, 16, 12)
        layout.setSpacing(10)

        # 保留状态文本接口，默认不占用可见布局。
        self.status_label = QLabel("")
        self.status_label.hide()
        layout.addWidget(self.status_label)

        layout.addStretch()

        # 默认参数设置：共用按钮只作用于当前子页，放在“参数配置”左侧。
        self.defaults_button = QPushButton("默认参数设置")
        self.defaults_button.setStyleSheet("font-size: 16px;")
        self.defaults_button.setMinimumSize(152, 38)
        self.defaults_button.setToolTip("选择当前子模块的 TXT，仅填入本页参数和文件")
        layout.addWidget(self.defaults_button, 0, Qt.AlignRight)
        # 默认参数设置结束

        self.param_button = QPushButton("参数配置")
        self.param_button.setStyleSheet("font-size: 16px;")
        self.param_button.setMinimumSize(132, 38)
        self.param_button.clicked.connect(lambda: None)
        layout.addWidget(self.param_button, 0, Qt.AlignRight)

    def set_status_text(self, text):
        """更新底部状态提示。"""
        self.status_label.setText(format_system_display_text(text))
