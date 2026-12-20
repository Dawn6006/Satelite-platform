# -*- coding: utf-8 -*-
"""Shared helpers for mapping UI dictionaries into formal config files."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
import ast
import os
from pathlib import Path
import pprint
import re
import sys
import tempfile
import types
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


from Result_Display.Performance_Results.system_display_names import system_display_name

EMPTY_VALUES = ("", None)
MISSING = object()

UI_CONFIG_ROOT_LABELS = {
    "SYSTEM1_CONFIG": system_display_name("system1"),
    "SYSTEM2_CONFIG": system_display_name("system2"),
    "SYSTEM3_CONFIG": system_display_name("system3"),
    "SYSTEM4_CONFIG": system_display_name("system4"),
    "TERMINAL_CONFIG": "终端配置",
    "SIMULATION_TIME_CONFIG": "仿真时间配置",
    "SYSTEM_COMMON_CONFIG": "系统通用配置",
    "LINK_QUALITY_CONFIG": "链路质量评估",
    "END_TO_END_PERFORMANCE_CONFIG": "端到端性能评估",
    "COVERAGE_PERFORMANCE_CONFIG": "覆盖性能评估",
    "ANTENNA_PATTERN_CONFIG": "天线方向图评估",
    "SITUATION_DISPLAY_CONFIG": "态势展示",
}

UI_PARAMETER_KEY_LABELS = {
    "start_time": "仿真开始时间",
    "stop_time": "仿真结束时间",
    "geo_satellite_count": "GEO卫星数量",
    "geo_satellite1_longitude": "GEO卫星1经度",
    "geo_satellite2_longitude": "GEO卫星2经度",
    "geo_satellite3_longitude": "GEO卫星3经度",
    "ground_station_count": "地面站数量",
    "ground_longitude_range": "地面站经度范围",
    "ground_latitude_range": "地面站纬度范围",
    "ground_position_mode": "地面站位置配置方式",
    "polar_orbit_plane_count": "极轨卫星轨道面数量",
    "polar_satellite_count": "极轨卫星每轨卫星数量",
    "polar_semi_major_axis": "极轨卫星半长轴",
    "polar_eccentricity": "极轨卫星偏心率",
    "polar_inclination": "极轨卫星轨道倾角",
    "polar_position_mode": "极轨卫星位置配置方式",
    "tilted_orbit_plane_count": "倾斜轨卫星轨道面数量",
    "tilted_satellite_count": "倾斜轨卫星每轨卫星数量",
    "tilted_semi_major_axis": "倾斜轨卫星半长轴",
    "tilted_eccentricity": "倾斜轨卫星偏心率",
    "tilted_inclination": "倾斜轨卫星轨道倾角",
    "tilted_position_mode": "倾斜轨卫星位置配置方式",
    "flight_speed_m_s": "飞行速度",
    "acceleration_m_s2": "加速度",
    "longitude_deg": "经度",
    "latitude_deg": "纬度",
    "altitude_m": "高度",
    "array_max_gain_db": "阵列最大增益",
    "element_max_gain_db": "阵元最大增益",
    "pitch_3db_beamwidth_deg": "阵元俯仰面3dB波束宽度",
    "azimuth_3db_beamwidth_deg": "阵元方位面3dB波束宽度",
    "horizontal_array_count": "横排方向阵元数量",
    "vertical_array_count": "纵列方向阵元数量",
    "max_attenuation_db": "阵元最大衰减",
    "sidelobe_limit_db": "阵元旁瓣电平限制",
    "beam_scan_range_deg": "波束扫描范围",
    "max_eirp_dbw": "最大EIRP",
    "max_gt_db_k": "最大G/T",
    "atmospheric_loss_db": "大气损耗",
    "rain_attenuation_db": "降雨衰减",
    "shadow_fading_db": "阴影衰落",
    "scintillation_loss_db": "闪烁损失",
    "strategy": "接入策略",
    "handover_threshold": "切换门限",
    "uplink_service_rate_bps": "上行业务速率",
    "downlink_service_rate_bps": "下行业务速率",
    "uplink_signaling_rate_bps": "上行信令速率",
    "downlink_signaling_rate_bps": "下行信令速率",
    "uplink_service_modulation": "上行业务调制方式",
    "downlink_service_modulation": "下行业务调制方式",
    "uplink_signaling_modulation": "上行信令调制方式",
    "downlink_signaling_modulation": "下行信令调制方式",
    "tracking_accuracy_deg": "跟踪精度",
    "attitude_control_deviation_deg": "姿态控制偏差",
    "sender_node_type": "发送节点类型",
    "sender_node_id": "发送节点ID",
    "receiver_node_type": "接收节点类型",
    "receiver_node_id": "接收节点ID",
    "user_service_rate_bps": "用户业务速率",
    "route_hop_weight": "跳数权重",
    "route_transmission_delay_weight": "传输时延权重",
    "route_visible_duration_weight": "可见时长权重",
    "path_selection_strategy": "路径选择策略",
    "max_isl_hops": "星间最大跳数",
    "delay_weight": "传输时延权重",
    "snr_weight": "SNR权重",
    "elevation_weight": "仰角权重",
    "mobile_terminal_id": "可移动终端ID",
    "min_elevation_angle_deg": "仰角约束",
    "cn0_db_hz": "目标C/N₀",
    "output_angle_step_deg": "方向图角度间隔",
    "trajectory_attitude_files": "轨迹与姿态文件",
    "node_type": "节点类型",
    "node_id": "节点ID",
    "pattern_file": "天线方向图文件",
    "trajectory_file": "轨迹文件",
    "longitude_range": "经度范围",
    "latitude_range": "纬度范围",
    "grid_resolution_deg": "网格分辨率",
    "start_position": "飞行终端起始位置",
    "target_position": "飞行终端目标位置",
}

UI_PARAMETER_GROUP_PREFIXES = (
    ("polar_business_antenna", "极轨业务天线"),
    ("polar_signaling_antenna", "极轨信令天线"),
    ("tilted_business_antenna", "倾斜轨业务天线"),
    ("tilted_signaling_antenna", "倾斜轨信令天线"),
    ("polar_business_beam", "极轨业务波束"),
    ("polar_signaling_beam", "极轨信令波束"),
    ("tilted_business_beam", "倾斜轨业务波束"),
    ("tilted_signaling_beam", "倾斜轨信令波束"),
    ("business_antenna", "业务天线"),
    ("signaling_antenna", "信令天线"),
    ("business_beam", "业务波束"),
    ("signaling_beam", "信令波束"),
)

UI_PARAMETER_GROUP_SUFFIX_LABELS = {
    "tx_beam_count": "发射波束数量",
    "rx_beam_count": "接收波束数量",
    "uplink_carrier_frequency": "上行载波频率",
    "downlink_carrier_frequency": "下行载波频率",
    "uplink_bandwidth": "上行带宽",
    "downlink_bandwidth": "下行带宽",
    "max_eirp": "最大EIRP",
    "max_gt": "最大G/T",
    "beam_width": "阵列波束宽度",
    "beam_scan_range": "波束扫描范围",
    "array_max_gain": "阵列最大增益",
    "element_max_gain": "阵元最大增益",
    "pitch_3db_beamwidth": "阵元俯仰面3dB波束宽度",
    "azimuth_3db_beamwidth": "阵元方位面3dB波束宽度",
    "horizontal_array_count": "横排方向阵元数量",
    "vertical_array_count": "纵列方向阵元数量",
    "max_attenuation": "阵元最大衰减",
    "sidelobe_limit": "阵元旁瓣电平限制",
    "mode": "配置方式",
    "pattern_file": "方向图文件",
}


def ui_parameter_display_name(path: str) -> str:
    """Return the visible UI label corresponding to one ui_config field path."""
    parts = str(path or "").split(".")
    root_label = UI_CONFIG_ROOT_LABELS.get(parts[0], "") if parts else ""
    leaf = parts[-1] if parts else str(path or "")
    parent = parts[-2] if len(parts) > 1 else ""

    field_label = ""
    if leaf in {"min", "max"}:
        range_labels = {
            "ground_longitude_range": "地面站经度范围",
            "ground_latitude_range": "地面站纬度范围",
            "longitude_range": "经度范围",
            "latitude_range": "纬度范围",
        }
        range_label = range_labels.get(parent, parent)
        bound_label = "最小值" if leaf == "min" else "最大值"
        field_label = f"{range_label}{bound_label}"
    elif leaf == "count":
        count_labels = {
            "mobile_terminals": "飞行终端数量",
            "fixed_terminals": "固定终端数量",
            "ttc_stations": "测控站数量",
        }
        field_label = count_labels.get(parent, "数量")
    elif leaf == "mode":
        if "antenna_systems" in parts:
            field_label = "天线配置方式"
        else:
            field_label = "位置配置方式"
    else:
        field_label = UI_PARAMETER_KEY_LABELS.get(leaf, "")

    if not field_label:
        for prefix, group_label in UI_PARAMETER_GROUP_PREFIXES:
            marker = f"{prefix}_"
            if not leaf.startswith(marker):
                continue
            suffix = leaf[len(marker):]
            suffix_label = UI_PARAMETER_GROUP_SUFFIX_LABELS.get(suffix, suffix)
            field_label = f"{group_label}{suffix_label}"
            break

    if "antenna_systems" in parts:
        try:
            system_index = parts.index("antenna_systems") + 1
            system_key = parts[system_index]
            if system_key.startswith("system"):
                field_label = f"{system_display_name(system_key)}天线{field_label}"
        except (ValueError, IndexError):
            pass

    if not field_label:
        field_label = leaf or str(path or "")
    return f"{root_label} - {field_label}" if root_label else field_label


class ParameterMappingError(RuntimeError):
    """Identify the exact UI and formal-config fields involved in a failure."""

    def __init__(self, sources: Sequence[str], target: str, cause: Exception):
        self.sources = tuple(sources)
        self.target = target
        self.cause = cause
        source_text = "、".join(self.sources)
        display_text = "、".join(
            ui_parameter_display_name(source)
            for source in self.sources
        )
        super().__init__(
            f"界面参数“{display_text}”同步失败。\n"
            f"参数路径：{source_text}\n"
            f"目标参数：{target}\n"
            f"错误信息：{cause}"
        )


class DuplicateConfigAssignmentError(RuntimeError):
    """Report duplicate top-level assignments that make earlier writes ineffective."""

    def __init__(self, path: Path, duplicates: Dict[str, List[int]]):
        self.path = path
        self.duplicates = duplicates
        duplicate_lines = [
            f"{name}（第{'、'.join(str(line) for line in lines)}行）"
            for name, lines in duplicates.items()
        ]
        super().__init__(
            "配置文件中存在重复的顶层参数定义：\n" + "\n".join(duplicate_lines)
        )


@dataclass(frozen=True)
class FieldMapping:
    """Describe one UI value -> formal-config value mapping."""

    sources: Tuple[str, ...]
    target: str
    transform: str | Callable[[Any], Any] = "identity"
    allow_empty: bool = False
    optional: bool = False


@dataclass(frozen=True)
class DictionaryMapping:
    """Describe one UI dictionary -> formal-config dictionary mapping."""

    source: str
    target: str
    merge: bool = True
    include_empty: bool = True
    optional: bool = False


@dataclass(frozen=True)
class PreparedConfigWrite:
    """Hold one validated formal-config update until the transaction commits."""

    path: Path
    content: str
    result_path_key: str = ""


def field(
    source: str | Sequence[str],
    target: str,
    transform: str | Callable[[Any], Any] = "identity",
    *,
    allow_empty: bool = False,
    optional: bool = False,
) -> FieldMapping:
    """
    Declare one field mapping.

    Example:
        field("SIMULATION_TIME_CONFIG.start_time", "SCENARIO_CONFIG.start_time")
        field("SYSTEM4_CONFIG.polar_semi_major_axis", "LEO_POLAR_CONSTELLATION.semi_major_axis", "meters")
    """
    sources = (source,) if isinstance(source, str) else tuple(source)
    return FieldMapping(sources, target, transform, allow_empty, optional)


def dictionary(
    source: str,
    target: str,
    *,
    merge: bool = True,
    include_empty: bool = True,
    optional: bool = False,
) -> DictionaryMapping:
    """
    Declare one dictionary mapping.

    merge=True keeps formal-config-only keys and overlays the UI dictionary.
    """
    return DictionaryMapping(source, target, merge, include_empty, optional)


def _stage_bytes(path: Path, content: bytes) -> Path:
    """Write bytes beside the target so os.replace() stays on one filesystem."""
    path.parent.mkdir(parents=True, exist_ok=True)
    file_descriptor, temporary_path = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(file_descriptor, "wb") as handle:
            handle.write(content)
    except Exception:
        try:
            os.close(file_descriptor)
        except OSError:
            pass
        Path(temporary_path).unlink(missing_ok=True)
        raise
    return Path(temporary_path)


def commit_prepared_writes(prepared_writes: Sequence[PreparedConfigWrite]) -> None:
    """
    Commit validated formal-config updates together.

    Every file is staged first. If a replace fails, files already replaced in
    this transaction are restored to their original bytes.
    """
    writes = list(prepared_writes)
    paths = [write.path for write in writes]
    if len(paths) != len(set(paths)):
        raise ValueError("A config transaction cannot write the same path twice.")

    originals = {
        path: path.read_bytes() if path.exists() else None
        for path in paths
    }
    staged_paths: Dict[Path, Path] = {}
    replaced_paths: List[Path] = []
    try:
        for write in writes:
            staged_paths[write.path] = _stage_bytes(
                write.path,
                write.content.encode("utf-8"),
            )
        for write in writes:
            os.replace(staged_paths.pop(write.path), write.path)
            replaced_paths.append(write.path)
    except Exception:
        for path in reversed(replaced_paths):
            original = originals[path]
            if original is None:
                path.unlink(missing_ok=True)
                continue
            rollback_path = _stage_bytes(path, original)
            os.replace(rollback_path, path)
        raise
    finally:
        for staged_path in staged_paths.values():
            staged_path.unlink(missing_ok=True)


class ConfigMapperBase:
    """Provide file-writing, merging, and value-conversion helpers."""

    def __init__(self, project_root: Path | None = None):
        self.project_root = project_root or Path(__file__).resolve().parents[3]

    @staticmethod
    def _validate_unique_top_level_assignments(path: Path) -> None:
        """Reject duplicate config variables before a write can appear successful."""
        content = path.read_text(encoding="utf-8")
        tree = ast.parse(content, filename=str(path))
        assignment_lines: Dict[str, List[int]] = {}
        for node in tree.body:
            names: List[str] = []
            if isinstance(node, ast.Assign):
                names = [
                    target.id
                    for target in node.targets
                    if isinstance(target, ast.Name)
                ]
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                names = [node.target.id]
            for name in names:
                assignment_lines.setdefault(name, []).append(node.lineno)

        duplicates = {
            name: lines
            for name, lines in assignment_lines.items()
            if len(lines) > 1
        }
        if duplicates:
            raise DuplicateConfigAssignmentError(path, duplicates)

    @staticmethod
    def _validate_rendered_content(path: Path, content: str) -> None:
        """Compile generated config text before replacing the current file."""
        compile(content, str(path), "exec")

    def _write_assignments(self, path: Path, assignments: Dict[str, Any]) -> None:
        """Atomically write one config file."""
        commit_prepared_writes(
            [PreparedConfigWrite(path, self._render_assignments(path, assignments))]
        )

    def _render_assignments(self, path: Path, assignments: Dict[str, Any]) -> str:
        """Render updated assignments without touching the target file."""
        content = path.read_text(encoding="utf-8")
        for name, value in assignments.items():
            content = self._replace_or_append_assignment(content, name, value)
        return content

    def _replace_or_append_assignment(self, content: str, name: str, value: Any) -> str:
        rendered = f"{name} = {self._format_literal(value)}"
        try:
            tree = ast.parse(content)
        except SyntaxError:
            return content.rstrip() + "\n\n" + rendered + "\n"

        for node in tree.body:
            if not self._assigns_name(node, name):
                continue
            start = self._source_offset(content, node.lineno, node.col_offset)
            end = self._source_offset(content, node.end_lineno, node.end_col_offset)
            return content[:start] + rendered + content[end:]

        return content.rstrip() + "\n\n" + rendered + "\n"

    @staticmethod
    def _assigns_name(node: ast.AST, name: str) -> bool:
        if isinstance(node, ast.Assign):
            return any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
        if isinstance(node, ast.AnnAssign):
            return isinstance(node.target, ast.Name) and node.target.id == name
        return False

    @staticmethod
    def _line_offsets(content: str) -> List[int]:
        offsets = [0]
        total = 0
        for line in content.splitlines(keepends=True):
            total += len(line)
            offsets.append(total)
        return offsets

    @classmethod
    def _source_offset(cls, content: str, lineno: int, utf8_col_offset: int) -> int:
        """Convert AST UTF-8 byte columns into Python string offsets."""
        lines = content.splitlines(keepends=True)
        line = lines[lineno - 1]
        line_prefix = line.encode("utf-8")[:utf8_col_offset].decode("utf-8")
        return cls._line_offsets(content)[lineno - 1] + len(line_prefix)

    @staticmethod
    def _format_literal(value: Any) -> str:
        return pprint.pformat(value, width=120, sort_dicts=False)

    @staticmethod
    def _load_module(path: Path, module_name: str) -> Any:
        if not path.exists():
            raise RuntimeError(f"Cannot load config module: {path}")

        module = types.ModuleType(module_name)
        module.__file__ = str(path)

        previous_module = sys.modules.get(module_name)
        sys.modules[module_name] = module

        try:
            source = path.read_text(encoding="utf-8")
            exec(compile(source, str(path), "exec"), module.__dict__)
            return module
        finally:
            if previous_module is None:
                sys.modules.pop(module_name, None)
            else:
                sys.modules[module_name] = previous_module

    @staticmethod
    def _has_value(value: Any) -> bool:
        if value is None:
            return False
        if isinstance(value, str) and not value.strip():
            return False
        if isinstance(value, (list, tuple, dict, set)) and not value:
            return False
        return True

    @classmethod
    def _set_if_value(cls, target: Dict[str, Any], key: str, value: Any) -> bool:
        if not cls._has_value(value):
            return False
        target[key] = value
        return True

    @classmethod
    def _copy_value_if_present(cls, target: Dict[str, Any], key: str, value: Any) -> None:
        if not cls._has_value(value):
            return
        number = cls._to_float(value)
        target[key] = number if number is not None else value

    @classmethod
    def _merge_non_empty(cls, target: Dict[str, Any], source: Dict[str, Any]) -> None:
        for key, value in source.items():
            if isinstance(value, dict):
                target_child = target.setdefault(key, {})
                if isinstance(target_child, dict):
                    cls._merge_non_empty(target_child, value)
                elif cls._has_value(value):
                    target[key] = deepcopy(value)
                continue
            if cls._has_value(value):
                target[key] = value

    @classmethod
    def _merge_dict(
        cls,
        target: Dict[str, Any],
        source: Dict[str, Any],
        *,
        include_empty: bool,
    ) -> None:
        """Overlay one dictionary while keeping unrelated formal-config keys."""
        for key, value in source.items():
            if isinstance(value, dict):
                target_child = target.setdefault(key, {})
                if not isinstance(target_child, dict):
                    target_child = {}
                    target[key] = target_child
                cls._merge_dict(target_child, value, include_empty=include_empty)
                continue
            if include_empty or cls._has_value(value):
                target[key] = deepcopy(value)

    @classmethod
    def _assign_number_if_value(cls, target: Dict[str, Any], key: str, value: Any) -> None:
        number = cls._to_float(value)
        if number is not None:
            target[key] = number

    @classmethod
    def _to_int(cls, value: Any) -> Optional[int]:
        number = cls._to_float(value)
        if number is None:
            return None
        if not number.is_integer():
            raise ValueError(f"Expected an integer value, got {value!r}.")
        return int(number)

    @classmethod
    def _to_float(cls, value: Any) -> Optional[float]:
        if not cls._has_value(value):
            return None
        if isinstance(value, (int, float)):
            return float(value)
        try:
            return float(str(value).strip())
        except ValueError as exc:
            raise ValueError(f"参数值必须是有效数字，当前值为{value!r}。") from exc

    @classmethod
    def _to_meters(cls, value: Any) -> Optional[float]:
        number = cls._to_float(value)
        if number is None:
            return None
        return number * 1000.0 if abs(number) < 100000.0 else number

    @classmethod
    def _meters_to_km(cls, value: Any) -> Optional[float]:
        number = cls._to_float(value)
        if number is None:
            return None
        return number / 1000.0

    @classmethod
    def _number_list(cls, value: Any) -> List[float]:
        if not cls._has_value(value):
            return []
        if isinstance(value, (list, tuple)):
            return [number for number in (cls._to_float(item) for item in value) if number is not None]
        if isinstance(value, dict):
            return cls._range_from_config(value)
        parts = [part for part in re.split(r"[,;，；\s]+", str(value).strip()) if part]
        return [number for number in (cls._to_float(part) for part in parts) if number is not None]

    @classmethod
    def _range_from_config(cls, range_config: Dict[str, Any]) -> List[float]:
        min_value = cls._to_float(range_config.get("min"))
        max_value = cls._to_float(range_config.get("max"))
        if min_value is not None and max_value is not None:
            return [min_value, max_value]
        values = cls._number_list(range_config.get("value"))
        return values[:2] if len(values) >= 2 else []

    @classmethod
    def _number_range(cls, values: Sequence[Any], *, meters_to_km: bool = False) -> List[float]:
        numbers: List[float] = []
        for value in values:
            numbers.extend(cls._number_list(value))
        if meters_to_km:
            numbers = [number / 1000.0 for number in numbers]
        if not numbers:
            return []
        if len(numbers) == 1:
            return [numbers[0], numbers[0]]
        return [min(numbers), max(numbers)]

    @classmethod
    def _is_positive_number(cls, value: Any) -> Optional[bool]:
        number = cls._to_float(value)
        if number is None:
            return None
        return number > 0

    @classmethod
    def _mode_to_position_source(cls, value: Any) -> Optional[str]:
        if not cls._has_value(value):
            return None
        mode = str(value).strip().lower()
        if mode == "import":
            return "file"
        if mode == "parameter":
            return "random"
        if mode in {"file", "random"}:
            return mode
        return str(value).strip()

    @classmethod
    def _mode_to_creation_mode(cls, value: Any) -> Optional[str]:
        if not cls._has_value(value):
            return None
        mode = str(value).strip().lower()
        if mode == "import":
            return "ephemeris"
        if mode == "parameter":
            return "parameters"
        if mode in {"ephemeris", "parameters"}:
            return mode
        return str(value).strip()

    @classmethod
    def _path_parent(cls, value: Any) -> Optional[str]:
        if not cls._has_value(value):
            return None
        parent = Path(str(value).strip()).parent
        return "" if str(parent) == "." else str(parent)

    @classmethod
    def _path_name(cls, value: Any) -> Optional[str]:
        if not cls._has_value(value):
            return None
        return Path(str(value).strip()).name

    @classmethod
    def _indexed_file_pattern(cls, value: Any) -> Optional[str]:
        if not cls._has_value(value):
            return None
        path = Path(str(value).strip())
        stem = path.stem
        matches = list(re.finditer(r"\d+", stem))
        if not matches:
            return path.name
        match = matches[-1]
        pattern_stem = stem[: match.start()] + "{i}" + stem[match.end():]
        return pattern_stem + "".join(path.suffixes)

    @classmethod
    def _plane_sat_file_pattern(cls, value: Any) -> Optional[str]:
        if not cls._has_value(value):
            return None
        path = Path(str(value).strip())
        stem = path.stem
        matches = list(re.finditer(r"\d+", stem))
        if len(matches) < 2:
            return cls._indexed_file_pattern(value)
        plane_match, sat_match = matches[-2], matches[-1]
        pattern_stem = (
            stem[: plane_match.start()]
            + "{plane}"
            + stem[plane_match.end(): sat_match.start()]
            + "{sat}"
            + stem[sat_match.end():]
        )
        return pattern_stem + "".join(path.suffixes)

    @classmethod
    def _additional_loss_from_channel(cls, channel_config: Dict[str, Any]) -> Optional[float]:
        normalized = cls._normalized_channel_losses(channel_config)
        if normalized is None:
            return None
        return normalized["total_additional_loss_db"]

    @classmethod
    def _normalized_channel_losses(cls, channel_config: Dict[str, Any]) -> Optional[Dict[str, float]]:
        """Keep old formal values when all UI fields are blank; otherwise use 0 dB for blanks."""
        keys = [
            "atmospheric_loss_db",
            "rain_attenuation_db",
            "shadow_fading_db",
            "scintillation_loss_db",
        ]
        values = {
            key: cls._to_float(channel_config.get(key))
            for key in keys
        }
        if not any(value is not None for value in values.values()):
            return None
        normalized = {
            key: value if value is not None else 0.0
            for key, value in values.items()
        }
        normalized["total_additional_loss_db"] = sum(normalized.values())
        return normalized

    @classmethod
    def _duration_from_time_config(cls, time_config: Dict[str, Any]) -> Optional[float]:
        start = cls._parse_stk_time(time_config.get("start_time"))
        stop = cls._parse_stk_time(time_config.get("stop_time"))
        if start is None or stop is None:
            return None
        duration = (stop - start).total_seconds()
        return duration if duration >= 0 else None

    @classmethod
    def _parse_stk_time(cls, value: Any) -> Optional[datetime]:
        if not cls._has_value(value):
            return None
        text = str(value).strip()
        for pattern in ("%d %b %Y %H:%M:%S.%f", "%d %b %Y %H:%M:%S"):
            try:
                return datetime.strptime(text, pattern)
            except ValueError:
                continue
        return None


class DeclarativeConfigMapper(ConfigMapperBase):
    """
    Generic mapper driven by declaration lists.

    Config owners normally only edit:
    - FIELD_MAPPINGS: scalar or derived values;
    - DICTIONARY_MAPPINGS: page dictionaries.
    """

    CONFIG_RELATIVE_PATH = ""
    RESULT_PATH_KEY = "config_path"
    UI_MODULE_NAME = "ui_config_runtime"
    FIELD_MAPPINGS: Tuple[FieldMapping, ...] = ()
    DICTIONARY_MAPPINGS: Tuple[DictionaryMapping, ...] = ()

    def sync_from_ui_config(self, ui_config_path: Path) -> Dict[str, Path]:
        """Apply declarations and write the target formal config."""
        prepared_write = self.prepare_sync_from_ui_config(ui_config_path)
        commit_prepared_writes([prepared_write])
        return {prepared_write.result_path_key: prepared_write.path}

    def prepare_sync_from_ui_config(self, ui_config_path: Path) -> PreparedConfigWrite:
        """Build and validate one formal-config update without writing it yet."""
        config_path = self.project_root / self.CONFIG_RELATIVE_PATH
        self._validate_unique_top_level_assignments(config_path)
        ui_module = self._load_module(ui_config_path, self.UI_MODULE_NAME)
        formal_module = self._load_module(config_path, f"{self.UI_MODULE_NAME}_formal")
        updates: Dict[str, Any] = {}

        for mapping in self.DICTIONARY_MAPPINGS:
            self._apply_dictionary_mapping(updates, formal_module, ui_module, mapping)
        for mapping in self.FIELD_MAPPINGS:
            self._apply_field_mapping(updates, formal_module, ui_module, mapping)

        self.extend_updates(updates, ui_module, formal_module)
        self.validate_updates(updates, ui_module, formal_module)
        content = self._render_assignments(config_path, updates)
        self._validate_rendered_content(config_path, content)
        return PreparedConfigWrite(
            path=config_path,
            content=content,
            result_path_key=self.RESULT_PATH_KEY,
        )

    def extend_updates(self, updates: Dict[str, Any], ui_module: Any, formal_module: Any) -> None:
        """Optional small extension point for truly custom business logic."""

    def validate_updates(self, updates: Dict[str, Any], ui_module: Any, formal_module: Any) -> None:
        """Optional validation extension point."""

    def _apply_dictionary_mapping(
        self,
        updates: Dict[str, Any],
        formal_module: Any,
        ui_module: Any,
        mapping: DictionaryMapping,
    ) -> None:
        try:
            source = self._get_path(ui_module, mapping.source)
            if source is MISSING:
                if mapping.optional:
                    return
                raise KeyError(f"界面配置中不存在参数：{mapping.source}")
            if self._get_path(formal_module, mapping.target) is MISSING:
                raise KeyError(f"正式配置中不存在目标参数：{mapping.target}")
            if mapping.merge and isinstance(source, dict):
                current = self._get_target_value(updates, formal_module, mapping.target)
                value = deepcopy(current) if isinstance(current, dict) else {}
                self._merge_dict(value, source, include_empty=mapping.include_empty)
            else:
                value = deepcopy(source)
            self._set_target(updates, formal_module, mapping.target, value)
        except ParameterMappingError:
            raise
        except Exception as exc:
            raise ParameterMappingError((mapping.source,), mapping.target, exc) from exc

    def _apply_field_mapping(
        self,
        updates: Dict[str, Any],
        formal_module: Any,
        ui_module: Any,
        mapping: FieldMapping,
    ) -> None:
        try:
            source_values = [self._get_path(ui_module, path) for path in mapping.sources]
            if all(value is MISSING for value in source_values):
                if mapping.optional:
                    return
                joined_sources = "、".join(mapping.sources)
                raise KeyError(f"界面配置中不存在参数：{joined_sources}")
            if self._get_path(formal_module, mapping.target) is MISSING:
                raise KeyError(f"正式配置中不存在目标参数：{mapping.target}")
            source_values = [None if value is MISSING else value for value in source_values]
            value = self._transform_value(mapping.transform, source_values)
            if not mapping.allow_empty and not self._has_value(value):
                return
            self._set_target(updates, formal_module, mapping.target, value)
        except ParameterMappingError:
            raise
        except Exception as exc:
            raise ParameterMappingError(mapping.sources, mapping.target, exc) from exc

    def _transform_value(
        self,
        transform: str | Callable[[Any], Any],
        values: Sequence[Any],
    ) -> Any:
        if callable(transform):
            return transform(values[0] if len(values) == 1 else list(values))

        if transform == "identity":
            return deepcopy(values[0] if len(values) == 1 else self._first_value(values))

        custom_method = getattr(self, f"_{transform}", None)
        if callable(custom_method):
            return custom_method(values[0] if len(values) == 1 else list(values))

        if transform == "int":
            return self._to_int(values[0])
        if transform == "float":
            return self._to_float(values[0])
        if transform == "meters":
            return self._to_meters(values[0])
        if transform == "meters_to_km":
            return self._meters_to_km(values[0])
        if transform == "number_list":
            return self._number_list(values[0])
        if transform == "range":
            return self._range_from_config(values[0] or {})
        if transform == "number_range":
            return self._number_range(values)
        if transform == "meters_to_km_range":
            return self._number_range(values, meters_to_km=True)
        if transform == "is_positive_number":
            return self._is_positive_number(values[0])
        if transform == "mode_to_position_source":
            return self._mode_to_position_source(self._first_value(values))
        if transform == "mode_to_creation_mode":
            return self._mode_to_creation_mode(self._first_value(values))
        if transform == "path_parent":
            return self._path_parent(self._first_value(values))
        if transform == "path_name":
            return self._path_name(self._first_value(values))
        if transform == "indexed_file_pattern":
            return self._indexed_file_pattern(self._first_value(values))
        if transform == "plane_sat_file_pattern":
            return self._plane_sat_file_pattern(self._first_value(values))
        if transform == "sum_numbers":
            numbers = [self._to_float(value) for value in values]
            numbers = [value for value in numbers if value is not None]
            return sum(numbers) if numbers else None
        if transform == "sum_ints":
            numbers = [self._to_int(value) for value in values]
            numbers = [value for value in numbers if value is not None]
            return sum(numbers) if numbers else None
        if transform == "flatten_numbers":
            numbers: List[float] = []
            for value in values:
                numbers.extend(self._number_list(value))
            return numbers
        if transform == "first_range":
            for value in values:
                numbers = self._number_list(value)
                if len(numbers) >= 2:
                    return numbers[:2]
            return []
        if transform == "duration_seconds":
            return self._duration_from_time_config(
                {"start_time": values[0], "stop_time": values[1]}
            )
        if transform == "additional_loss":
            return self._additional_loss_from_channel(values[0] or {})
        if transform == "channel_losses":
            return self._normalized_channel_losses(values[0] or {})
        if transform == "is_import_mode":
            return str(values[0] or "").strip().lower() == "import"
        if transform == "has_value":
            return self._has_value(values[0])
        raise ValueError(f"Unsupported mapping transform: {transform}")

    @classmethod
    def _first_value(cls, values: Sequence[Any]) -> Any:
        for value in values:
            if cls._has_value(value):
                return value
        return None

    @staticmethod
    def _split_bracket(part: str) -> Tuple[str, Optional[int]]:
        bracket_pos = part.find("[")
        if bracket_pos == -1 or not part.endswith("]"):
            return part, None
        key = part[:bracket_pos]
        index_text = part[bracket_pos + 1 : -1].strip()
        try:
            return key, int(index_text)
        except ValueError:
            return part, None

    @staticmethod
    def _get_path(root: Any, path: str) -> Any:
        value = root
        for part in path.split("."):
            key, index = DeclarativeConfigMapper._split_bracket(part)
            if isinstance(value, dict):
                if key not in value:
                    return MISSING
                value = value[key]
            else:
                if not hasattr(value, key):
                    return MISSING
                value = getattr(value, key)
            if index is not None:
                if not isinstance(value, list) or not 0 <= index < len(value):
                    return MISSING
                value = value[index]
        return value

    @classmethod
    def _get_target_root(cls, updates: Dict[str, Any], formal_module: Any, target: str) -> Any:
        root_name = target.split(".", 1)[0]
        if root_name in updates:
            return updates[root_name]
        return deepcopy(getattr(formal_module, root_name, {}))

    @classmethod
    def _get_target_value(cls, updates: Dict[str, Any], formal_module: Any, target: str) -> Any:
        """Return the existing value at the complete target path."""
        root_name, separator, child_path = target.partition(".")
        root_value = cls._get_target_root(updates, formal_module, root_name)
        if not separator:
            return root_value
        value = cls._get_path(root_value, child_path)
        return {} if value is MISSING else value

    @classmethod
    def _set_target(
        cls,
        updates: Dict[str, Any],
        formal_module: Any,
        target: str,
        value: Any,
    ) -> None:
        root_name, separator, child_path = target.partition(".")
        if not separator:
            updates[root_name] = deepcopy(value)
            return

        root_value = cls._get_target_root(updates, formal_module, target)
        if not isinstance(root_value, dict):
            root_value = {}
        cls._set_dict_path(root_value, child_path, deepcopy(value))
        updates[root_name] = root_value

    @classmethod
    def _is_empty_value(cls, value: Any) -> bool:
        return value is None or (isinstance(value, str) and not value.strip())

    @classmethod
    def _set_dict_path(cls, target: Dict[str, Any], path: str, value: Any) -> None:
        if cls._is_empty_value(value):
            return
        parts = path.split(".")
        cursor = target
        for part in parts[:-1]:
            key, index = cls._split_bracket(part)
            child = cursor.setdefault(key, [] if index is not None else {})
            if index is None:
                if not isinstance(child, dict):
                    child = {}
                    cursor[key] = child
                cursor = child
                continue
            if not isinstance(child, list):
                child = []
                cursor[key] = child
            while len(child) <= index:
                child.append({})
            if not isinstance(child[index], dict):
                child[index] = {}
            cursor = child[index]

        last_key, last_index = cls._split_bracket(parts[-1])
        if last_index is None:
            cursor[last_key] = value
            return
        target_list = cursor.get(last_key, [])
        if not isinstance(target_list, list):
            target_list = []
        while len(target_list) <= last_index:
            target_list.append(None)
        target_list[last_index] = value
        cursor[last_key] = target_list


def write_assignments_atomically(path: Path, assignments: Dict[str, Any]) -> None:
    """Atomically replace or append top-level assignments in one Python config file."""
    ConfigMapperBase()._write_assignments(path, assignments)
