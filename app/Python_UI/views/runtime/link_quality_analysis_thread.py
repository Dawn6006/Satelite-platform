# -*- coding: utf-8 -*-
"""Run link-quality performance analysis after saving its UI parameters."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

from PyQt5.QtCore import QThread, pyqtSignal

from .analysis_config_mapper import AnalysisConfigMapper
from .ui_config_generator import UIConfigGenerator


class LinkQualityAnalysisThread(QThread):
    """Map link-quality parameters and execute performance_quality.py."""

    status_signal = pyqtSignal(str)
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    SUCCESS_MARKER = "仿真结束。"

    def __init__(self, analysis_script_path: Path, link_quality_config: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.analysis_script_path = Path(analysis_script_path)
        self.project_root = self.analysis_script_path.parent.parent
        self.python_ui_dir = self.project_root / "Python_UI"
        self.ui_config_path = self.python_ui_dir / "ui_config" / "ui_config.py"
        self.link_quality_config = dict(link_quality_config)
        self._process = None
        self._cancel_requested = False

    @classmethod
    def normalize_config(cls, config: Dict[str, Any]) -> Dict[str, Any]:
        """Validate and normalize link-quality page parameters."""
        strategy = cls._required_text(config, "access_handover_strategy", "接入策略")
        handover_threshold = cls._required_float(config, "handover_threshold", "切换门限")
        uplink_service_rate = cls._required_non_negative_float(config, "uplink_service_rate", "上行业务速率")
        downlink_service_rate = cls._required_non_negative_float(config, "downlink_service_rate", "下行业务速率")
        uplink_signaling_rate = cls._required_non_negative_float(config, "uplink_signaling_rate", "上行信令速率")
        downlink_signaling_rate = cls._required_non_negative_float(config, "downlink_signaling_rate", "下行信令速率")
        enabled_system_count = cls._enabled_system_count(config)
        cls._validate_link_capacity_limits(
            config,
            {
                "service_uplink": ("上行业务速率", uplink_service_rate),
                "service_downlink": ("下行业务速率", downlink_service_rate),
                "signaling_uplink": ("上行信令速率", uplink_signaling_rate),
                "signaling_downlink": ("下行信令速率", downlink_signaling_rate),
            },
        )
        if enabled_system_count == 1:
            uplink_service_modulation = cls._required_text(
                config,
                "uplink_service_modulation",
                "上行业务调制方式",
            )
            downlink_service_modulation = cls._required_text(
                config,
                "downlink_service_modulation",
                "下行业务调制方式",
            )
            uplink_signaling_modulation = cls._required_text(
                config,
                "uplink_signaling_modulation",
                "上行信令调制方式",
            )
            downlink_signaling_modulation = cls._required_text(
                config,
                "downlink_signaling_modulation",
                "下行信令调制方式",
            )
        else:
            uplink_service_modulation = None
            downlink_service_modulation = None
            uplink_signaling_modulation = None
            downlink_signaling_modulation = None
        result_metric_selection = str(config.get("result_metric_selection", "") or "").strip()
        result_user_type = str(config.get("result_user_type", "") or "").strip()
        result_user_id = str(config.get("result_user_id", "") or "").strip()

        return {
            "access_handover_strategy": strategy,
            "handover_threshold": handover_threshold,
            "uplink_service_rate": uplink_service_rate,
            "downlink_service_rate": downlink_service_rate,
            "uplink_signaling_rate": uplink_signaling_rate,
            "downlink_signaling_rate": downlink_signaling_rate,
            "uplink_service_modulation": uplink_service_modulation,
            "downlink_service_modulation": downlink_service_modulation,
            "uplink_signaling_modulation": uplink_signaling_modulation,
            "downlink_signaling_modulation": downlink_signaling_modulation,
            "enabled_satellite_system_count": enabled_system_count,
            "enabled_satellite_system_keys": config.get("enabled_satellite_system_keys", ()),
            "link_capacity_modulation_coding_options": config.get(
                "link_capacity_modulation_coding_options", {}
            ),
            "result_metric_selection": result_metric_selection,
            "result_user_type": result_user_type,
            "result_user_id": result_user_id,
        }

    @staticmethod
    def _validate_link_capacity_limits(config, rates_by_link):
        imported = config.get("link_capacity_modulation_coding_options", {}) or {}
        enabled_keys = tuple(config.get("enabled_satellite_system_keys", ()) or ())
        if not enabled_keys and len(imported) == 1:
            enabled_keys = tuple(imported)
        for system_key in enabled_keys:
            system_capacity = imported.get(system_key, {}) or {}
            if not system_capacity:
                continue
            if system_capacity.get("error"):
                raise ValueError(
                    f"{system_key} 链路传输能力文件无法读取：{system_capacity['error']}。"
                )
            for link_key, (label, rate_bps) in rates_by_link.items():
                limit_kbps = (system_capacity.get(link_key, {}) or {}).get(
                    "max_information_rate_kbps"
                )
                if limit_kbps is None:
                    raise ValueError(
                        f"{system_key} 的{label}能力表未找到有效的信息速率 (kbps) 列，"
                        "无法检查输入上限。"
                    )
                if rate_bps > float(limit_kbps) * 1000:
                    raise ValueError(
                        f"{system_key} 的{label}为 {rate_bps / 1000:g} kHz，"
                        f"超过本次导入能力表的最大信息速率 {float(limit_kbps):g} kHz。"
                        "请调低输入值或更换能力表。"
                    )

    @staticmethod
    def _enabled_system_count(config: Dict[str, Any]) -> int:
        value = config.get("enabled_satellite_system_count", 1)
        if value in ("", None):
            value = 1
        try:
            count = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"启用卫星系统数量必须为整数，当前值为 {value!r}。") from exc
        if count <= 0:
            raise ValueError("当前场景没有启用卫星系统。")
        return count

    @staticmethod
    def _required_text(config: Dict[str, Any], key: str, label: str) -> str:
        value = str(config.get(key, "") or "").strip()
        if not value:
            raise ValueError(f"{label}不能为空。")
        return value

    @staticmethod
    def _required_float(config: Dict[str, Any], key: str, label: str) -> float:
        value = config.get(key)
        if value in ("", None):
            raise ValueError(f"{label}不能为空。")
        try:
            return float(str(value).strip())
        except ValueError as exc:
            raise ValueError(f"{label}必须为数字，当前值为 {value!r}。") from exc

    @classmethod
    def _required_non_negative_float(cls, config: Dict[str, Any], key: str, label: str) -> float:
        value = cls._required_float(config, key, label)
        if value < 0:
            raise ValueError(f"{label}不能为负数。")
        return value

    @classmethod
    def build_result_message(cls, return_code: int, stdout: str, stderr: str):
        combined_output = "\n".join(part for part in [stdout, stderr] if part).strip()
        if return_code == 0 and cls.SUCCESS_MARKER in stdout:
            return True, "链路质量评估完成。"

        message = f"链路质量评估失败，返回码：{return_code}"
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
            normalized_config = self.normalize_config(self.link_quality_config)

            if self._cancel_requested:
                self.finished_signal.emit(False, "链路质量评估已取消。")
                return

            self.status_signal.emit("正在更新配置文件...")
            UIConfigGenerator().write_performance_section_config(
                "link_quality",
                normalized_config,
                self.ui_config_path,
            )
            self.status_signal.emit("正在同步正式分析配置...")
            AnalysisConfigMapper(self.project_root).sync_from_ui_config(
                self.ui_config_path,
            )
            if self._cancel_requested:
                self.finished_signal.emit(False, "链路质量评估已取消。")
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

            self.status_signal.emit("正在执行链路质量评估...")
            stdout, stderr = self._communicate_process()
            self._emit_script_logs(stdout, stderr)

            if self._cancel_requested:
                self.finished_signal.emit(False, "链路质量评估已取消。")
                return

            success, message = self.build_result_message(self._process.returncode, stdout, stderr)
            if success:
                self.status_signal.emit("分析完成。")
            self.finished_signal.emit(success, message)
        except Exception as exc:
            self.finished_signal.emit(False, f"链路质量评估执行失败：{exc}")
        finally:
            self._process = None
