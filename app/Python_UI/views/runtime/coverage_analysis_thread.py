# -*- coding: utf-8 -*-
"""Run coverage-performance analysis after mapping its UI parameters."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict

from PyQt5.QtCore import QThread, pyqtSignal

from .performance_config_mapper import PerformanceConfigMapper
from .ui_config_generator import UIConfigGenerator


class CoverageAnalysisThread(QThread):
    """Map coverage parameters and execute one coverage-performance script."""

    status_signal = pyqtSignal(str)
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    ANALYSIS_SPECS = {
        "region": {
            "label": "区域覆盖性分析",
            "section_key": "coverage_region",
            "success_marker": "Coverage 批量分析完成",
        },
        "route_visibility": {
            "label": "航线可见性分析",
            "section_key": "coverage_route_visibility",
            "success_marker": "Individual Strand Access 图片已生成",
            "empty_result_marker": "NO_VISIBLE_SATELLITES:",
        },
    }

    def __init__(
        self,
        analysis_report_path: Path,
        coverage_config: Dict[str, Any],
        analysis_kind: str = "region",
        parent=None,
    ):
        super().__init__(parent)
        if analysis_kind not in self.ANALYSIS_SPECS:
            raise ValueError(f"Unsupported coverage analysis kind: {analysis_kind}")
        self.analysis_report_path = Path(analysis_report_path)
        self.project_root = self.analysis_report_path.parent.parent
        self.python_ui_dir = self.project_root / "Python_UI"
        self.ui_config_path = self.python_ui_dir / "ui_config" / "ui_config.py"
        self.coverage_config = dict(coverage_config)
        self.analysis_kind = analysis_kind
        self.analysis_spec = self.ANALYSIS_SPECS[analysis_kind]
        self._process = None
        self._cancel_requested = False
        self._stk_ui_app = None

    @classmethod
    def normalize_config(cls, config: Dict[str, Any], analysis_kind: str = "region") -> Dict[str, Any]:
        """Validate and normalize coverage-page parameters for one analysis module."""
        normalized = {
            "longitude_range_min": str(config.get("longitude_range_min", "") or "").strip(),
            "longitude_range_max": str(config.get("longitude_range_max", "") or "").strip(),
            "latitude_range_min": str(config.get("latitude_range_min", "") or "").strip(),
            "latitude_range_max": str(config.get("latitude_range_max", "") or "").strip(),
            "grid_resolution_deg": str(config.get("grid_resolution_deg", "") or "").strip(),
            "mobile_terminal_id": str(config.get("mobile_terminal_id", "") or "").strip(),
            "min_elevation_angle": str(config.get("min_elevation_angle", "") or "").strip(),
        }

        if analysis_kind == "region":
            longitude_min = cls._required_float(config, "longitude_range_min", "经度最小值")
            longitude_max = cls._required_float(config, "longitude_range_max", "经度最大值")
            latitude_min = cls._required_float(config, "latitude_range_min", "纬度最小值")
            latitude_max = cls._required_float(config, "latitude_range_max", "纬度最大值")
            grid_resolution = cls._required_float(config, "grid_resolution_deg", "网格分辨率")

            if not -180 <= longitude_min <= 180:
                raise ValueError("经度最小值必须位于 -180 到 180 度之间。")
            if not -180 <= longitude_max <= 180:
                raise ValueError("经度最大值必须位于 -180 到 180 度之间。")
            if longitude_min >= longitude_max:
                raise ValueError("经度最大值必须大于经度最小值。")
            if not -90 <= latitude_min <= 90:
                raise ValueError("纬度最小值必须位于 -90 到 90 度之间。")
            if not -90 <= latitude_max <= 90:
                raise ValueError("纬度最大值必须位于 -90 到 90 度之间。")
            if latitude_min >= latitude_max:
                raise ValueError("纬度最大值必须大于纬度最小值。")
            if grid_resolution <= 0:
                raise ValueError("网格分辨率必须大于 0 度。")

            normalized.update(
                {
                    "longitude_range_min": longitude_min,
                    "longitude_range_max": longitude_max,
                    "latitude_range_min": latitude_min,
                    "latitude_range_max": latitude_max,
                    "grid_resolution_deg": grid_resolution,
                }
            )
            return normalized

        if analysis_kind != "route_visibility":
            raise ValueError(f"Unsupported coverage analysis kind: {analysis_kind}")

        mobile_terminal_id = str(config.get("mobile_terminal_id", "") or "").strip()
        if not mobile_terminal_id:
            raise ValueError("可移动终端ID不能为空。")
        min_elevation_angle = cls._required_float(config, "min_elevation_angle", "仰角约束")
        if not 0 <= min_elevation_angle <= 90:
            raise ValueError("仰角约束必须位于 0 到 90 度之间。")

        normalized.update(
            {
                "mobile_terminal_id": mobile_terminal_id,
                "min_elevation_angle": min_elevation_angle,
            }
        )
        return normalized

    @staticmethod
    def _required_float(config: Dict[str, Any], key: str, label: str) -> float:
        value = config.get(key)
        if value in ("", None):
            raise ValueError(f"{label}不能为空。")
        try:
            return float(str(value).strip())
        except ValueError as exc:
            raise ValueError(f"{label}必须是数字，当前值为 {value!r}。") from exc

    def build_result_message(self, return_code: int, stdout: str, stderr: str):
        combined_output = "\n".join(part for part in [stdout, stderr] if part).strip()
        empty_result_marker = self.analysis_spec.get("empty_result_marker")
        if return_code == 0 and empty_result_marker:
            for line in stdout.splitlines():
                if line.startswith(empty_result_marker):
                    message = line[len(empty_result_marker):].strip().replace(r"\n", "\n")
                    return (
                        True,
                        message
                        or f"{self.analysis_spec['label']}完成，未发现有效结果。",
                    )
        if return_code == 0 and self.analysis_spec["success_marker"] in stdout:
            return True, f"{self.analysis_spec['label']}完成。"

        message = f"{self.analysis_spec['label']}失败，返回码：{return_code}"
        if (
            return_code != 0
            and self.analysis_kind == "route_visibility"
            and any(
                line.strip() == "ERROR: No service path meets the minimum service duration in this TXT"
                for line in combined_output.splitlines()
            )
        ):
            message = f"可见时间段太短，无法满足最短服务时长要求。\n\n{message}"
        if combined_output:
            message += f"\n\n日志输出：\n{self._tail_text(combined_output)}"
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

    def _ensure_stk_application(self):
        """Reuse a running STK11 instance or create one before report execution."""
        from comtypes.client import CreateObject, GetActiveObject

        try:
            self._stk_ui_app = GetActiveObject("STK11.Application")
            self.log_signal.emit("已连接到正在运行的 STK11。")
        except Exception:
            self.log_signal.emit("未检测到正在运行的 STK11，正在启动 STK11...")
            self._stk_ui_app = CreateObject("STK11.Application")

        self._stk_ui_app.Visible = True
        self._stk_ui_app.UserControl = True

        for _attempt in range(15):
            try:
                root = self._stk_ui_app.Personality2
                root.UnitPreferences
                self.log_signal.emit("STK11 已准备完成。")
                return
            except Exception:
                time.sleep(1)
        raise RuntimeError("STK11 启动超时。")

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
        comtypes_module = None
        try:
            self.status_signal.emit("正在读取页面参数...")
            normalized_config = self.normalize_config(self.coverage_config, self.analysis_kind)

            if self._cancel_requested:
                self.finished_signal.emit(False, f"{self.analysis_spec['label']}已取消。")
                return

            self.status_signal.emit("正在更新配置文件...")
            UIConfigGenerator().write_performance_section_config(
                "coverage",
                normalized_config,
                self.ui_config_path,
            )
            PerformanceConfigMapper(self.project_root).sync_section_from_ui_config(
                self.analysis_spec["section_key"],
                self.ui_config_path,
            )

            if self._cancel_requested:
                self.finished_signal.emit(False, f"{self.analysis_spec['label']}已取消。")
                return

            import comtypes as comtypes_module

            comtypes_module.CoInitialize()
            self.status_signal.emit("正在启动分析脚本...")
            self._ensure_stk_application()

            if self._cancel_requested:
                self.finished_signal.emit(False, f"{self.analysis_spec['label']}已取消。")
                return

            env = os.environ.copy()
            env["SATCOMM_UI_LAUNCH"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            self._process = subprocess.Popen(
                [sys.executable, "-u", str(self.analysis_report_path)],
                cwd=str(self.project_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                env=env,
            )

            self.status_signal.emit(f"正在执行{self.analysis_spec['label']}...")
            stdout, stderr = self._communicate_process()
            self._emit_script_logs(stdout, stderr)

            if self._cancel_requested:
                self.finished_signal.emit(False, f"{self.analysis_spec['label']}已取消。")
                return

            success, message = self.build_result_message(self._process.returncode, stdout, stderr)
            if success:
                self.status_signal.emit("分析完成。")
            self.finished_signal.emit(success, message)
        except Exception as exc:
            label = getattr(self, "analysis_spec", {}).get("label", "覆盖性能评估")
            self.finished_signal.emit(False, f"{label}执行失败：{exc}")
        finally:
            self._process = None
            if comtypes_module is not None:
                comtypes_module.CoUninitialize()
