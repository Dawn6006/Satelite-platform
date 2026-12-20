# -*- coding: utf-8 -*-
"""UI配置到 scenario_config.py 的参数映射。

按 Config/修改 文件实现：
  - 路径解析：支持 A.B.C 和 A.B.list[0]
  - 空值跳过：None / 空字符串 / {min:None, max:None} 都不覆盖
  - 列表下标：longitudes[0] 必须写入 list[0]，不能成为字典 key
  - 字典深度合并：start_position/target_position 只更新非空字段
"""

from __future__ import annotations

import re
import os
import ast
import pprint
import tempfile
import importlib.util
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from Scenario_Create.input_validator import (
    normalize_geo_longitude, parse_nonnegative_int,
    validate_geo_satellite_config, validate_leo_satellite_config,
)

from Result_Display.Performance_Results.system_display_names import system_display_name

from .config_mapping_utils import (
    DeclarativeConfigMapper,
    DictionaryMapping,
    FieldMapping,
    PreparedConfigWrite,
    commit_prepared_writes,
    dictionary,
    field,
)


# ============================================================
# 一、路径解析
# ============================================================

_INDEX_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\[(\d+)\]$")


def parse_path(path: str) -> List[Tuple[str, Optional[int]]]:
    """解析 "A.B.C[0]" 为 [("A", None), ("B", None), ("C", 0)]"""
    result: List[Tuple[str, Optional[int]]] = []
    for part in path.split("."):
        m = _INDEX_RE.match(part)
        if m:
            result.append((m.group(1), int(m.group(2))))
        else:
            result.append((part, None))
    return result


# ============================================================
# 二、空值判断
# ============================================================

def is_empty_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


# ============================================================
# 三、读取路径
# ============================================================

def get_by_path(root: Any, path: str) -> Any:
    """支持字典路径和列表下标的读取。路径不存在返回 None。"""
    cur = root
    for key, idx in parse_path(path):
        if isinstance(cur, dict):
            if key not in cur:
                return None
            cur = cur[key]
        else:
            return None
        if idx is not None:
            if not isinstance(cur, list):
                return None
            if idx >= len(cur):
                return None
            cur = cur[idx]
    return cur


# ============================================================
# 四、写入路径
# ============================================================

def set_by_path(root: Dict[str, Any], path: str, value: Any) -> None:
    """支持列表下标的写入。None/空字符串跳过。

    - 普通路径 A.B.C：cur["C"] = value
    - 列表路径 A.B.list[0]：cur["list"][0] = value
    - 列表不存在自动创建，长度不够自动扩展
    - 不能创建 "list[0]" 这种字符串 key
    """
    if is_empty_value(value):
        return

    parts = parse_path(path)
    cur = root

    for key, idx in parts[:-1]:
        if key not in cur or cur[key] is None:
            cur[key] = [] if idx is not None else {}
        if idx is None:
            if not isinstance(cur[key], dict):
                raise TypeError(f"路径段 {key} 应该是 dict，实际为 {type(cur[key])}")
            cur = cur[key]
        else:
            if not isinstance(cur[key], list):
                raise TypeError(f"路径段 {key} 应该是 list，实际为 {type(cur[key])}")
            while len(cur[key]) <= idx:
                cur[key].append({})
            if cur[key][idx] is None:
                cur[key][idx] = {}
            if not isinstance(cur[key][idx], dict):
                raise TypeError(f"路径段 {key}[{idx}] 应该是 dict，实际为 {type(cur[key][idx])}")
            cur = cur[key][idx]

    last_key, last_idx = parts[-1]

    if last_idx is None:
        cur[last_key] = value
    else:
        if last_key not in cur or cur[last_key] is None:
            cur[last_key] = []
        if not isinstance(cur[last_key], list):
            raise TypeError(f"路径段 {last_key} 应该是 list，实际为 {type(cur[last_key])}")
        while len(cur[last_key]) <= last_idx:
            cur[last_key].append(None)
        cur[last_key][last_idx] = value


# ============================================================
# 五、字典深度合并
# ============================================================

def deep_merge_skip_empty(target: Dict[str, Any], source: Dict[str, Any]) -> Dict[str, Any]:
    """只更新 source 中非空字段，保留 target 原值。

    - source 中 None/空字符串字段跳过
    - 嵌套字典递归合并
    - 非字典值直接覆盖
    """
    if not isinstance(source, dict):
        return target
    if not isinstance(target, dict):
        target = {}
    for key, value in source.items():
        if is_empty_value(value):
            continue
        if isinstance(value, dict):
            target[key] = deep_merge_skip_empty(target.get(key, {}), value)
        else:
            target[key] = deepcopy(value)
    return target


# ============================================================
# 六、模块读写工具
# ============================================================

def load_py_module(path: str, module_name: str = "runtime_mapping_target") -> Any:
    """加载 Python 文件为模块对象。"""
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_py_module(target_path: str, module_obj: Any, top_level_keys: List[str]) -> None:
    """把模块对象的顶层变量写回 Python 文件。

    只写回 top_level_keys 中列出的变量，其他内容（注释等）保留原始结构。
    为避免破坏原文件格式，采用简单策略：
      - 读取原文件
      - 对每个 top_level_key，找到 "KEY = {" 开头的行，替换到下一个顶层赋值之前
    """
    with open(target_path, "r", encoding="utf-8") as f:
        original_lines = f.readlines()

    # 用 ast 定位每个顶层变量的起止行
    try:
        tree = ast.parse("".join(original_lines))
    except SyntaxError:
        # ast 解析失败，走 fallback：全量重写
        _full_rewrite(target_path, module_obj, top_level_keys)
        return

    key_ranges: Dict[str, Tuple[int, int]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in top_level_keys:
                    start_line = node.lineno - 1
                    end_line = node.end_lineno if node.end_lineno else start_line + 1
                    key_ranges[target.id] = (start_line, end_line)

    if not key_ranges:
        _full_rewrite(target_path, module_obj, top_level_keys)
        return

    # 从后往前替换行，避免前面的修改影响行号
    new_lines = list(original_lines)
    for key in sorted(key_ranges.keys(), key=lambda k: key_ranges[k][0], reverse=True):
        start, end = key_ranges[key]
        value = getattr(module_obj, key, None)
        if value is None:
            continue
        formatted = pprint.pformat(value, indent=1, width=100, sort_dicts=False)
        replacement = f"{key} = {formatted}\n"
        new_lines[start:end] = [replacement]

    # 用临时文件写，避免写失败破坏原文件
    tmp_dir = os.path.dirname(target_path)
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".py", dir=tmp_dir)
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
        os.replace(tmp_path, target_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def _full_rewrite(target_path: str, module_obj: Any, top_level_keys: List[str]) -> None:
    """全量重写 fallback。"""
    lines = []
    for key in top_level_keys:
        value = getattr(module_obj, key, None)
        if value is None:
            continue
        formatted = pprint.pformat(value, indent=1, width=100, sort_dicts=False)
        lines.append(f"{key} = {formatted}\n")
    with open(target_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ============================================================
# 七、ScenarioConfigMapper 主类
# ============================================================

class ScenarioConfigMapper(DeclarativeConfigMapper):
    """UI 配置 -> 正式配置文件 的同步器。

    继承 DeclarativeConfigMapper，获得 prepare_sync_from_ui_config 方法。
    UI Runner 会调用 mapper.prepare_sync_from_ui_config(ui_config_path)。

    用法：
        mapper = ScenarioConfigMapper(project_root)
        mapper.prepare_sync_from_ui_config(ui_config_path)
    """

    # 写入目标：Config/scenario_config.py
    CONFIG_RELATIVE_PATH = "Config/scenario_config.py"

    # 用于 UI Runner 识别结果
    RESULT_PATH_KEY = "scenario_config_path"

    # ============================================================
    # 字段映射定义 —— 指向新版 COMMUNICATION_SYSTEMS 结构
    # ============================================================
    FIELD_MAPPINGS: Tuple[FieldMapping, ...] = (
        # 仿真时间
        field("SIMULATION_TIME_CONFIG.start_time", "SCENARIO_CONFIG.start_time"),
        field("SIMULATION_TIME_CONFIG.stop_time", "SCENARIO_CONFIG.stop_time"),

        # System1 (GEO) 卫星配置
        # System1 卫星Sensor
        field("SYSTEM1_CONFIG.geo_satellite_count", "COMMUNICATION_SYSTEMS.System1.satellite.count", "geo_satellite_count"),
        field("SYSTEM1_CONFIG.business_beam_beam_scan_range", "COMMUNICATION_SYSTEMS.System1.satellite_sensor.half_angle", "float"),
        # System1 地面站配置
        field("SYSTEM1_CONFIG.ground_station_count", "COMMUNICATION_SYSTEMS.System1.ground_station.count", "int"),
        field("SYSTEM1_CONFIG.ground_longitude_range", "COMMUNICATION_SYSTEMS.System1.ground_station.lon_range", "range_to_list"),
        field("SYSTEM1_CONFIG.ground_latitude_range", "COMMUNICATION_SYSTEMS.System1.ground_station.lat_range", "range_to_list"),
        field("SYSTEM1_CONFIG.ground_position_mode", "COMMUNICATION_SYSTEMS.System1.ground_station.position_source", "position_source_to_file"),
        # System1 地面站Sensor

        # System2 (GEO) 卫星配置
        # System2 卫星Sensor
        field("SYSTEM2_CONFIG.geo_satellite_count", "COMMUNICATION_SYSTEMS.System2.satellite.count", "geo_satellite_count"),
        field("SYSTEM2_CONFIG.business_beam_beam_scan_range", "COMMUNICATION_SYSTEMS.System2.satellite_sensor.half_angle", "float"),
        # System2 地面站配置
        field("SYSTEM2_CONFIG.ground_station_count", "COMMUNICATION_SYSTEMS.System2.ground_station.count", "int"),
        field("SYSTEM2_CONFIG.ground_longitude_range", "COMMUNICATION_SYSTEMS.System2.ground_station.lon_range", "range_to_list"),
        field("SYSTEM2_CONFIG.ground_latitude_range", "COMMUNICATION_SYSTEMS.System2.ground_station.lat_range", "range_to_list"),
        field("SYSTEM2_CONFIG.ground_position_mode", "COMMUNICATION_SYSTEMS.System2.ground_station.position_source", "position_source_to_file"),
        # System2 地面站Sensor

        # System3 (GEO) 卫星配置
        # System3 卫星Sensor
        field("SYSTEM3_CONFIG.geo_satellite_count", "COMMUNICATION_SYSTEMS.System3.satellite.count", "geo_satellite_count"),
        field("SYSTEM3_CONFIG.business_beam_beam_scan_range", "COMMUNICATION_SYSTEMS.System3.satellite_sensor.half_angle", "float"),
        # System3 地面站配置
        field("SYSTEM3_CONFIG.ground_station_count", "COMMUNICATION_SYSTEMS.System3.ground_station.count", "int"),
        field("SYSTEM3_CONFIG.ground_longitude_range", "COMMUNICATION_SYSTEMS.System3.ground_station.lon_range", "range_to_list"),
        field("SYSTEM3_CONFIG.ground_latitude_range", "COMMUNICATION_SYSTEMS.System3.ground_station.lat_range", "range_to_list"),
        field("SYSTEM3_CONFIG.ground_position_mode", "COMMUNICATION_SYSTEMS.System3.ground_station.position_source", "position_source_to_file"),
        # System3 地面站Sensor

        # System4 (LEO) 极轨卫星配置
        field("SYSTEM4_CONFIG.polar_orbit_plane_count", "COMMUNICATION_SYSTEMS.System4.satellite.leo_polar.orbit_planes", "int"),
        field("SYSTEM4_CONFIG.polar_satellite_count", "COMMUNICATION_SYSTEMS.System4.satellite.leo_polar.sats_per_plane", "int"),
        field("SYSTEM4_CONFIG.polar_semi_major_axis", "COMMUNICATION_SYSTEMS.System4.satellite.leo_polar.semi_major_axis", "meters"),
        field("SYSTEM4_CONFIG.polar_eccentricity", "COMMUNICATION_SYSTEMS.System4.satellite.leo_polar.eccentricity", "float"),
        field("SYSTEM4_CONFIG.polar_inclination", "COMMUNICATION_SYSTEMS.System4.satellite.leo_polar.inclination", "float"),
        field("SYSTEM4_CONFIG.polar_phase_factor", "COMMUNICATION_SYSTEMS.System4.satellite.leo_polar.phase_factor", "float"),
        field("SYSTEM4_CONFIG.polar_position_mode", "COMMUNICATION_SYSTEMS.System4.satellite.leo_polar.creation_mode", "creation_mode"),
        # System4 (LEO) 倾斜轨卫星配置
        field("SYSTEM4_CONFIG.tilted_orbit_plane_count", "COMMUNICATION_SYSTEMS.System4.satellite.leo_tilted.orbit_planes", "int"),
        field("SYSTEM4_CONFIG.tilted_satellite_count", "COMMUNICATION_SYSTEMS.System4.satellite.leo_tilted.sats_per_plane", "int"),
        field("SYSTEM4_CONFIG.tilted_semi_major_axis", "COMMUNICATION_SYSTEMS.System4.satellite.leo_tilted.semi_major_axis", "meters"),
        field("SYSTEM4_CONFIG.tilted_eccentricity", "COMMUNICATION_SYSTEMS.System4.satellite.leo_tilted.eccentricity", "float"),
        field("SYSTEM4_CONFIG.tilted_inclination", "COMMUNICATION_SYSTEMS.System4.satellite.leo_tilted.inclination", "float"),
        field("SYSTEM4_CONFIG.tilted_phase_factor", "COMMUNICATION_SYSTEMS.System4.satellite.leo_tilted.phase_factor", "float"),
        field("SYSTEM4_CONFIG.tilted_position_mode", "COMMUNICATION_SYSTEMS.System4.satellite.leo_tilted.creation_mode", "creation_mode"),
        # System4 卫星Sensor (LEO)
        field("SYSTEM4_CONFIG.polar_business_beam_beam_scan_range", "COMMUNICATION_SYSTEMS.System4.satellite_sensor.leo_polar.half_angle", "float"),
        field("SYSTEM4_CONFIG.tilted_business_beam_beam_scan_range", "COMMUNICATION_SYSTEMS.System4.satellite_sensor.leo_tilted.half_angle", "float"),
        # System4 地面站配置
        field("SYSTEM4_CONFIG.ground_station_count", "COMMUNICATION_SYSTEMS.System4.ground_station.count", "int"),
        field("SYSTEM4_CONFIG.ground_longitude_range", "COMMUNICATION_SYSTEMS.System4.ground_station.lon_range", "range_to_list"),
        field("SYSTEM4_CONFIG.ground_latitude_range", "COMMUNICATION_SYSTEMS.System4.ground_station.lat_range", "range_to_list"),
        field("SYSTEM4_CONFIG.ground_position_mode", "COMMUNICATION_SYSTEMS.System4.ground_station.position_source", "position_source_to_file"),
        # System4 地面站Sensor

        # 飞行终端配置
        field("TERMINAL_CONFIG.mobile_terminals.count", "GROUND_FACILITIES.mobile_terminals.count", "int"),
        field("TERMINAL_CONFIG.mobile_terminals.position.mode", "GROUND_FACILITIES.mobile_terminals.use_trajectory", "is_import_mode"),
        field("TERMINAL_CONFIG.mobile_terminals.position.flight_speed_m_s", "GROUND_FACILITIES.mobile_terminals.flight_speed_m_s", "float"),
        field("TERMINAL_CONFIG.mobile_terminals.position.acceleration_m_s2", "GROUND_FACILITIES.mobile_terminals.acceleration_m_s2", "float"),
        # 飞行终端Sensor
        # todo start: stk - 飞行终端Sensor扫描范围独立映射
        field("TERMINAL_CONFIG.mobile_terminals.sensor.half_angle", "GROUND_FACILITIES.mobile_terminals.sensor.half_angle", "float", optional=True),
        # todo end: stk - 飞行终端Sensor扫描范围独立映射

        # 固定终端配置
        field("TERMINAL_CONFIG.fixed_terminals.count", "GROUND_FACILITIES.fixed_terminals.count", "int"),
        field("TERMINAL_CONFIG.fixed_terminals.position.longitude_range", "GROUND_FACILITIES.fixed_terminals.lon_range", "range_to_list"),
        field("TERMINAL_CONFIG.fixed_terminals.position.latitude_range", "GROUND_FACILITIES.fixed_terminals.lat_range", "range_to_list"),
        field("TERMINAL_CONFIG.fixed_terminals.position.mode", "GROUND_FACILITIES.fixed_terminals.position_source", "position_source_to_file"),

        # TTC 测控站数量和位置配置。当前场景创建只使用单个位置 CSV。
        field("TERMINAL_CONFIG.ttc_stations.count", "GROUND_FACILITIES.ttc_stations.count", "int"),
        field("TERMINAL_CONFIG.ttc_stations.position.position_file", "GROUND_FACILITIES.ttc_stations.position_file"),
        # todo start: stk - 测控站Sensor扫描范围独立映射
        field("TERMINAL_CONFIG.ttc_stations.sensor.half_angle", "GROUND_FACILITIES.ttc_stations.sensor.half_angle", "float", optional=True),
        # todo end: stk - 测控站Sensor扫描范围独立映射

        # 固定终端Sensor
        # todo start: stk - 固定终端Sensor扫描范围独立映射
        field("TERMINAL_CONFIG.fixed_terminals.sensor.half_angle", "GROUND_FACILITIES.fixed_terminals.sensor.half_angle", "float", optional=True),
        # todo end: stk - 固定终端Sensor扫描范围独立映射
    )

    DICTIONARY_MAPPINGS: Tuple[DictionaryMapping, ...] = (
        dictionary(
            "TERMINAL_CONFIG.mobile_terminals.position.start_position",
            "GROUND_FACILITIES.mobile_terminals.start_position",
        ),
        dictionary(
            "TERMINAL_CONFIG.mobile_terminals.position.target_position",
            "GROUND_FACILITIES.mobile_terminals.target_position",
        ),
    )

    # ============================================================
    def __init__(self, project_root: str | os.PathLike | Path):
        super().__init__(project_root)

    @staticmethod
    def _geo_satellite_count(value):
        count = parse_nonnegative_int(value, "GEO卫星数量")
        if count > 6:
            raise ValueError("GEO卫星数量必须在0至6之间。")
        return count

    def extend_updates(self, updates, ui_module, formal_module):
        for number, name_label in ((1, 1), (2, 2), (3, 0)):
            system_label = system_display_name(f"system{number}")
            ui_system = getattr(ui_module, f"SYSTEM{number}_CONFIG", {})
            mode = ui_system.get("geo_position_mode", "parameter")
            if mode not in {"import", "parameter"}:
                raise ValueError(f"{system_label}位置配置方式必须为导入星历文件或参数配置。")
            target = f"COMMUNICATION_SYSTEMS.System{number}.satellite"
            satellite = deepcopy(self._get_target_value(updates, formal_module, target))
            if mode == "import":
                satellite.update({
                    "creation_mode": "ephemeris",
                    "name_prefix": f"GEO_{name_label}",
                    "ephemeris_dir": f"Input_Files/System/System{number}/GEO_Satellite/Ephemeris",
                    "ephemeris_file_pattern": "{name_prefix}_{sat}.tle",
                })
            else:
                # Replace the whole list so reducing the count leaves no active stale entries.
                longitudes = []
                for index in range(1, satellite["count"] + 1):
                    value = ui_system.get(f"geo_satellite{index}_longitude")
                    try:
                        longitude = float(value)
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f"请填写{system_label}卫星{index}的有效经度。") from exc
                    longitudes.append(normalize_geo_longitude(longitude, f"{system_label}卫星{index}经度"))
                # 切回参数模式即恢复赤道圆形同步轨道，清除旧的自由半长轴。
                satellite.update(creation_mode="parameters", longitudes=longitudes,
                                 eccentricity=0.0, inclination=0.0)
                satellite.pop("semi_major_axis", None)
            self._set_target(updates, formal_module, target, satellite)

    def validate_updates(self, updates, ui_module, formal_module):
        for number in (1, 2, 3):
            satellite = self._get_target_value(
                updates, formal_module, f"COMMUNICATION_SYSTEMS.System{number}.satellite"
            )
            validate_geo_satellite_config(satellite, self.project_root, f"System{number}")
        for key in ("leo_polar", "leo_tilted"):
            satellite = self._get_target_value(
                updates, formal_module, f"COMMUNICATION_SYSTEMS.System4.satellite.{key}"
            )
            validate_leo_satellite_config(satellite, self.project_root, key)

    # ============================================================
    # 自定义 transform 方法
    # ============================================================
    def _range_to_list(self, value: Any) -> Optional[List[float]]:
        if not isinstance(value, dict):
            return None
        min_val = self._to_float(value.get("min"))
        max_val = self._to_float(value.get("max"))
        if min_val is None or max_val is None:
            return None
        return [min_val, max_val]

    def _first_valid_range(self, values: Any) -> Optional[List[float]]:
        if not isinstance(values, (list, tuple)):
            values = [values]
        for value in values:
            result = self._range_to_list(value)
            if result is not None:
                return result
        return None

    def _is_import_mode(self, value: Any) -> Optional[bool]:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip().lower() in ("import", "file", "ephemeris")

    def _position_source_to_file(self, values: Any) -> Optional[str]:
        """将 UI 中的 'import' 翻译为 'file', 保持 'parameter' 不变。
        对于多源输入，取第一个非空值。
        """
        if not isinstance(values, (list, tuple)):
            values = [values]
        for value in values:
            if value is None:
                continue
            if isinstance(value, str) and not value.strip():
                continue
            normalized = value.strip().lower()
            if normalized in ("import", "file", "ephemeris"):
                return "file"
            if normalized in ("parameter", "parameters"):
                return "parameter"
            return value
        return None

    def _creation_mode(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        normalized = value.strip().lower()
        if normalized in ("parameter", "parameters"):
            return "parameters"
        if normalized in ("ephemeris", "import", "file"):
            return "ephemeris"
        return value

    def _count_to_enabled(self, value: Any) -> Optional[bool]:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            value = stripped
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            raise ValueError(
                f"GEO卫星数量必须为0或3，当前值为{value!r}。每个系统只能配置0颗或3颗卫星。"
            )
        if numeric == 0.0:
            return False
        if numeric == 3.0:
            return True
        raise ValueError(
            f"GEO卫星数量必须为0或3，当前值为{value!r}。每个系统只能配置0颗或3颗卫星。"
        )


# ============================================================
# 对外 API
# ============================================================

def sync_ui_to_config(project_root: str, ui_config_path: str) -> str:
    """简单封装，供外部直接调用。"""
    mapper = ScenarioConfigMapper(project_root)
    prepared = mapper.prepare_sync_from_ui_config(Path(ui_config_path))
    commit_prepared_writes([prepared])
    return str(prepared.path)


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2:
        project_root_ = sys.argv[1]
    else:
        project_root_ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    ui_path_ = os.path.join(project_root_, "Python_UI", "ui_config", "ui_config.py")
    if not os.path.exists(ui_path_):
        print(f"[ERROR] 找不到 ui_config.py: {ui_path_}")
        sys.exit(1)

    result_path = sync_ui_to_config(project_root_, ui_path_)
    print(f"[OK] 配置已同步到: {result_path}")
