# -*- coding: utf-8 -*-
"""Run antenna-pattern performance analysis after mapping its UI parameters."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

from PyQt5.QtCore import QThread, pyqtSignal

from .performance_config_mapper import PerformanceConfigMapper
from .ui_config_generator import UIConfigGenerator


class AntennaPatternAnalysisThread(QThread):
    """Map antenna-pattern parameters and execute performance_antenna_pattern.py."""

    status_signal = pyqtSignal(str)
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    SUCCESS_MARKER = "仿真结束。"

    def __init__(self, analysis_script_path: Path, antenna_config: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.analysis_script_path = Path(analysis_script_path)
        self.project_root = self.analysis_script_path.parent.parent
        self.python_ui_dir = self.project_root / "Python_UI"
        self.ui_config_path = self.python_ui_dir / "ui_config" / "ui_config.py"
        self.antenna_config = dict(antenna_config)
        self._process = None
        self._cancel_requested = False

    @classmethod
    def normalize_config(cls, config: Dict[str, Any], project_root: Path) -> Dict[str, Any]:
        """Validate and normalize antenna-pattern page parameters."""
        if "output_angle_step" not in config and "output_angle_step_deg" in config:
            config = dict(config)
            config["output_angle_step"] = config.get("output_angle_step_deg")
        cn0 = cls._required_float(config, "cn0", "C/N0")
        output_angle_step = cls._required_float(config, "output_angle_step", "方向图角度间隔")
        if output_angle_step not in (0.5, 1.0):
            raise ValueError("方向图角度间隔只能选择 0.5 或 1.0。")

        trajectory_files = config.get("trajectory_attitude_files", [])
        if not isinstance(trajectory_files, (list, tuple)) or not trajectory_files:
            raise ValueError("轨迹与姿态文件不能为空。")

        normalized_files: List[str] = []
        for index, file_path in enumerate(trajectory_files):
            file_text = str(file_path or "").strip()
            if not file_text:
                raise ValueError(f"第 {index + 1} 个轨迹与姿态文件路径为空。")
            candidate = Path(file_text)
            if not candidate.is_absolute():
                candidate = project_root / candidate
            candidate = candidate.resolve()
            if not candidate.is_file():
                raise ValueError(f"轨迹与姿态文件不存在：{file_text}")
            try:
                normalized_files.append(str(candidate.relative_to(project_root.resolve())))
            except ValueError:
                normalized_files.append(str(candidate))

        return {
            "cn0": cn0,
            "output_angle_step": output_angle_step,
            "trajectory_attitude_files": normalized_files,
        }

    @staticmethod
    def _required_float(config: Dict[str, Any], key: str, label: str) -> float:
        value = config.get(key)
        if value in ("", None):
            raise ValueError(f"{label}不能为空。")
        try:
            return float(str(value).strip())
        except ValueError as exc:
            raise ValueError(f"{label}必须为数字，当前值为 {value!r}。") from exc

    @staticmethod
    def _optional_float(config: Dict[str, Any], key: str, label: str):
        value = config.get(key)
        if value in ("", None):
            return None
        try:
            return float(str(value).strip())
        except ValueError as exc:
            raise ValueError(f"{label}必须为数字，当前值为 {value!r}。") from exc

    @classmethod
    def build_result_message(cls, return_code: int, stdout: str, stderr: str):
        combined_output = "\n".join(part for part in [stdout, stderr] if part).strip()
        if return_code == 0 and cls.SUCCESS_MARKER in stdout:
            return True, "天线方向图评估完成。"

        message = f"天线方向图评估失败，返回码：{return_code}"
        if combined_output:
            message += f"\n\n日志输出：\n{cls._tail_text(combined_output)}"
        return False, message

    @staticmethod
    def _tail_text(text: str, limit: int = 3000) -> str:
        if len(text) <= limit:
            return text
        return "...\n" + text[-limit:]

    def cancel(self):
        """Request cancellation and terminate the analysis process if it is running."""
        self._cancel_requested = True
        process = self._process
        if process is not None and process.poll() is None:
            process.terminate()

    def _communicate_process(self):
        stdout = ""
        stderr = ""
        while True:
            try:
                stdout, stderr = self._process.communicate(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                if not self._cancel_requested:
                    continue
                self._process.terminate()
                try:
                    stdout, stderr = self._process.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    stdout, stderr = self._process.communicate()
                break
        return stdout or "", stderr or ""

    def _emit_script_logs(self, stdout: str, stderr: str) -> None:
        for line in stdout.splitlines():
            if line.strip():
                self.log_signal.emit(line)
        for line in stderr.splitlines():
            if line.strip():
                self.log_signal.emit(f"[stderr] {line}")

    def run(self):
        try:
            self.status_signal.emit("正在读取页面参数...")
            normalized_config = self.normalize_config(self.antenna_config, self.project_root)

            if self._cancel_requested:
                self.finished_signal.emit(False, "天线方向图评估已取消。")
                return

            self.status_signal.emit("正在更新配置文件...")
            UIConfigGenerator().write_performance_section_config(
                "antenna_pattern",
                normalized_config,
                self.ui_config_path,
            )
            PerformanceConfigMapper(self.project_root).sync_section_from_ui_config(
                "antenna_pattern",
                self.ui_config_path,
            )

            if self._cancel_requested:
                self.finished_signal.emit(False, "天线方向图评估已取消。")
                return

            self.status_signal.emit("正在启动分析脚本...")
            env = os.environ.copy()
            env["SATCOMM_UI_LAUNCH"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            self._process = subprocess.Popen(
                [sys.executable, "-u", str(self.analysis_script_path)],
                cwd=str(self.project_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                env=env,
            )

            self.status_signal.emit("正在执行天线方向图评估...")
            stdout, stderr = self._communicate_process()
            self._emit_script_logs(stdout, stderr)

            if self._cancel_requested:
                self.finished_signal.emit(False, "天线方向图评估已取消。")
                return

            success, message = self.build_result_message(self._process.returncode, stdout, stderr)
            if success:
                self.status_signal.emit("分析完成。")
            self.finished_signal.emit(success, message)
        except Exception as exc:
            self.finished_signal.emit(False, f"天线方向图评估执行失败：{exc}")
        finally:
            self._process = None
