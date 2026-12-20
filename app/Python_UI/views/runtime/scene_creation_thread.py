# -*- coding: utf-8 -*-
"""后台执行场景构建脚本，并将执行进度回传给界面。"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from PyQt5.QtCore import QThread, pyqtSignal


class SceneCreationThread(QThread):
    """在子进程中执行 Scenario_Create/scenario_main.py。"""

    progress_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    FAILURE_MARKERS = (
        "无法连接到STK",
        "STK连接失败",
        "场景创建失败",
        "场景构建失败",
    )

    def __init__(self, scenario_main_path: Path, parent=None):
        super().__init__(parent)
        self.scenario_main_path = Path(scenario_main_path)
        self._process = None
        self._cancel_requested = False

    @classmethod
    def build_result_message(cls, return_code, stdout, stderr):
        """根据脚本返回码和日志判断场景构建是否成功。"""
        combined_output = "\n".join(part for part in [stdout, stderr] if part).strip()

        if return_code != 0:
            error_message = f"场景构建失败，返回码：{return_code}"
            if stderr:
                error_message += f"\n\n错误信息：\n{stderr.strip()}"
            return False, error_message

        failure_lines = [
            line.strip()
            for line in combined_output.splitlines()
            if any(marker in line for marker in cls.FAILURE_MARKERS)
        ]
        if failure_lines:
            failure_message = failure_lines[-1]
            if combined_output:
                failure_message += f"\n\n日志输出：\n{combined_output}"
            return False, failure_message

        return True, "场景构建成功"

    def cancel(self):
        """请求终止当前场景构建子进程。"""
        self._cancel_requested = True
        process = self._process
        if process is not None and process.poll() is None:
            process.terminate()

    def _close_all_stk_instances(self):
        """场景重建前关闭所有 STK 11 实例，确保旧场景文件不再被占用。"""
        self.progress_signal.emit("正在关闭旧 STK 实例并释放场景文件...")

        # 先尝试正常关闭当前 COM 实例，给 STK 保存内部状态的机会。
        try:
            import comtypes
            from comtypes.client import GetActiveObject

            comtypes.CoInitialize()
            active_app = GetActiveObject("STK11.Application")
            try:
                active_root = active_app.Personality2
                if active_root.CurrentScenario is not None:
                    active_root.CloseScenario()
            except Exception:
                pass
            try:
                active_app.Quit()
            except Exception:
                pass
            time.sleep(1)
        except Exception:
            pass

        # GetActiveObject 只能取得一个实例。之前失败的构建可能遗留多个 STK，
        # 因此结束其余 AgUiApplication 进程，才能确定性释放 .sc/.sa/.f 文件锁。
        startupinfo = None
        creationflags = 0
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            creationflags = subprocess.CREATE_NO_WINDOW

        subprocess.run(
            ["taskkill", "/F", "/T", "/IM", "AgUiApplication.exe"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            startupinfo=startupinfo,
            creationflags=creationflags,
        )
        time.sleep(1)

        # 文件锁释放失败时不要浪费时间创建数百个对象，到保存阶段才报错。
        scenario_file = self.scenario_main_path.parent / "scenarios" / "StarLink_Communication_Scenario.sc"
        if scenario_file.exists():
            try:
                with scenario_file.open("a+b"):
                    pass
            except PermissionError as exc:
                raise RuntimeError(f"旧 STK 进程仍占用场景文件：{scenario_file}") from exc

    def run(self):
        try:
            self.progress_signal.emit("开始场景构建...")
            self.progress_signal.emit(f"脚本路径：{self.scenario_main_path}")

            self._close_all_stk_instances()

            env = os.environ.copy()
            env["SATCOMM_UI_LAUNCH"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            self._process = subprocess.Popen(
                [sys.executable, str(self.scenario_main_path)],
                cwd=str(self.scenario_main_path.parent),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                env=env,
            )
            stdout, stderr = self._process.communicate()

            for line in stdout.splitlines():
                if line.strip():
                    self.progress_signal.emit(line)
            for line in stderr.splitlines():
                if line.strip():
                    self.progress_signal.emit(f"[stderr] {line}")

            if self._cancel_requested:
                self.finished_signal.emit(False, "场景构建已取消。")
                return

            success, message = self.build_result_message(
                self._process.returncode,
                stdout,
                stderr,
            )
            self.finished_signal.emit(success, message)
        except Exception as exc:
            self.finished_signal.emit(False, f"场景构建执行失败：{exc}")
        finally:
            self._process = None
