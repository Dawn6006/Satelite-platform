# -*- coding: utf-8 -*-
"""Run the route-path 3D display script without blocking the UI."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PyQt5.QtCore import QThread, pyqtSignal


class RoutePathDisplayThread(QThread):
    """Execute Result_Display/Link_Test/run_route_path_display.py in the background."""

    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    def __init__(self, script_path: Path, parent=None, control_action=None):
        super().__init__(parent)
        self.script_path = Path(script_path)
        self.project_root = self.script_path.parents[2]
        self.control_action = control_action
        self._process = None

    def run(self):
        try:
            if not self.script_path.exists():
                self.finished_signal.emit(False, f"三维动态结果展示脚本不存在：\n{self.script_path}")
                return

            self.log_signal.emit("正在启动三维动态结果展示脚本...")
            env = os.environ.copy()
            env["SATCOMM_UI_LAUNCH"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"

            command = [sys.executable, "-u", str(self.script_path)]
            if self.control_action:
                command.extend(["--control", self.control_action])

            self._process = subprocess.Popen(
                command,
                cwd=str(self.project_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                env=env,
            )
            stdout, stderr = self._process.communicate()

            for line in (stdout or "").splitlines():
                if line.strip():
                    self.log_signal.emit(line)
            for line in (stderr or "").splitlines():
                if line.strip():
                    self.log_signal.emit(f"[stderr] {line}")

            if self._process.returncode == 0:
                self.finished_signal.emit(True, "三维动态结果展示脚本执行完成。")
            else:
                self.finished_signal.emit(
                    False,
                    f"三维动态结果展示脚本执行失败，返回码：{self._process.returncode}",
                )
        except Exception as exc:
            self.finished_signal.emit(False, f"三维动态结果展示脚本执行失败：{exc}")
        finally:
            self._process = None
