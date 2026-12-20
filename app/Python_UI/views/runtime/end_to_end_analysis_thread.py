# -*- coding: utf-8 -*-
"""Run end-to-end routing analysis after mapping UI parameters."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from PyQt5.QtCore import QThread, pyqtSignal

from .routing_config_mapper import RoutingConfigMapper
from .ui_config_generator import UIConfigGenerator


class EndToEndAnalysisThread(QThread):
    """Map end-to-end parameters and execute routing_runner.py."""

    status_signal = pyqtSignal(str)
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    NODE_TYPE_ALIASES = {
        "flying_terminal": "flying_terminal",
        "fixed_terminal": "fixed_terminal",
        "satellite": "satellite",
        "ground_station": "ground_station",
        "ttc_station": "ttc_station",
        "飞行终端": "flying_terminal",
        "移动终端": "flying_terminal",
        "固定终端": "fixed_terminal",
        "地面终端": "fixed_terminal",
        "卫星": "satellite",
        "LEO卫星": "satellite",
        "GEO卫星": "satellite",
        "地面站": "ground_station",
        "测控站": "ttc_station",
        "TTC测控站": "ttc_station",
    }
    def __init__(self, routing_script_path: Path, end_to_end_config: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.routing_script_path = Path(routing_script_path)
        self.project_root = self.routing_script_path.parents[3]
        self.python_ui_dir = self.project_root / "Python_UI"
        self.ui_config_path = self.python_ui_dir / "ui_config" / "ui_config.py"
        self.routing_config_path = self.routing_script_path.with_name("routing_config.py")
        self.end_to_end_config = dict(end_to_end_config)
        self._process = None
        self._cancel_requested = False

    @classmethod
    def normalize_config(
        cls,
        config: Dict[str, Any],
        routing_defaults: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Validate page parameters before writing ui_config.py and routing_config.py."""
        normalized = dict(config)

        sender_node_id = cls._text(config, "sender_node_id")
        sender_node_type = cls._text(config, "sender_node_type")
        if sender_node_id or sender_node_type:
            normalized["sender_node_type"] = cls._normalize_node_type(
                sender_node_type,
                sender_node_id,
                routing_defaults.get("source_node_type"),
                "发送节点类型",
            )

        receiver_node_id = cls._text(config, "receiver_node_id")
        receiver_node_type = cls._text(config, "receiver_node_type")
        if receiver_node_id or receiver_node_type:
            normalized["receiver_node_type"] = cls._normalize_node_type(
                receiver_node_type,
                receiver_node_id,
                routing_defaults.get("target_node_type"),
                "接收节点类型",
            )

        if (
            sender_node_id
            and receiver_node_id
            and sender_node_id == receiver_node_id
            and normalized.get("sender_node_type") == normalized.get("receiver_node_type")
        ):
            raise ValueError(
                f"发送节点和接收节点不能是同一个节点：{sender_node_id}。"
                "请在端到端性能评估页面选择两个不同的节点。"
            )

        if (
            normalized.get("sender_node_type") == "ground_station"
            and normalized.get("receiver_node_type") == "ground_station"
        ):
            raise ValueError("不支持发送节点和接收节点均为地面站。")

        max_isl_hops = RoutingConfigMapper._required_non_negative_int(
            cls._text(config, "max_isl_hops")
        )
        delay_weight = RoutingConfigMapper._required_non_negative_float(
            cls._text(config, "delay_weight")
        )
        snr_weight = RoutingConfigMapper._required_non_negative_float(
            cls._text(config, "snr_weight")
        )
        elevation_weight = RoutingConfigMapper._required_non_negative_float(
            cls._text(config, "elevation_weight")
        )
        weight_total = delay_weight + snr_weight + elevation_weight
        if abs(weight_total - 1.0) > 1e-6:
            raise ValueError(
                "路径选择策略中传输时延权重、SNR权重、仰角权重之和必须等于1，"
                f"当前为{weight_total:g}。"
            )

        normalized.update(
            {
                "max_isl_hops": max_isl_hops,
                "delay_weight": delay_weight,
                "snr_weight": snr_weight,
                "elevation_weight": elevation_weight,
            }
        )
        return normalized

    @staticmethod
    def _text(config: Dict[str, Any], key: str) -> str:
        return str(config.get(key, "") or "").strip()

    @classmethod
    def _normalize_node_type(
        cls,
        value: str,
        node_id: str,
        fallback: Optional[str],
        label: str,
    ) -> str:
        if value:
            normalized = cls.NODE_TYPE_ALIASES.get(value, cls.NODE_TYPE_ALIASES.get(value.lower()))
            if normalized is None:
                raise ValueError(f"{label}不支持：{value!r}。")
            return normalized

        inferred = cls._infer_node_type(node_id)
        if inferred is not None:
            return inferred

        if fallback:
            return str(fallback)

        raise ValueError(f"{label}不能为空，且无法从节点 ID {node_id!r} 推断。")

    @staticmethod
    def _infer_node_type(node_id: str) -> Optional[str]:
        if node_id.startswith(("LEO_", "GEO_")):
            return "satellite"
        if node_id.startswith("GroundStation"):
            return "ground_station"
        if node_id.startswith("TTC_Station"):
            return "ttc_station"
        if node_id.startswith("Flying_Terminal"):
            return "flying_terminal"
        if node_id.startswith("Fixed_Terminal"):
            return "fixed_terminal"
        return None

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

    def _load_routing_defaults(self) -> Dict[str, Any]:
        module = RoutingConfigMapper._load_module(self.routing_config_path, "routing_config_runtime")
        return dict(getattr(module, "ROUTING_CONFIG", {}) or {})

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

    def _build_result_message(self, return_code: int, stdout: str, stderr: str):
        combined_output = "\n".join(part for part in [stdout, stderr] if part).strip()
        if return_code == 0:
            result_dir = self.project_root / "Output_Files" / "Route_Results"
            route_result = result_dir / "ui_route_result.csv"
            if route_result.exists():
                return True, f"端到端性能评估完成。\n\n结果目录：{result_dir}"
            return True, "端到端性能评估完成。"

        message = f"端到端性能评估失败，返回码：{return_code}"
        if combined_output:
            message += f"\n\n日志输出：\n{self._tail_text(combined_output)}"
        return False, message

    def run(self):
        try:
            self.status_signal.emit("正在读取页面参数...")
            routing_defaults = self._load_routing_defaults()
            normalized_config = self.normalize_config(self.end_to_end_config, routing_defaults)

            if self._cancel_requested:
                self.finished_signal.emit(False, "端到端性能评估已取消。")
                return

            self.status_signal.emit("正在更新配置文件...")
            UIConfigGenerator().write_performance_section_config(
                "end_to_end",
                normalized_config,
                self.ui_config_path,
            )
            RoutingConfigMapper(self.project_root).sync_from_ui_config(self.ui_config_path)

            if self._cancel_requested:
                self.finished_signal.emit(False, "端到端性能评估已取消。")
                return

            self.status_signal.emit("正在启动分析脚本...")
            env = os.environ.copy()
            env["SATCOMM_UI_LAUNCH"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            self._process = subprocess.Popen(
                [sys.executable, "-u", str(self.routing_script_path)],
                cwd=str(self.project_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                env=env,
            )

            self.status_signal.emit("正在执行端到端性能评估...")
            stdout, stderr = self._communicate_process()
            self._emit_script_logs(stdout, stderr)

            if self._cancel_requested:
                self.finished_signal.emit(False, "端到端性能评估已取消。")
                return

            success, message = self._build_result_message(self._process.returncode, stdout, stderr)
            if success:
                self.status_signal.emit("分析完成。")
            self.finished_signal.emit(success, message)
        except Exception as exc:
            self.finished_signal.emit(False, f"端到端性能评估执行失败：{exc}")
        finally:
            self._process = None
