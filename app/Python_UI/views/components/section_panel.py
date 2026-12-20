# -*- coding: utf-8 -*-
"""静态原型区块容器与共用输入框组件。"""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QGroupBox, QLabel, QLineEdit, QVBoxLayout


class SectionPanel(QGroupBox):
    """统一的区块容器。"""

    def __init__(self, title, parent=None):
        super().__init__(title, parent)
        self.body_layout = QVBoxLayout(self)
        self.body_layout.setContentsMargins(18, 24, 18, 18)
        self.body_layout.setSpacing(16)


class UnitLineEdit(QLineEdit):
    """在不改变外部布局的前提下，于输入框内部右侧显示单位文本。"""

    def __init__(self, text="", unit_text=None, parent=None):
        super().__init__(text, parent)
        self._unit_text = ""
        self._unit_label = QLabel(self)
        self._unit_label.setObjectName("unitSuffixLabel")
        self._unit_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._unit_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._unit_label.setStyleSheet("color: #8a97a6; background: transparent;")
        self._unit_label.hide()
        self.set_unit_text(unit_text)

    def set_unit_text(self, unit_text=None):
        """更新当前输入框右侧显示的单位文本。"""
        self._unit_text = unit_text or ""
        self._unit_label.setText(self._unit_text)
        self._refresh_unit_label()

    def resizeEvent(self, event):
        """在输入框尺寸变化时同步调整单位标签位置。"""
        super().resizeEvent(event)
        self._refresh_unit_label()

    def _refresh_unit_label(self):
        """根据当前输入框宽度和单位文本长度更新标签位置与文字边距。"""
        if not self._unit_text:
            self._unit_label.hide()
            self.setTextMargins(0, 0, 0, 0)
            return

        self._unit_label.show()
        unit_width = self._unit_label.fontMetrics().horizontalAdvance(self._unit_text) + 4
        right_padding = unit_width + 16
        self.setTextMargins(0, 0, right_padding, 0)
        x = self.width() - unit_width - 10
        self._unit_label.setGeometry(x, 0, unit_width, self.height())
