# -*- coding: utf-8 -*-
"""某信息实时更新系统 - 标准界面入口。"""
import os
import sys

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication

_ui_dir = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.dirname(_ui_dir)

if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

if _ui_dir not in sys.path:
    sys.path.insert(0, _ui_dir)

from views import LoginDialog, MainWindow


def main():
    app = QApplication(sys.argv)

    smoke_test = "--smoke-test" in sys.argv
    if not smoke_test:
        login_dialog = LoginDialog()
        if login_dialog.exec_() != LoginDialog.Accepted:
            return

    win = MainWindow()
    win.show()

    if smoke_test:
        QTimer.singleShot(300, app.quit)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
