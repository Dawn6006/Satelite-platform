# -*- coding: utf-8 -*-
"""某信息实时更新系统登录窗口。"""

from pathlib import Path

from PyQt5.QtCore import QRect, Qt
from PyQt5.QtGui import QColor, QPainter, QPixmap
from PyQt5.QtWidgets import (
    QDialog,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from .login_credentials import CredentialError, CredentialStore


class LoginDialog(QDialog):
    """Validate the local account before opening the main window."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.credentials = CredentialStore()
        self.setWindowTitle("xxxx信息实时更新仿真软件 - 用户登录")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.resize(1200, 675)
        self.setMinimumSize(960, 540)

        background_path = Path(__file__).resolve().parents[1] / "assets" / "login_background.png"
        self._background = QPixmap(str(background_path))

        self._build_ui()

    def _build_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(48, 28, 48, 34)
        root_layout.setSpacing(0)

        title = QLabel("xxxx信息实时更新仿真软件")
        title.setAlignment(Qt.AlignCenter)
        title.setWordWrap(True)
        title.setStyleSheet(
            "color: white; font-family: 'Microsoft YaHei'; font-size: 28px; "
            "font-weight: 500; background: transparent;"
        )
        root_layout.addWidget(title)
        root_layout.addStretch(3)

        panel = QFrame()
        panel.setObjectName("loginPanel")
        panel.setFixedWidth(390)
        panel.setStyleSheet(
            "QFrame#loginPanel {"
            "  background-color: rgba(5, 14, 25, 188);"
            "  border: 1px solid rgba(255, 255, 255, 70);"
            "  border-radius: 6px;"
            "}"
            "QLabel {"
            "  color: white;"
            "  background: transparent;"
            "  font-family: 'Microsoft YaHei';"
            "  font-size: 15px;"
            "}"
            "QLineEdit {"
            "  min-height: 40px;"
            "  padding: 0 12px;"
            "  color: #1f2937;"
            "  background-color: rgba(255, 255, 255, 242);"
            "  border: 1px solid rgba(255, 255, 255, 170);"
            "  border-radius: 4px;"
            "  font-family: 'Microsoft YaHei';"
            "  font-size: 15px;"
            "}"
            "QLineEdit:focus { border: 2px solid #2d9bf0; }"
            "QPushButton {"
            "  min-height: 42px;"
            "  color: white;"
            "  background-color: #168fe5;"
            "  border: 1px solid #168fe5;"
            "  border-radius: 4px;"
            "  font-family: 'Microsoft YaHei';"
            "  font-size: 16px;"
            "  font-weight: 600;"
            "}"
            "QPushButton:hover { background-color: #087fd0; }"
            "QPushButton:pressed { background-color: #066fb6; }"
        )

        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(30, 24, 30, 26)
        panel_layout.setSpacing(12)

        login_title = QLabel("用户登录")
        login_title.setAlignment(Qt.AlignCenter)
        login_title.setStyleSheet(
            "font-size: 20px; font-weight: 600; margin-bottom: 4px;"
        )
        panel_layout.addWidget(login_title)

        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText("用户名")
        try:
            self.username_edit.setText(self.credentials.username())
        except CredentialError:
            pass
        self.username_edit.setClearButtonEnabled(True)
        panel_layout.addWidget(self.username_edit)

        self.password_edit = QLineEdit()
        self.password_edit.setPlaceholderText("密码")
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setClearButtonEnabled(True)
        panel_layout.addWidget(self.password_edit)

        self.error_label = QLabel("")
        self.error_label.setAlignment(Qt.AlignCenter)
        self.error_label.setFixedHeight(36)
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #ff8a80; font-size: 14px;")
        panel_layout.addWidget(self.error_label)

        login_button = QPushButton("登录")
        login_button.setCursor(Qt.PointingHandCursor)
        login_button.clicked.connect(self._attempt_login)
        panel_layout.addWidget(login_button)

        change_button = QPushButton("修改账号密码")
        change_button.setCursor(Qt.PointingHandCursor)
        change_button.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #d6eaff; "
            "font-size: 14px; font-weight: normal; min-height: 30px; }"
            "QPushButton:hover { color: white; text-decoration: underline; }"
        )
        change_button.clicked.connect(self._change_credentials)
        panel_layout.addWidget(change_button)

        self.username_edit.returnPressed.connect(self.password_edit.setFocus)
        self.password_edit.returnPressed.connect(self._attempt_login)

        root_layout.addWidget(panel, 0, Qt.AlignHCenter)
        root_layout.addStretch(2)

    def _attempt_login(self):
        username = self.username_edit.text().strip()
        try:
            if self.credentials.verify(username, self.password_edit.text()):
                self.accept()
                return
            self.error_label.setText("用户名或密码错误，请重新输入。")
        except CredentialError as exc:
            self.error_label.setText(str(exc))
        self.password_edit.clear()
        self.password_edit.setFocus()

    def _change_credentials(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("修改账号密码")
        dialog.setWindowFlags(dialog.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        dialog.setMinimumWidth(380)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()

        current_username = QLineEdit(self.username_edit.text().strip())
        current_password = QLineEdit()
        new_username = QLineEdit(self.username_edit.text().strip())
        new_password = QLineEdit()
        confirm_password = QLineEdit()
        for field in (current_password, new_password, confirm_password):
            field.setEchoMode(QLineEdit.Password)
        new_password.setPlaceholderText("留空则保持原密码")
        form.addRow("当前用户名", current_username)
        form.addRow("当前密码", current_password)
        form.addRow("新用户名", new_username)
        form.addRow("新密码", new_password)
        form.addRow("确认新密码", confirm_password)
        layout.addLayout(form)

        error_label = QLabel("")
        error_label.setStyleSheet("color: #c62828;")
        error_label.setWordWrap(True)
        layout.addWidget(error_label)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_button = QPushButton("取消")
        save_button = QPushButton("保存")
        buttons.addWidget(cancel_button)
        buttons.addWidget(save_button)
        layout.addLayout(buttons)
        cancel_button.clicked.connect(dialog.reject)

        def save():
            if new_password.text() != confirm_password.text():
                error_label.setText("两次输入的新密码不一致。")
                return
            try:
                self.credentials.change(
                    current_username.text(), current_password.text(),
                    new_username.text(), new_password.text(),
                )
            except CredentialError as exc:
                error_label.setText(str(exc))
                return
            self.username_edit.setText(new_username.text().strip())
            self.password_edit.clear()
            self.error_label.clear()
            dialog.accept()
            QMessageBox.information(self, "修改成功", "账号密码已更新，请使用新凭据登录。")

        save_button.clicked.connect(save)
        dialog.exec_()

    def showEvent(self, event):
        super().showEvent(event)
        self.password_edit.setFocus()

    def paintEvent(self, event):
        painter = QPainter(self)
        if self._background.isNull():
            painter.fillRect(self.rect(), QColor("#07111f"))
        else:
            scaled = self._background.scaled(
                self.size(),
                Qt.KeepAspectRatioByExpanding,
                Qt.SmoothTransformation,
            )
            source_x = max(0, (scaled.width() - self.width()) // 2)
            source_y = max(0, (scaled.height() - self.height()) // 2)
            source_rect = QRect(source_x, source_y, self.width(), self.height())
            painter.drawPixmap(self.rect(), scaled, source_rect)
            painter.fillRect(self.rect(), QColor(0, 0, 0, 48))
        super().paintEvent(event)
