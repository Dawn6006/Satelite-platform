# -*- coding: utf-8 -*-
"""顶部按钮页签头。"""

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QWidget


class TabHeader(QWidget):
    current_changed = pyqtSignal(int)

    def __init__(
        self,
        labels,
        active_index=0,
        emit_clicks=True,
        button_size=(110, 38),
        fixed_button_size=False,
        layout_margins=(16, 12, 16, 0),
        spacing=10,
        button_font_size=None,
        button_object_name=None,
        parent=None,
        equal_width=False,
    ):
        super().__init__(parent)
        self._emit_clicks = emit_clicks
        self._buttons = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(*layout_margins)
        layout.setSpacing(spacing)

        for index, label in enumerate(labels):
            button = QPushButton(label)
            button.setCheckable(True)
            if button_object_name:
                button.setObjectName(button_object_name)
            if button_font_size is not None:
                font = QFont(button.font())
                font.setPointSize(button_font_size)
                button.setFont(font)
            if equal_width:
                button.setFixedHeight(button_size[1])
                button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                font_size = button_font_size if button_font_size is not None else 14
                button.setStyleSheet(
                    "min-width: 0px; max-width: 16777215px;"
                    f"min-height: {button_size[1] - 2}px; max-height: {button_size[1] - 2}px;"
                    "padding: 0px 8px; border-radius: 4px; border: 1px solid #e1e8ed;"
                    f"font-size: {font_size}px;"
                )
            elif fixed_button_size:
                button.setMinimumSize(*button_size)
                button.setMaximumSize(*button_size)
                button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            else:
                button.setMinimumSize(*button_size)
            button.clicked.connect(lambda checked=False, x=index: self._handle_click(x))
            self._buttons.append(button)
            layout.addWidget(button, 1 if equal_width else 0)

        if not equal_width:
            layout.addStretch()
        self.set_active(active_index)

    def set_active(self, index):
        for button_index, button in enumerate(self._buttons):
            button.setChecked(button_index == index)

    def _handle_click(self, index):
        self.set_active(index)
        if self._emit_clicks:
            self.current_changed.emit(index)
