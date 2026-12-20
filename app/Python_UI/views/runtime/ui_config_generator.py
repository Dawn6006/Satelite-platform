# -*- coding: utf-8 -*-
"""标准界面配置生成器。"""

from __future__ import annotations

from datetime import datetime
import math
from pathlib import Path
import pprint
import re
from typing import Any, Dict

from Result_Display.Performance_Results.system_display_names import system_display_name

from .config_mapping_utils import write_assignments_atomically


GROUND_STATION_ANTENNA_NUMBER_FIELDS = {
    "ground_antenna_max_eirp": "最大EIRP",
    "ground_antenna_max_gt": "最大G/T",
    "ground_antenna_beam_width": "阵列波束宽度",
}
GROUND_STATION_ANTENNA_KEYS = {
    *GROUND_STATION_ANTENNA_NUMBER_FIELDS,
    "ground_antenna_mode",
}


def ground_station_pattern_relative_path(system_key: str) -> Path:
    system_dir = system_key.replace("system", "System", 1)
    return Path("Input_Files", "System", system_dir, "Ground_Station", "Antenna_Pattern", "Pattern.csv")


STRING_KEY_EXACT = {
    "action",
    "analysis_scope",
    "coverage_metric",
    "display_type",
    "mapping_hint",
    "metric_selection",
    "metric_type",
    "file",
    "format",
    "id",
    "mode",
    "name",
    "path",
    "prefix",
    "scenario_name",
    "source",
    "start_time",
    "status",
    "stop_time",
    "strategy",
    "target_scope",
    "terminal_scope",
    "time_source",
    "title",
    "user_type",
}

STRING_KEY_SUFFIXES = (
    "_action",
    "_file",
    "_format",
    "_hint",
    "_id",
    "_key",
    "_mode",
    "_modulation",
    "_name",
    "_path",
    "_prefix",
    "_scope",
    "_selection",
    "_source",
    "_status",
    "_strategy",
    "_title",
    "_type",
)

NUMERIC_KEY_EXACT = {"max", "min", "value"}

NUMERIC_KEY_SUFFIXES = (
    "_accuracy",
    "_accuracy_deg",
    "_acceleration",
    "_altitude",
    "_angle",
    "_attenuation",
    "_axis",
    "_bandwidth",
    "_bandwidth_hz",
    "_beam_scan_range",
    "_beam_width",
    "_beamwidth",
    "_bps",
    "_cn0",
    "_count",
    "_db",
    "_db_hz",
    "_db_k",
    "_db_per_k",
    "_dbw",
    "_delay",
    "_deviation",
    "_duration",
    "_eccentricity",
    "_eirp",
    "_frequency",
    "_frequency_hz",
    "_gain",
    "_gt",
    "_height",
    "_hz",
    "_inclination",
    "_latitude",
    "_limit",
    "_longitude",
    "_longitudes",
    "_loss",
    "_m",
    "_m_s",
    "_max",
    "_min",
    "_range",
    "_range_values",
    "_rate",
    "_s",
    "_scan_range",
    "_seed",
    "_spacing",
    "_speed",
    "_threshold",
    "_weight",
)

NUMERIC_KEY_PARTS = (
    "altitude",
    "acceleration",
    "apogee",
    "array_count",
    "attenuation",
    "azimuth",
    "bandwidth",
    "beam_count",
    "beam_scan_range",
    "beam_width",
    "beamwidth",
    "cn0",
    "delay",
    "deviation",
    "eccentricity",
    "eirp",
    "frequency",
    "gain",
    "g_over_t",
    "handover_threshold",
    "inclination",
    "latitude",
    "longitude",
    "loss",
    "pitch",
    "rate",
    "scintillation",
    "sidelobe",
    "speed",
    "threshold",
    "weight",
)

NUMBER_PATTERN = re.compile(
    r"^[+-]?(?:(?:\d+(?:\.\d*)?)|(?:\.\d+))(?:[eE][+-]?\d+)?$"
)
NUMBER_LIST_SEPARATOR = re.compile(r"[,;锛岋紱\s]+")


class UIConfigGenerator:
    """将标准界面参数整理为结构化 UI 配置。"""

    def __init__(self, project_root: Path | str | None = None):
        self.project_root = (
            Path(project_root).resolve()
            if project_root is not None
            else Path(__file__).resolve().parents[3]
        )

    def generate_ui_config_text(self, config_data: Dict[str, Any]) -> str:
        """生成标准界面的 ui_config.py 文本内容。"""
        config_data = self._normalize_project_paths(config_data)
        config_data = self._normalize_config_values(config_data)
        ui_scenario_config = self._normalize_config_values(
            self._build_ui_scenario_config(config_data)
        )
        ui_analysis_config = self._normalize_config_values(
            self._build_ui_analysis_config(config_data)
        )
        ui_situation_config = self._normalize_config_values(
            self._build_ui_situation_config(config_data)
        )
        geo_systems = ui_scenario_config.get("geo_systems", {})

        lines = [
            "# -*- coding: utf-8 -*-",
            '"""标准界面自动生成的 UI 配置。每个界面子页面对应一个顶层字典。"""',
            f"# 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "# ===================== 界面来源标记 =====================",
            "UI_MAIN_ENABLED = True",
            "UI_CONFIG_SCHEMA_VERSION = 2",
            'UI_CONFIG_SOURCE = "ui_main"',
            "",
            "# ===================== 场景设定 =====================",
            f"SYSTEM1_CONFIG = {self._format_python_literal(geo_systems.get('system1', {}))}",
            "",
            f"SYSTEM2_CONFIG = {self._format_python_literal(geo_systems.get('system2', {}))}",
            "",
            f"SYSTEM3_CONFIG = {self._format_python_literal(geo_systems.get('system3', {}))}",
            "",
            f"SYSTEM4_CONFIG = {self._format_python_literal(ui_scenario_config.get('system4_leo', {}))}",
            "",
            f"TERMINAL_CONFIG = {self._format_python_literal(ui_scenario_config.get('terminal', {}))}",
            "",
            f"SIMULATION_TIME_CONFIG = {self._format_python_literal(ui_scenario_config.get('scenario', {}))}",
            "",
            "# ===================== 仿真分析与性能评估 =====================",
            f"SYSTEM_COMMON_CONFIG = {self._format_python_literal(ui_analysis_config.get('system_common', {}))}",
            "",
            f"LINK_QUALITY_CONFIG = {self._format_python_literal(ui_analysis_config.get('link_quality', {}))}",
            "",
            f"END_TO_END_PERFORMANCE_CONFIG = {self._format_python_literal(ui_analysis_config.get('end_to_end', {}))}",
            "",
            f"COVERAGE_PERFORMANCE_CONFIG = {self._format_python_literal(ui_analysis_config.get('coverage', {}))}",
            "",
            f"ANTENNA_PATTERN_CONFIG = {self._format_python_literal(ui_analysis_config.get('antenna_pattern', {}))}",
            "",
            "# ===================== 态势展示 =====================",
            f"SITUATION_DISPLAY_CONFIG = {self._format_python_literal(ui_situation_config)}",
            "",
        ]
        return "\n".join(lines)

    @staticmethod
    def _format_python_literal(value: Any) -> str:
        """将配置对象渲染为稳定、可读的 Python 字面量。"""
        return pprint.pformat(value, width=120, sort_dicts=False)

    def _normalize_project_paths(self, value: Any) -> Any:
        """递归将工程目录内的绝对路径转换为工程相对路径。"""
        if isinstance(value, dict):
            return {
                item_key: self._normalize_project_paths(item_value)
                for item_key, item_value in value.items()
            }
        if isinstance(value, list):
            return [self._normalize_project_paths(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self._normalize_project_paths(item) for item in value)
        if not isinstance(value, str) or not value.strip():
            return value

        path = Path(value.strip())
        if not path.is_absolute():
            return value
        try:
            relative_path = path.resolve().relative_to(self.project_root)
        except ValueError:
            return value
        return str(relative_path)

    @classmethod
    def _normalize_config_values(cls, value: Any, key: str = "") -> Any:
        if isinstance(value, dict):
            return {
                item_key: cls._normalize_config_values(item_value, item_key)
                for item_key, item_value in value.items()
            }
        if isinstance(value, list):
            return [cls._normalize_config_values(item, key) for item in value]
        if isinstance(value, tuple):
            return tuple(cls._normalize_config_values(item, key) for item in value)
        if isinstance(value, bool) or value is None:
            return value
        if cls._is_string_key(key):
            return value
        if cls._is_numeric_key(key):
            return cls._normalize_numeric_value(value)
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str) and cls._is_number_text(value.strip()):
            return float(value.strip())
        return value

    @classmethod
    def _normalize_numeric_value(cls, value: Any) -> Any:
        if isinstance(value, bool):
            return value
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return float(value)
        if not isinstance(value, str):
            return value
        text = value.strip()
        if not text:
            return None
        if cls._is_number_text(text):
            return float(text)
        parts = [part for part in NUMBER_LIST_SEPARATOR.split(text) if part]
        if len(parts) > 1 and all(cls._is_number_text(part) for part in parts):
            return [float(part) for part in parts]
        return value

    @staticmethod
    def _is_string_key(key: str) -> bool:
        normalized_key = str(key or "").lower()
        if normalized_key in STRING_KEY_EXACT:
            return True
        return normalized_key.endswith(STRING_KEY_SUFFIXES)

    @staticmethod
    def _is_numeric_key(key: str) -> bool:
        normalized_key = str(key or "").lower()
        if normalized_key in NUMERIC_KEY_EXACT:
            return True
        if normalized_key.endswith(NUMERIC_KEY_SUFFIXES):
            return True
        return any(part in normalized_key for part in NUMERIC_KEY_PARTS)

    @staticmethod
    def _is_number_text(text: str) -> bool:
        return bool(NUMBER_PATTERN.match(text))

    @classmethod
    def _scale_numeric_value(cls, value: Any, factor: float) -> Any:
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, (int, float)):
            return float(value) * factor
        if not isinstance(value, str):
            return value
        text = value.strip()
        if not text:
            return value
        if cls._is_number_text(text):
            return float(text) * factor
        return value

    @classmethod
    def _restore_scene_frequency_units(cls, value: Any, key: str = "") -> Any:
        if isinstance(value, dict):
            return {
                item_key: cls._restore_scene_frequency_units(item_value, item_key)
                for item_key, item_value in value.items()
            }
        if isinstance(value, list):
            return [cls._restore_scene_frequency_units(item, key) for item in value]
        normalized_key = str(key or "").lower()
        if normalized_key.endswith("_carrier_frequency"):
            return cls._scale_numeric_value(value, 1_000_000_000.0)
        if normalized_key.endswith("_bandwidth"):
            return cls._scale_numeric_value(value, 1_000_000.0)
        return value

    @staticmethod
    def _is_import_mode(value: Any) -> bool:
        return str(value or "").strip().lower() in {"import", "file", "pattern"}

    @staticmethod
    def _strip_geo_satellite_antenna_config(geo_systems: Dict[str, Any]) -> Dict[str, Any]:
        """GEO 系统卫星天线使用默认模型时，不再向 ui_config 写入界面天线参数。"""
        geo_systems = dict(geo_systems or {})
        for system_key in ("system1", "system2", "system3"):
            system_config = dict(geo_systems.get(system_key, {}) or {})
            for key in list(system_config):
                if (
                    key.startswith(("ground_antenna_", "ground_beam_"))
                    and key not in GROUND_STATION_ANTENNA_KEYS
                ):
                    system_config.pop(key, None)
            for prefix in ("business_antenna", "signaling_antenna"):
                mode = system_config.get(f"{prefix}_mode", "")
                pattern_file = system_config.get(f"{prefix}_pattern_file", "")
                for key in list(system_config):
                    if key.startswith(f"{prefix}_"):
                        system_config.pop(key, None)
                if mode:
                    system_config[f"{prefix}_mode"] = mode
                if pattern_file and (not mode or UIConfigGenerator._is_import_mode(mode)):
                    system_config[f"{prefix}_pattern_file"] = pattern_file
            geo_systems[system_key] = system_config
        return geo_systems

    @staticmethod
    def _strip_leo_satellite_antenna_config(system4_config: Dict[str, Any]) -> Dict[str, Any]:
        """系统4 LEO 卫星天线使用默认模型时，不再向 ui_config 写入界面天线参数。"""
        system4_config = dict(system4_config or {})
        for key in list(system4_config):
            if (
                key.startswith(("ground_antenna_", "ground_beam_"))
                and key not in GROUND_STATION_ANTENNA_KEYS
            ):
                system4_config.pop(key, None)
        for prefix in (
            "polar_business_antenna",
            "polar_signaling_antenna",
            "tilted_business_antenna",
            "tilted_signaling_antenna",
        ):
            mode = system4_config.get(f"{prefix}_mode", "")
            pattern_file = system4_config.get(f"{prefix}_pattern_file", "")
            for key in list(system4_config):
                if key.startswith(f"{prefix}_"):
                    system4_config.pop(key, None)
            if mode:
                system4_config[f"{prefix}_mode"] = mode
            if pattern_file and (not mode or UIConfigGenerator._is_import_mode(mode)):
                system4_config[f"{prefix}_pattern_file"] = pattern_file
        return system4_config

    def _build_ui_scenario_config(self, config_data: Dict[str, Any]) -> Dict[str, Any]:
        """组织便于后续映射到 scenario_config 的界面配置。"""
        geo_systems = self._restore_scene_frequency_units(config_data.get("geo_systems", {}))
        geo_systems = self._strip_geo_satellite_antenna_config(geo_systems)
        system4_leo = self._restore_scene_frequency_units(config_data.get("system4_leo", {}))
        system4_leo = self._strip_leo_satellite_antenna_config(system4_leo)
        for system_key, system_config in (*geo_systems.items(), ("system4", system4_leo)):
            self._validate_ground_station_antenna(system_key, system_config)
        return {
            "scenario": {
                "start_time": config_data.get("start_time", "01 Jan 2025 00:00:00.000"),
                "stop_time": config_data.get("stop_time", "01 Jan 2025 00:15:00.000"),
            },
            "geo_systems": geo_systems,
            "system4_leo": system4_leo,
            "terminal": self._normalize_terminal_config(config_data.get("terminal", {}) or {}),
        }

    def _validate_ground_station_antenna(self, system_key, system_config):
        system_label = f"{system_display_name(system_key)}地面站"
        for key, field_label in GROUND_STATION_ANTENNA_NUMBER_FIELDS.items():
            value = system_config.get(key)
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{system_label}的{field_label}请输入一个有限数值。")
            if key == "ground_antenna_beam_width" and value <= 0:
                raise ValueError(f"{system_label}的{field_label}应大于 0。")

        if self._is_import_mode(system_config.get("ground_antenna_mode")):
            pattern_file = self.project_root / ground_station_pattern_relative_path(system_key)
            if not pattern_file.is_file():
                raise ValueError(f"{system_label}缺少天线 Pattern CSV 文件，请先导入。")

    def _build_ui_analysis_config(self, config_data: Dict[str, Any]) -> Dict[str, Any]:
        """组织便于后续映射到 analysis_config 的界面配置。"""
        performance_config = config_data.get("performance", {}) or {}
        system_common = performance_config.get("system_common", {}) or {}
        link_quality = performance_config.get("link_quality", {}) or {}
        end_to_end = performance_config.get("end_to_end", {}) or {}
        coverage = performance_config.get("coverage", {}) or {}
        antenna_pattern = performance_config.get("antenna_pattern", {}) or {}

        channel_propagation = {
            "atmospheric_loss_db": system_common.get("atmospheric_loss_edit", system_common.get("atmospheric_loss_db", "")),
            "rain_attenuation_db": system_common.get("rain_attenuation_edit", system_common.get("rain_attenuation_db", "")),
            "shadow_fading_db": system_common.get("shadow_fading_edit", system_common.get("shadow_fading_db", "")),
            "scintillation_loss_db": system_common.get("scintillation_loss_edit", system_common.get("scintillation_loss_db", "")),
        }
        access_handover = {
            "strategy": system_common.get(
                "access_handover_strategy",
                system_common.get("access_strategy_combo", ""),
            ),
            "handover_threshold": system_common.get(
                "handover_threshold",
                system_common.get("handover_threshold_edit", ""),
            ),
        }
        attitude_tracking_error = {
            "tracking_accuracy_deg": system_common.get(
                "tracking_accuracy",
                system_common.get("tracking_accuracy_deg", ""),
            ),
            "attitude_control_deviation_deg": system_common.get(
                "attitude_control_deviation",
                system_common.get("attitude_control_deviation_deg", ""),
            ),
        }

        link_quality = dict(link_quality)
        end_to_end = dict(end_to_end)
        link_quality["access_handover_strategy"] = access_handover["strategy"]
        link_quality["handover_threshold"] = access_handover["handover_threshold"]

        return {
            "system_common": {
                "link_capacity_files": system_common.get("link_capacity_files", {}),
                "link_capacity_modulation_coding_options": system_common.get(
                    "link_capacity_modulation_coding_options", {}
                ),
                "link_demodulation_files": system_common.get("link_demodulation_files", {}),
                "channel_propagation": channel_propagation,
                "access_handover": access_handover,
                "attitude_tracking_error": attitude_tracking_error,
            },
            "link_quality": self._normalize_link_quality_config(link_quality),
            "end_to_end": self._normalize_end_to_end_config(end_to_end),
            "coverage": self._normalize_coverage_config(coverage),
            "antenna_pattern": self._normalize_antenna_pattern_config(antenna_pattern),
        }

    @staticmethod
    def _build_ui_situation_config(config_data: Dict[str, Any]) -> Dict[str, Any]:
        """组织态势展示页配置，节点信息从端到端性能评估页面派生。"""
        performance = config_data.get("performance", {}) or {}
        end_to_end = performance.get("end_to_end", {}) or {}
        nodes = end_to_end.get("nodes", {}) or {}
        return {
            "sender_node_type": end_to_end.get(
                "sender_node_type",
                nodes.get("sender_node_type", end_to_end.get("source_node_type", "")),
            ),
            "sender_node_id": end_to_end.get(
                "sender_node_id",
                nodes.get("sender_node_id", end_to_end.get("source_node_id", "")),
            ),
            "receiver_node_type": end_to_end.get(
                "receiver_node_type",
                nodes.get("receiver_node_type", end_to_end.get("target_node_type", "")),
            ),
            "receiver_node_id": end_to_end.get(
                "receiver_node_id",
                nodes.get("receiver_node_id", end_to_end.get("target_node_id", "")),
            ),
        }

    @staticmethod
    def _normalize_terminal_config(config: Dict[str, Any]) -> Dict[str, Any]:
        """整理终端配置页参数，并提供靠近 scenario_config 的结构。"""

        def build_range(prefix: str, legacy_key: str) -> Dict[str, Any]:
            range_min = config.get(f"{prefix}_min", "")
            range_max = config.get(f"{prefix}_max", "")
            legacy_value = config.get(legacy_key, "")
            if (range_min or range_max) or not legacy_value:
                return {"min": range_min, "max": range_max}
            if isinstance(legacy_value, dict):
                return {
                    "min": legacy_value.get("min", ""),
                    "max": legacy_value.get("max", ""),
                }
            return {"min": legacy_value, "max": ""}

        def build_terminal(prefix: str) -> Dict[str, Any]:
            position = {
                "mode": config.get(f"{prefix}_position_mode", "parameter"),
                "trajectory_file": config.get(f"{prefix}_trajectory_file", ""),
            }
            if prefix == "flying":
                position.update(
                    {
                        "start_position": {
                            "longitude_deg": config.get("flying_start_longitude", ""),
                            "latitude_deg": config.get("flying_start_latitude", ""),
                            "altitude_m": config.get("flying_start_altitude", ""),
                        },
                        "target_position": {
                            "longitude_deg": config.get("flying_target_longitude", ""),
                            "latitude_deg": config.get("flying_target_latitude", ""),
                            "altitude_m": config.get("flying_target_altitude", ""),
                        },
                        "flight_speed_m_s": config.get("flying_speed", ""),
                        "acceleration_m_s2": config.get("flying_acceleration", ""),
                    }
                )
            else:
                position.update(
                    {
                        "longitude_range": build_range(
                            "fixed_longitude_range",
                            "fixed_longitude_range",
                        ),
                        "latitude_range": build_range(
                            "fixed_latitude_range",
                            "fixed_latitude_range",
                        ),
                    }
                )
            return {
                "count": config.get(f"{prefix}_terminal_count", ""),
                "position": position,
                # todo start: stk - 飞行和固定终端独立Sensor扫描范围
                "sensor": {"half_angle": config.get(f"{prefix}_beam_scan_range", "")},
                # todo end: stk - 飞行和固定终端独立Sensor扫描范围
            }

        def build_system_antenna(system_number: int) -> Dict[str, Any]:
            prefix = f"system{system_number}_antenna"
            beam_config = {
                "max_eirp_dbw": config.get(f"{prefix}_max_eirp", ""),
                "max_gt_db_k": config.get(f"{prefix}_max_gt", ""),
                "beam_width_deg": config.get(f"{prefix}_beam_width", ""),
                "beam_scan_range_deg": config.get(f"{prefix}_beam_scan_range", ""),
                "mode": config.get(f"{prefix}_mode", ""),
            }
            mode = config.get(f"{prefix}_mode", "")
            pattern_file = config.get(f"{prefix}_pattern_file", "")
            if pattern_file and (not mode or UIConfigGenerator._is_import_mode(mode)):
                beam_config["antenna_pattern_file"] = pattern_file
            return beam_config

        def build_ttc_stations() -> Dict[str, Any]:
            return {
                "count": config.get("ttc_station_count", ""),
                "position": {
                    "position_file": config.get("ttc_position_file", ""),
                },
                # todo start: stk - 测控站独立Sensor扫描范围
                "sensor": {"half_angle": config.get("ttc_beam_scan_range", "")},
                # todo end: stk - 测控站独立Sensor扫描范围
            }

        return {
            "mobile_terminals": build_terminal("flying"),
            "fixed_terminals": build_terminal("fixed"),
            "ttc_stations": build_ttc_stations(),
            "antenna_systems": {
                f"system{system_number}": build_system_antenna(system_number)
                for system_number in range(1, 5)
            },
        }

    @staticmethod
    def _normalize_link_quality_config(config: Dict[str, Any]) -> Dict[str, Any]:
        """整理链路质量评估页配置。"""
        return {
            "access_handover": {
                "strategy": config.get("access_handover_strategy", config.get("access_strategy_combo", "")),
                "handover_threshold": config.get("handover_threshold", config.get("handover_threshold_edit", "")),
            },
            "required_information_rate": {
                "uplink_service_rate_bps": config.get("uplink_service_rate", ""),
                "downlink_service_rate_bps": config.get("downlink_service_rate", ""),
                "uplink_signaling_rate_bps": config.get("uplink_signaling_rate", ""),
                "downlink_signaling_rate_bps": config.get("downlink_signaling_rate", ""),
                "uplink_service_modulation": config.get("uplink_service_modulation", ""),
                "downlink_service_modulation": config.get("downlink_service_modulation", ""),
                "uplink_signaling_modulation": config.get("uplink_signaling_modulation", ""),
                "downlink_signaling_modulation": config.get("downlink_signaling_modulation", ""),
                "link_capacity_modulation_coding_options": config.get(
                    "link_capacity_modulation_coding_options", {}
                ),
            },
            "result_display": {
                "metric_selection": config.get("result_metric_selection", config.get("metric_selection", "")),
                "user_type": config.get("result_user_type", config.get("user_type", "")),
                "user_id": config.get("result_user_id", config.get("user_id", "")),
            },
        }

    def _normalize_end_to_end_config(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """整理端到端性能评估页配置。"""
        strategy = config.get("path_selection_strategy", config.get("routing_strategy", {})) or {}
        return {
            "nodes": {
                "sender_node_type": config.get("sender_node_type", config.get("sender_type", "")),
                "sender_node_id": config.get("sender_node_id", config.get("sender_id", "")),
                "receiver_node_type": config.get("receiver_node_type", config.get("receiver_type", "")),
                "receiver_node_id": config.get("receiver_node_id", config.get("receiver_id", "")),
            },
            "path_selection_strategy": {
                "max_isl_hops": config.get(
                    "max_isl_hops",
                    strategy.get("max_isl_hops", ""),
                ),
                "delay_weight": config.get(
                    "delay_weight",
                    strategy.get(
                        "delay_weight",
                        config.get("route_transmission_delay_weight", ""),
                    ),
                ),
                "snr_weight": config.get(
                    "snr_weight",
                    strategy.get("snr_weight", ""),
                ),
                "elevation_weight": config.get(
                    "elevation_weight",
                    strategy.get("elevation_weight", ""),
                ),
            },
            "result_display": {
                "metric_selection": config.get("result_metric_selection", config.get("metric_selection", "")),
            },
        }

    @staticmethod
    def _normalize_coverage_config(config: Dict[str, Any]) -> Dict[str, Any]:
        """整理覆盖性能评估页配置。"""
        return {
            "longitude_range": {
                "min": config.get("longitude_range_min", ""),
                "max": config.get("longitude_range_max", ""),
            },
            "latitude_range": {
                "min": config.get("latitude_range_min", ""),
                "max": config.get("latitude_range_max", ""),
            },
            "grid_resolution_deg": config.get(
                "grid_resolution_deg",
                config.get("grid_resolution", ""),
            ),
            "route_visibility": {
                "mobile_terminal_id": config.get("mobile_terminal_id", ""),
                "min_elevation_angle_deg": config.get(
                    "min_elevation_angle",
                    config.get("min_elevation_angle_deg", ""),
                ),
            },
        }

    @staticmethod
    def _normalize_antenna_pattern_config(config: Dict[str, Any]) -> Dict[str, Any]:
        """整理天线方向图评估页配置。"""
        trajectory_attitude_files = config.get("trajectory_attitude_files", [])
        return {
            "cn0_db_hz": config.get("cn0", config.get("cn0_db_hz", "10.0")) or "10.0",
            "output_angle_step_deg": config.get(
                "output_angle_step",
                config.get("output_angle_step_deg", "1.0"),
            ) or "1.0",
            "trajectory_attitude_files": trajectory_attitude_files,
        }

    def write_ui_config(self, config_data: Dict[str, Any], output_path: Path) -> Path:
        """将配置文本写入标准界面的 ui_config.py。"""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(self.generate_ui_config_text(config_data), encoding="utf-8")
        return output_path

    def write_performance_section_config(
        self,
        section_key: str,
        config: Dict[str, Any],
        output_path: Path,
    ) -> Path:
        """只写入一个性能评估页面对应的 UI 配置字典。"""
        section_writers = {
            "link_quality": (
                "LINK_QUALITY_CONFIG",
                self._normalize_link_quality_config,
            ),
            "end_to_end": (
                "END_TO_END_PERFORMANCE_CONFIG",
                self._normalize_end_to_end_config,
            ),
            "coverage": (
                "COVERAGE_PERFORMANCE_CONFIG",
                self._normalize_coverage_config,
            ),
            "antenna_pattern": (
                "ANTENNA_PATTERN_CONFIG",
                self._normalize_antenna_pattern_config,
            ),
        }
        if section_key not in section_writers:
            raise KeyError(f"Unsupported performance section: {section_key}")

        assignment_name, normalizer = section_writers[section_key]
        normalized_config = self._normalize_config_values(
            self._normalize_project_paths(normalizer(config))
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        write_assignments_atomically(output_path, {assignment_name: normalized_config})
        return output_path
