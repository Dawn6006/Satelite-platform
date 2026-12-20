# -*- coding: utf-8 -*-
"""
================================================================================
STK11 route_result.csv 驱动的星地/星间链路动态显示脚本
================================================================================

【功能说明】
本脚本读取 route_result.csv 或 ui_route_result.csv 中的 total_path 列，按时间序列解析路由路径，
并在 STK 中创建动态 ObjectLine 连线，用于展示不同时间步下的通信链路。

链路类型：
- 星地链路：终端/飞行终端/地面站 <-> 卫星，默认使用青色显示。
- 星间链路：卫星 <-> 卫星，默认使用黄色显示。

【CSV 数据格式示例】
time_index,source_node_id,source_node_type,target_node_id,target_node_type,total_path
0,Flying_Terminal_6,flying_terminal,Flying_Terminal_9,flying_terminal,Flying_Terminal_6 -> LEO_Tilted_0_4 -> LEO_Tilted_1_3 -> Flying_Terminal_9

【技术方案】
- 使用 STK Connect 命令：VO * ObjectLine
- 支持按 Display Times 自动显示/隐藏链路
- 使用 Surface Line 模式绘制直线连线

【节点和 Sensor 显示】
- 卫星节点、ID、轨迹和 Sensor 为绿色；其他地面节点、ID 为绿色。
- 所有飞行终端节点、ID、轨迹为黄色，发送端和接收端使用相同规则。
- 展示时仅保留本次链路相关的 ID、飞行轨迹和卫星轨道。
- 卫星 Sensor 只在该卫星实际参与路由的时间区间开启，断链时关闭。
- 展示时仅为选路卫星补足一圈轨道数据；场景时间和路由记录的显示时段不变。
================================================================================
"""

import os
import sys
import csv
import time
import json
import argparse
import re
import math
from datetime import datetime, timedelta

try:
    import comtypes
    from comtypes.client import CreateObject, GetActiveObject, GetBestInterface
except ImportError:
    print("[错误] 缺少三维展示所需的 comtypes 组件。")
    exit(1)


# ===================== 配置区域 =====================

# 使用脚本位置确定项目根目录，确保从界面或其他工作目录启动时也能读取正式配置。
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from Config.scenario_config import SCENARIO_CONFIG
from Scenario_Create.display_style import (
    # 旧版 Connect 配色常量已不再使用，保留注释供对照。
    # SATELLITE_DISPLAY_COLOR,
    # FLYING_TERMINAL_DISPLAY_COLOR,
    # GROUND_NODE_DISPLAY_COLOR,
    apply_node_color,
    apply_satellite_sensor_color,
    set_aircraft_track_visible,
)
from Scenario_Create.stk_time_interval import set_explicit_interval_checked, verify_interval_checked
from comtypes.gen import STKObjects, AgSTKVgtLib
from comtypes.automation import VARIANT

SCENARIO_START_TIME = SCENARIO_CONFIG["start_time"]
SCENARIO_STOP_TIME = SCENARIO_CONFIG["stop_time"]

# 时间步长，单位为秒。路由结果中每个 time_index 会乘以该步长转换为相对秒数。
TIME_STEP = 1

# 显示区间按毫秒精度结束在下一时间步之前，避免切换时新旧链路/Sensor 同时显示。
DISPLAY_INTERVAL_END_OFFSET_SEC = 0.001

# None 表示动态显示全部时间步；设为整数时只显示该时间步的选中路径。
DISPLAY_TIME_INDEX = None

# 使用相对项目路径定位场景文件和路由结果文件。
SCENARIO_FILE_PATH = os.path.join(
    PROJECT_ROOT,
    "Scenario_Create",
    "scenarios",
    "StarLink_Communication_Scenario.sc",
)
ROUTE_RESULT_CSV = os.path.join(
    PROJECT_ROOT,
    "Output_Files",
    "Route_Results",
    "ui_route_result.csv",
)
LEGACY_ROUTE_RESULT_CSV = os.path.join(
    PROJECT_ROOT,
    "Output_Files",
    "Route_Results",
    "UI_Test_Results",
    "ui_route_result.csv",
)
if not os.path.exists(ROUTE_RESULT_CSV) and os.path.exists(LEGACY_ROUTE_RESULT_CSV):
    ROUTE_RESULT_CSV = LEGACY_ROUTE_RESULT_CSV

POSITION_DIR = os.path.join(PROJECT_ROOT, "Output_Files", "Position")

# 链路颜色和线宽配置。按物理/业务类型区分，避免地面骨干和测控接入混在星地链路中。
LINK_TYPE_ORDER = (
    "space_access",
    "inter_satellite",
    "ground_backbone",
    "ttc_air_access",
    "ttc_space_access",
    "unknown_link",
)
ALL_LINK_LINE_WIDTH = 4
LINK_TYPE_STYLES = {
    "space_access": {"label": "星地/星端接入链路", "color": "cyan", "line_width": ALL_LINK_LINE_WIDTH, "draw_as_great_arc": "Off"},
    "inter_satellite": {"label": "星间链路", "color": "yellow", "line_width": ALL_LINK_LINE_WIDTH, "draw_as_great_arc": "Off"},
    "ground_backbone": {"label": "地面站骨干链路", "color": "green", "line_width": ALL_LINK_LINE_WIDTH, "draw_as_great_arc": "On"},
    "ttc_air_access": {"label": "TTC-飞行终端测控链路", "color": "red", "line_width": ALL_LINK_LINE_WIDTH, "draw_as_great_arc": "Off"},
    "ttc_space_access": {"label": "TTC-卫星接入链路", "color": "blue", "line_width": ALL_LINK_LINE_WIDTH, "draw_as_great_arc": "Off"},
    "unknown_link": {"label": "未识别链路", "color": "white", "line_width": ALL_LINK_LINE_WIDTH, "draw_as_great_arc": "Off"},
}
# 这些颜色名来自 STK ObjectLine Connect 示例/基础颜色集合，兼容 STK 11.6 更稳。
STK_OBJECTLINE_FALLBACK_COLOR = "white"

# 兼容旧版导出的 JSON key。
LEGACY_LINK_TYPE_ALIASES = {
    "star_ground": "space_access",
}

SURFACE_LINE_TYPE = "Surface"

# 调试与清理配置。
EXPORT_INTERVAL_JSON = False
INTERVAL_JSON_OUTPUT = "output_debug/route_intervals.json"
CLEAR_EXISTING_OBJECT_LINES = True
HIDE_EXISTING_CHAIN_GRAPHICS = True
CHAIN_NAME_PREFIXES_TO_HIDE = ("Chain_",)
ROUTE_ACCESS_CHAIN_RE = re.compile(r"^Chain_Flying_Terminal_\d+_Pro$")

# 节点、ID 和轨迹颜色与场景创建共用 Scenario_Create.display_style。

# 卫星 Sensor 与卫星轨迹、节点使用相同的绿色，并按实际参与路由的时间区间显示。
# 显示时间交给 STK 管理，播放、倒放或拖动时间轴时无需 Python 持续轮询。
SHOW_ROUTE_SATELLITE_SENSORS = True
# ROUTE_SENSOR_DISPLAY_COLOR = SATELLITE_DISPLAY_COLOR  # 改用共用样式的 GREEN_RGB。

# 在链路展示阶段为参与选路的卫星补足一圈轨道数据，不扩大场景分析时间。
# 仅扩展原传播器的时间范围，不修改轨道参数，不重新导入 TLE，不保存场景。
SHOW_FULL_ROUTE_SATELLITE_ORBITS = True

# 展示配置：脚本完成后只把 STK 3D 窗口带到前台，不自动播放动画。
AUTO_OPEN_STK_3D_VIEW = True
AUTO_START_ANIMATION = False
SHOW_TIMELINE_VIEW = False

# 动画播放配置。链路结果按 time_index 逐秒写入，1 sec 步进最容易观察链路变化。
ANIMATION_TIME_STEP_SEC = 3.0
ANIMATION_REFRESH_DELTA_SEC = 0.2
ANIMATION_END_MODE = "End"


# ===================== 第一部分：CSV 读取与路径数据处理 =====================

def load_route_result_csv(filepath, display_time_index=None):
    """
    读取路由结果 CSV 文件，并提取成功选路记录。

    参数：
        filepath: CSV 文件路径。
        display_time_index: 指定时间步；为 None 时读取所有成功记录。

    返回：
        list[dict]: 每条记录包含 time、time_index 和 total_path。
    """
    records = []

    if not os.path.exists(filepath):
        raise FileNotFoundError(f"CSV 文件不存在: {filepath}")

    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with open(filepath, "r", encoding=encoding, newline="") as f:
                reader = csv.DictReader(f)
                # 中文导出表头转换回内部字段，兼容原有英文结果文件。
                header_aliases = dict(zip(
                    ("仿真时间", "发送节点编号", "发送节点类型", "接收节点编号",
                     "接收节点类型", "完整路径", "发送端飞行终端接入测控站",
                     "接收端飞行终端接入测控站"),
                    ("time_index", "source_node_id", "source_node_type", "target_node_id",
                     "target_node_type", "total_path", "source_flying_terminal_ttc_station_id",
                     "target_flying_terminal_ttc_station_id"),
                ))
                reader.fieldnames = [header_aliases.get(name, name) for name in (reader.fieldnames or [])]
                # 立即读取表头，判断是否含 is_success 列。
                # 新版 ui_route_result.csv 只有 6 列，无 is_success 列，此时全量接收。
                fieldnames = reader.fieldnames or []
                has_is_success_column = "is_success" in fieldnames

                for row_idx, row in enumerate(reader, start=2):
                    try:
                        if has_is_success_column:
                            is_success_text = str(row.get("is_success", "")).strip().lower()
                            if is_success_text not in ("true", "1", "yes"):
                                continue

                        time_index_value = row.get("time_index")
                        if time_index_value is None or str(time_index_value).strip() == "":
                            continue
                        time_index = int(float(time_index_value))
                        if display_time_index is not None and time_index != int(display_time_index):
                            continue

                        total_path = row.get("total_path", "").strip()
                        if not total_path:
                            continue

                        records.append({
                            "time": time_index * TIME_STEP,
                            "time_index": time_index,
                            "total_path": total_path,
                            "source_node_id": str(row.get("source_node_id", "")).strip(),
                            "target_node_id": str(row.get("target_node_id", "")).strip(),
                            "source_flying_terminal_ttc_station_id": str(
                                row.get("source_flying_terminal_ttc_station_id", "")
                            ).strip(),
                            "target_flying_terminal_ttc_station_id": str(
                                row.get("target_flying_terminal_ttc_station_id", "")
                            ).strip(),
                        })
                    except Exception as e:
                        print(f"[警告] 跳过第 {row_idx} 行: {e}")
                        continue

            print(f"[路由数据] 已读取 {len(records)} 条可展示的成功路由时间步记录。")
            return records

        except UnicodeDecodeError:
            continue

    raise UnicodeDecodeError(
        "route_result_csv",
        b"",
        0,
        1,
        f"无法读取 CSV 文件 {filepath}，已尝试 UTF-8-SIG、UTF-8 和 GBK 编码。",
    )


def parse_path(total_path_str):
    """
    解析 total_path 字符串，提取路径节点列表。

    示例：
        "A -> B -> C" -> ["A", "B", "C"]
    """
    if not total_path_str:
        return []

    parts = [part.strip() for part in total_path_str.split("->")]
    return [part for part in parts if part]


def get_position_csv_path(node_name):
    """
    根据路由节点名称定位对应的 Position CSV 文件。
    """
    if node_name.startswith("LEO_Tilted_"):
        sub_dir = "LEO_Tilted_Satellite"
    elif node_name.startswith("LEO_Polar_"):
        sub_dir = "LEO_Polar_Satellite"
    elif node_name.startswith("GEO_"):
        sub_dir = "GEO_Satellite"
    elif node_name.startswith("GroundStation"):
        sub_dir = "GroundStation"
    elif node_name.startswith("Fixed_Terminal"):
        sub_dir = "Fixed_Terminal"
    elif node_name.startswith("Flying_Terminal"):
        sub_dir = "Flying_Terminal"
    elif node_name.startswith("TTC_Station"):
        sub_dir = "TTC_Station"
    else:
        return None

    return os.path.join(POSITION_DIR, sub_dir, f"{node_name}.csv")


def read_node_position_at_time(node_name, time_index):
    """
    读取节点在指定 time_index 的位置，返回可比较的 (lon, lat, alt) 元组。

    普通卫星/地面站 CSV 使用 Longitude、Latitude、Altitude 列；
    Flying_Terminal CSV 使用第 15、16、2 列，即 latitude、longitude、altitude_m。
    """
    csv_path = get_position_csv_path(node_name)
    if not csv_path or not os.path.exists(csv_path):
        return None

    try:
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        row_index = int(time_index) + 1
        if row_index >= len(rows):
            return None
        row = rows[row_index]

        if node_name.startswith("Flying_Terminal"):
            if len(row) < 16:
                return None
            altitude = float(row[1])
            latitude = float(row[14])
            longitude = float(row[15])
            return (round(longitude, 9), round(latitude, 9), round(altitude, 6))

        if len(row) < 4:
            return None
        longitude = float(row[1])
        latitude = float(row[2])
        altitude_km = float(row[3])
        return (round(longitude, 9), round(latitude, 9), round(altitude_km * 1000.0, 6))
    except Exception:
        return None


def warn_overlapping_route_nodes(records, max_warnings=20):
    """
    检查同一条路由路径中不同节点是否在同一时间位置完全重合。

    当两个不同 STK 对象位置完全一致时，ObjectLine 和标签会在视图中重叠，
    容易看起来像中间节点或某段路径没有显示。
    """
    warnings = []
    seen = set()

    for record in records:
        time_index = record.get("time_index")
        path_nodes = parse_path(record.get("total_path", ""))
        positions = {}

        for node in path_nodes:
            pos = read_node_position_at_time(node, time_index)
            if pos is None:
                continue
            if pos in positions and positions[pos] != node:
                key = (time_index, positions[pos], node, pos)
                if key not in seen:
                    seen.add(key)
                    warnings.append(key)
            else:
                positions[pos] = node

    if not warnings:
        return

    print("\n  [位置提示] 检测到同一路径中的节点位置重合，画面中可能出现节点或链路重叠：")
    for time_index, node_a, node_b, pos in warnings[:max_warnings]:
        print(f"    time_index={time_index}: {node_a} 与 {node_b} 位置重合 lon/lat/alt={pos}")
    if len(warnings) > max_warnings:
        print(f"    ... 还有 {len(warnings) - max_warnings} 条重叠警告")


def classify_route_node(node):
    """
    根据节点名称判断路由节点类型。

    返回值：
        satellite、ground_station、flying_terminal、fixed_terminal 或 unknown。
    """
    if node.startswith(("LEO_", "GEO_", "MEO_")):
        return "satellite"
    if node.startswith("GroundStation"):
        return "ground_station"
    if node.startswith("Flying_Terminal"):
        return "flying_terminal"
    if node.startswith("Fixed_Terminal"):
        return "fixed_terminal"
    if node.startswith("TTC_Station"):
        return "ttc_station"
    if node.startswith("Aircraft"):
        return "flying_terminal"
    if node.startswith("User"):
        return "fixed_terminal"
    return "unknown"


def classify_link(from_node, to_node, satellites, ground_stations, flying_terminals, fixed_terminals, ttc_stations):
    """
    判断链路类型。主业务路径、地面站骨干链路和 TTC 测控接入分开显示。
    """
    from_is_sat = from_node in satellites
    to_is_sat = to_node in satellites
    from_is_ground = from_node in ground_stations
    to_is_ground = to_node in ground_stations
    from_is_flying = from_node in flying_terminals
    to_is_flying = to_node in flying_terminals
    from_is_fixed = from_node in fixed_terminals
    to_is_fixed = to_node in fixed_terminals
    from_is_ttc = from_node in ttc_stations
    to_is_ttc = to_node in ttc_stations

    if from_is_sat and to_is_sat:
        return "inter_satellite"

    if from_is_ground and to_is_ground:
        return "ground_backbone"

    if (from_is_ttc and to_is_flying) or (from_is_flying and to_is_ttc):
        return "ttc_air_access"

    if (from_is_ttc and to_is_sat) or (from_is_sat and to_is_ttc):
        return "ttc_space_access"

    from_is_endpoint = from_is_ground or from_is_flying or from_is_fixed
    to_is_endpoint = to_is_ground or to_is_flying or to_is_fixed

    if (from_is_sat and to_is_endpoint) or (from_is_endpoint and to_is_sat):
        return "space_access"

    return "unknown_link"


def add_link_occurrence(link_map, from_node, to_node, time_val, forced_type=None):
    """
    记录一条无向链路在某个时间点出现。forced_type 用于 TTC 展示列这类已知业务类型。
    """
    if not from_node or not to_node or from_node == to_node:
        return

    link_key = tuple(sorted([from_node, to_node]))

    if link_key not in link_map:
        link_map[link_key] = {
            "from": from_node,
            "to": to_node,
            "type": forced_type,
            "times": [],
        }
    elif forced_type and not link_map[link_key].get("type"):
        link_map[link_key]["type"] = forced_type

    link_map[link_key]["times"].append(time_val)


def extract_links_from_path(path_nodes, time_val, link_map):
    """
    从一条路径中提取相邻节点链路，并记录该链路出现的时间点。

    参数：
        path_nodes: 路径节点列表。
        time_val: 当前记录对应的相对秒数。
        link_map: 链路映射字典，键为排序后的节点对。
    """
    if len(path_nodes) < 2:
        return

    for i in range(len(path_nodes) - 1):
        from_node = path_nodes[i]
        to_node = path_nodes[i + 1]

        add_link_occurrence(link_map, from_node, to_node, time_val)


def extract_ttc_access_links_from_record(record, link_map):
    """
    从 ui_route_result.csv 的 TTC 展示列提取飞行终端-测控站连线。

    TTC 字段为空表示该时间步没有达标测控站，直接跳过，不作为错误。
    """
    time_val = record["time"]

    source_node = record.get("source_node_id", "")
    source_ttc = record.get("source_flying_terminal_ttc_station_id", "")
    if source_node.startswith("Flying_Terminal") and source_ttc:
        add_link_occurrence(link_map, source_node, source_ttc, time_val, forced_type="ttc_air_access")

    target_node = record.get("target_node_id", "")
    target_ttc = record.get("target_flying_terminal_ttc_station_id", "")
    if target_node.startswith("Flying_Terminal") and target_ttc:
        add_link_occurrence(link_map, target_node, target_ttc, time_val, forced_type="ttc_air_access")


def compress_time_intervals(times):
    """
    将离散时间点压缩为连续显示区间。

    参数：
        times: 时间点列表，单位为秒。

    返回：
        list[tuple]: 每个元素为 (start_sec, end_sec)。
    """
    if not times:
        return []

    sorted_times = sorted(set(times))
    intervals = []

    current_start = sorted_times[0]
    current_end = sorted_times[0]

    for t in sorted_times[1:]:
        if t == current_end + TIME_STEP:
            current_end = t
        else:
            intervals.append((current_start, current_end))
            current_start = t
            current_end = t

    intervals.append((current_start, current_end))
    return intervals


def process_route_data(records):
    """
    处理路由记录，提取所有链路并按物理/业务类型分类。

    参数：
        records: 从 CSV 中读取到的记录列表。

    返回：
        dict: 包含各类 link type 以及各类节点集合。
    """
    all_nodes = set()
    for record in records:
        path_nodes = parse_path(record["total_path"])
        all_nodes.update(path_nodes)
        for ttc_field in ("source_flying_terminal_ttc_station_id", "target_flying_terminal_ttc_station_id"):
            ttc_node = record.get(ttc_field, "")
            if ttc_node:
                all_nodes.add(ttc_node)
        for endpoint_field in ("source_node_id", "target_node_id"):
            endpoint_node = record.get(endpoint_field, "")
            if endpoint_node:
                all_nodes.add(endpoint_node)

    satellites = set()
    ground_stations = set()
    flying_terminals = set()
    fixed_terminals = set()
    ttc_stations = set()
    unknown_nodes = set()

    for node in all_nodes:
        node_type = classify_route_node(node)

        if node_type == "satellite":
            satellites.add(node)
        elif node_type == "ground_station":
            ground_stations.add(node)
        elif node_type == "flying_terminal":
            flying_terminals.add(node)
        elif node_type == "fixed_terminal":
            fixed_terminals.add(node)
        elif node_type == "ttc_station":
            ttc_stations.add(node)
        else:
            unknown_nodes.add(node)

    communication_endpoints = ground_stations | flying_terminals | fixed_terminals | ttc_stations

    node_parts = [
        f"卫星 {len(satellites)}",
        f"地面站 {len(ground_stations)}",
        f"固定终端 {len(fixed_terminals)}",
        f"飞行终端 {len(flying_terminals)}",
        f"测控站 {len(ttc_stations)}",
    ]
    if unknown_nodes:
        node_parts.append(f"未识别节点 {len(unknown_nodes)}")
    print(
        "  [展示节点] 全部动态链路共涉及 {} 个节点：{}".format(
            len(all_nodes),
            "，".join(node_parts),
        )
    )

    link_map = {}
    for record in records:
        path_nodes = parse_path(record["total_path"])
        extract_links_from_path(path_nodes, record["time"], link_map)
        extract_ttc_access_links_from_record(record, link_map)

    if not any(
        record.get("source_flying_terminal_ttc_station_id") or record.get("target_flying_terminal_ttc_station_id")
        for record in records
    ):
        print("  [链路解析] 当前路由结果不包含飞行终端—测控站展示链路。")

    typed_links = {link_type: [] for link_type in LINK_TYPE_ORDER}

    for link_data in link_map.values():
        from_node = link_data["from"]
        to_node = link_data["to"]

        link_type = link_data.get("type") or classify_link(
            from_node,
            to_node,
            satellites,
            ground_stations,
            flying_terminals,
            fixed_terminals,
            ttc_stations,
        )
        link_data["type"] = link_type
        link_data["intervals"] = compress_time_intervals(link_data["times"])
        typed_links.setdefault(link_type, []).append(link_data)

    nonempty_link_parts = [
        f"{LINK_TYPE_STYLES.get(link_type, {}).get('label', link_type)} {len(typed_links.get(link_type, []))} 条"
        for link_type in LINK_TYPE_ORDER
        if typed_links.get(link_type)
    ]
    print(
        "  [展示链路] 全部时间范围内涉及的节点对连线："
        + ("，".join(nonempty_link_parts) if nonempty_link_parts else "无可展示链路")
    )

    result = {
        "satellites": satellites,
        "ground_stations": ground_stations,
        "fixed_terminals": fixed_terminals,
        "flying_terminals": flying_terminals,
        "ttc_stations": ttc_stations,
        "communication_endpoints": communication_endpoints,
    }
    result.update(typed_links)
    return result


def export_link_data_to_json(link_data, output_path):
    """
    将链路区间数据导出为 JSON 文件，方便调试或下次清理旧链路。
    """
    output_dir = os.path.dirname(output_path)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    export_data = {}
    for link_type in LINK_TYPE_ORDER:
        export_data[link_type] = [
            {
                "from": link["from"],
                "to": link["to"],
                "type": link.get("type", link_type),
                "intervals": link["intervals"],
            }
            for link in link_data.get(link_type, [])
        ]

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(export_data, f, indent=2, ensure_ascii=False)

    print(f"  [导出] 链路区间数据已保存到: {output_path}")


def load_link_data_from_json(input_path):
    """
    从 JSON 中读取上次导出的链路数据。读取失败时返回空链路集合。
    """
    if not os.path.exists(input_path):
        return {link_type: [] for link_type in LINK_TYPE_ORDER}

    try:
        with open(input_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        result = {link_type: [] for link_type in LINK_TYPE_ORDER}
        for raw_type, links in data.items():
            link_type = LEGACY_LINK_TYPE_ALIASES.get(raw_type, raw_type)
            result.setdefault(link_type, []).extend(list(links or []))
        return result
    except Exception:
        return {link_type: [] for link_type in LINK_TYPE_ORDER}


def iter_link_types(link_data):
    """
    按固定顺序遍历链路类型，同时兼容旧 JSON 中遗留的未知 key。
    """
    seen = set()
    for link_type in LINK_TYPE_ORDER:
        seen.add(link_type)
        yield link_type
    for link_type, links in link_data.items():
        if link_type in seen or not isinstance(links, list):
            continue
        yield link_type


def print_link_summary(link_data):
    """
    打印链路摘要，便于确认解析结果。
    """
    print("\n" + "=" * 60)
    print("动态链路与显示时段摘要")
    print("=" * 60)

    for link_type in LINK_TYPE_ORDER:
        links = link_data.get(link_type, [])
        if not links:
            continue
        style = LINK_TYPE_STYLES.get(link_type, {})
        label = style.get("label", link_type)
        color = style.get("color", STK_OBJECTLINE_FALLBACK_COLOR)
        print(f"\n【{label}】显示颜色 {color}，节点对连线共 {len(links)} 条")
        for link in links:
            print(f"  {link['from']} <-> {link['to']}：{len(link['intervals'])} 个显示时段")

    print("\n" + "=" * 60)


# ===================== 第二部分：STK 连接与场景管理 =====================

def connect_stk():
    """
    连接当前已打开的 STK11 实例；如果未打开，则尝试启动新的 STK11 实例。
    """
    try:
        comtypes.CoInitialize()
    except Exception:
        pass

    try:
        ui_app = GetActiveObject("STK11.Application")
        print("  [场景] 已连接三维展示程序。")
    except Exception:
        print("  [场景] 正在启动三维展示程序...")
        try:
            ui_app = CreateObject("STK11.Application")
            ui_app.Visible = True
            ui_app.UserControl = True
            print("  [场景] 三维展示程序已启动。")
        except Exception as e:
            print(f"  [错误] 三维展示程序启动失败: {e}")
            return None

    try:
        ui_app.Visible = True
        ui_app.UserControl = True

        root = None
        for _ in range(30):
            try:
                root = ui_app.Personality2
                root.UnitPreferences
                break
            except Exception:
                root = None
                time.sleep(1)

        if root is None:
            print("  [错误] 三维展示程序启动超时。")
            return None

        return root

    except Exception as e:
        print(f"  [错误] 无法连接三维展示程序: {e}")
        return None


def load_scenario(root, scenario_path):
    """
    加载指定的 STK 场景文件。

    如果 STK 当前已经打开了场景，则复用当前场景，避免重复关闭和加载。
    """
    try:
        try:
            current_scenario = root.CurrentScenario
            if current_scenario is not None:
                current_scenario = GetBestInterface(current_scenario)
                print(f"  [场景] 已打开: {current_scenario.InstanceName}")
                return current_scenario
        except Exception:
            pass

        if not os.path.exists(scenario_path):
            print(f"  [错误] 场景文件不存在: {scenario_path}")
            return None

        scenario_abs_path = os.path.abspath(scenario_path)
        last_error = None
        for attempt in range(1, 4):
            try:
                root.LoadScenario(scenario_abs_path)
                last_error = None
                break
            except Exception as e:
                last_error = e
                print(f"  [场景] 第 {attempt} 次加载未完成，正在重试...")
                time.sleep(2)

        if last_error is not None:
            raise last_error

        scenario = None
        for _ in range(20):
            try:
                scenario = root.CurrentScenario
                if scenario is not None:
                    break
            except Exception:
                time.sleep(0.5)

        if scenario is None:
            print("  [错误] 场景加载失败。")
            return None

        scenario = GetBestInterface(scenario)
        print(f"  [场景] 加载完成: {scenario.InstanceName}")
        return scenario

    except Exception as e:
        print(f"  [错误] 加载场景失败: {e}")
        return None


def set_unit_preferences(root):
    """
    设置 STK 单位偏好，保证时间、距离、角度格式符合脚本命令要求。
    """
    try:
        root.UnitPreferences.Item("DateFormat").SetCurrentUnit("UTCG")
        root.UnitPreferences.Item("Distance").SetCurrentUnit("km")
        root.UnitPreferences.Item("Time").SetCurrentUnit("sec")
        root.UnitPreferences.Item("Angle").SetCurrentUnit("deg")
        return True
    except Exception as e:
        print(f"  [错误] 场景单位设置失败: {e}")
        return False


def build_all_object_maps(scenario):
    """
    扫描场景中的卫星、Facility 和 Aircraft 对象，并按名称建立索引。
    """
    object_maps = {
        "satellites": {},
        "facilities": {},
        "aircrafts": {},
        "chains": {},
        "ground_stations": {},
    }

    try:
        children = scenario.Children

        for i in range(children.Count):
            child = children.Item(i)
            try:
                child_name = child.InstanceName
                child_class = child.ClassName

                if child_class == "Satellite":
                    object_maps["satellites"][child_name] = GetBestInterface(child)
                elif child_class == "Facility":
                    object_maps["facilities"][child_name] = GetBestInterface(child)
                elif child_class == "Aircraft":
                    object_maps["aircrafts"][child_name] = GetBestInterface(child)
                elif child_class == "Chain":
                    object_maps["chains"][child_name] = GetBestInterface(child)
            except Exception:
                continue

    except Exception as e:
        print(f"  [错误] 无法读取场景对象: {e}")

    return object_maps


def _iter_satellite_sensors(object_maps):
    """
    遍历场景中所有卫星的直接子级 Sensor。

    返回 (satellite_name, sensor_name)；只依赖 STK 对象树，不假定 Sensor
    必须使用 ``卫星名_Sensor`` 这一命名规则。
    """
    for satellite_name, satellite in object_maps.get("satellites", {}).items():
        try:
            children = satellite.Children
            for child_index in range(children.Count):
                child = children.Item(child_index)
                try:
                    if str(child.ClassName).lower() == "sensor":
                        yield satellite_name, str(child.InstanceName)
                except Exception:
                    continue
        except Exception as exc:
            print(f"    [Sensor 警告] 无法读取卫星 {satellite_name} 的子对象: {exc}")


def collect_route_satellite_intervals(link_data, object_maps):
    """合并每颗卫星所有相邻链路的时段，保留与 ObjectLine 相同的末样本时间。

    链路的 (start, end) 表示从 start 到 end 的离散样本；实际显示至
    下一时间步之前一毫秒。相邻或重叠的链路时段合并，断链期间保留间隙。
    """
    satellite_names = set(object_maps.get("satellites", {}))
    intervals_by_satellite = {}
    for link_type in iter_link_types(link_data):
        for link in link_data.get(link_type, []):
            for node in {link["from"], link["to"]} & satellite_names:
                intervals_by_satellite.setdefault(node, []).extend(link.get("intervals", []))

    merged_by_satellite = {}
    for satellite_name, intervals in intervals_by_satellite.items():
        merged = []
        for start, end in sorted(intervals):
            if merged and start <= merged[-1][1] + TIME_STEP:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        if merged:
            merged_by_satellite[satellite_name] = merged
    return merged_by_satellite


class OrbitEphemerisRestoreError(RuntimeError):
    """轨道扩展和恢复均失败时，终止展示，避免继续使用不完整的轨道数据。"""


def get_satellite_orbit_period(satellite, sample_time):
    """读取 STK Classical Elements 的轨道周期；调用方的 Time 单位必须为秒。"""
    last_error = None
    for frame in ("J2000", "ICRF"):
        try:
            provider = GetBestInterface(
                satellite.DataProviders.GetDataPrvTimeVarFromPath(
                    f"Classical Elements/{frame}"
                )
            )
            # Avoid the SAFEARRAY/VARIANT argument lifetime bug on Python 3.8/3.9.
            sample_epoch = VARIANT(sample_time)
            result = provider.ExecSingle(sample_epoch)
            period = float(result.DataSets.GetDataSetByName("Period").GetValues()[0])
            eccentricity = float(
                result.DataSets.GetDataSetByName("Eccentricity").GetValues()[0]
            )
            if not math.isfinite(period) or period <= 0:
                raise ValueError("STK 未返回有效轨道周期")
            if not math.isfinite(eccentricity) or not 0 <= eccentricity < 1:
                raise ValueError("该卫星不是具有完整一圈的椭圆轨道")
            return period
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"无法从 STK 读取轨道周期: {last_error}")


def ensure_satellite_full_orbit_ephemeris(root, satellite, scenario):
    """补足整个播放范围内前后各半圈所需的星历，返回轨道周期（秒）。

    使用 STK 11 的 EphemerisInterval.SetExplicitInterval 和 Propagate。
    TwoBody/J2/J4 的初始历元先固定在原时刻，防止历元随传播起点移动；
    SGP4 保留原 TLE 和传播设置。失败时恢复原传播区间和初始历元引用。
    """
    satellite = GetBestInterface(satellite)
    supported = (
        STKObjects.ePropagatorTwoBody,
        STKObjects.ePropagatorJ2Perturbation,
        STKObjects.ePropagatorJ4Perturbation,
        STKObjects.ePropagatorSGP4,
    )
    propagator_type = satellite.PropagatorType
    if propagator_type not in supported:
        raise ValueError(
            "当前传播器不支持自动补足轨道；外部 .e 星历需提供覆盖完整一圈的数据"
        )
    conversion = GetBestInterface(root.ConversionUtility)

    def to_seconds(epoch):
        return float(conversion.ConvertDate("UTCG", "EpSec", str(epoch)))

    def to_utcg(seconds):
        return conversion.ConvertDate("EpSec", "UTCG", f"{seconds:.9f}")

    scene_start = to_seconds(scenario.StartTime)
    scene_stop = to_seconds(scenario.StopTime)
    sample_time = to_utcg((scene_start + scene_stop) / 2.0)
    period = get_satellite_orbit_period(satellite, sample_time)
    propagator = GetBestInterface(satellite.Propagator)
    interval = GetBestInterface(propagator.EphemerisInterval)
    old_start = to_seconds(interval.FindStartTime())
    old_stop = to_seconds(interval.FindStopTime())
    step = float(propagator.Step)
    if not math.isfinite(step) or step <= 0:
        raise ValueError("卫星传播步长必须为有效正数")
    # 多留两个原传播步长，避免显示边界落在插值数据端点上。
    required_start = scene_start - period / 2.0 - 2.0 * step
    required_stop = scene_stop + period / 2.0 + 2.0 * step
    if old_start <= required_start and old_stop >= required_stop:
        return period

    old_state = interval.State
    old_reference = (
        interval.ReferenceInterval
        if old_state == AgSTKVgtLib.eCrdnSmartIntervalStateImplicit else None
    )
    orbit_epoch = None
    epoch_reference = None
    epoch_time = None
    if propagator_type != STKObjects.ePropagatorSGP4:
        initial_state = GetBestInterface(propagator.InitialState)
        orbit_epoch = GetBestInterface(initial_state.OrbitEpoch)
        epoch_time = orbit_epoch.TimeInstant
        if orbit_epoch.State == AgSTKVgtLib.eCrdnSmartEpochStateImplicit:
            epoch_reference = orbit_epoch.ReferenceEvent

    try:
        if orbit_epoch is not None:
            orbit_epoch.SetExplicitTime(epoch_time)
        # 与场景创建共用独立VARIANT和读回校验；只扩展星历，不修改场景时段。
        requested_start = to_utcg(min(old_start, required_start))
        requested_stop = to_utcg(max(old_stop, required_stop))
        actual_start, actual_stop = set_explicit_interval_checked(
            root, interval, requested_start, requested_stop, f"{satellite.InstanceName}补足轨道"
        )
        print(
            f"    [轨道区间] {satellite.InstanceName}: "
            f"{interval.FindStartTime()} -> {interval.FindStopTime()}，"
            f"跨度 {actual_stop - actual_start:.3f} 秒，传播步长 {step:.3f} 秒。"
        )
        if (actual_start > required_start + 0.001
                or actual_stop < required_stop - 0.001):
            raise RuntimeError("STK 实际接受的传播区间与申请区间不符")
        propagator.Propagate()
        verify_interval_checked(root, interval, requested_start, requested_stop,
                                f"{satellite.InstanceName}补足轨道传播后")
        # 确认 STK 实际接受了扩展区间，不能只凭设置命令成功判断。
        if (to_seconds(interval.FindStartTime()) > required_start + 0.001
                or to_seconds(interval.FindStopTime()) < required_stop - 0.001):
            raise RuntimeError("STK 返回的星历范围仍不足一圈")
    except Exception as exc:
        try:
            if orbit_epoch is not None:
                if epoch_reference is not None:
                    orbit_epoch.SetImplicitTime(epoch_reference)
                else:
                    orbit_epoch.SetExplicitTime(epoch_time)
            # 显式区间按事先保存的时刻恢复，避免双智能历元COM参数回写出错。
            # 隐式区间继续恢复原引用；传播前先确认原范围已真实恢复。
            if old_reference is not None:
                interval.SetImplicitInterval(old_reference)
                verify_interval_checked(root, interval, to_utcg(old_start), to_utcg(old_stop),
                                        f"{satellite.InstanceName}恢复原区间")
            else:
                set_explicit_interval_checked(root, interval, to_utcg(old_start), to_utcg(old_stop),
                                              f"{satellite.InstanceName}恢复原区间")
            propagator.Propagate()
            verify_interval_checked(root, interval, to_utcg(old_start), to_utcg(old_stop),
                                    f"{satellite.InstanceName}恢复原轨道")
        except Exception as restore_error:
            raise OrbitEphemerisRestoreError(
                f"补足轨道失败且恢复原轨道失败: {exc}；{restore_error}"
            ) from restore_error
        raise RuntimeError(f"补足轨道失败，已恢复原轨道: {exc}") from exc
    print(
        f"    [完整轨道] {satellite.InstanceName} 周期 {period / 60.0:.2f} 分钟，"
        "已补足前后半圈星历；场景起止时间不变。"
    )
    return period


def configure_route_satellite_graphics(root, object_maps, link_data, scenario=None):
    """显示选路卫星的一圈空间轨道，关闭无关轨道；颜色由共用样式设置。"""
    route_satellites = collect_route_nodes(link_data) & set(object_maps.get("satellites", {}))
    configured_count = 0
    failed_count = 0
    for satellite_name in sorted(object_maps.get("satellites", {})):
        satellite_path = f"*/Satellite/{satellite_name}"
        in_route = satellite_name in route_satellites
        orbit_state = "On" if in_route else "Off"
        orbit_extent = "All" if in_route else "None"
        if in_route and scenario is not None and SHOW_FULL_ROUTE_SATELLITE_ORBITS:
            try:
                satellite = object_maps["satellites"][satellite_name]
                period = ensure_satellite_full_orbit_ephemeris(root, satellite, scenario)
                # 当前动画时刻前后各半圈，避免 All 把额外的数据也叠画出来。
                orbit_extent = f"Time {period / 2.0:.6f}"
            except OrbitEphemerisRestoreError:
                raise
            except Exception as exc:
                failed_count += 1
                print(
                    f"    [完整轨道警告] {satellite_name}: {exc}；"
                    "仅显示已有星历轨迹，不能保证完整一圈。"
                )
        commands = [
            # 旧版在这里重复切换 Basic/SetColor；现由 configure_route_node_colors 统一处理。
            # f"Graphics {satellite_path} SetAttrType Basic",
            # f"Graphics {satellite_path} SetColor {SATELLITE_DISPLAY_COLOR}",
            f"Graphics {satellite_path} Basic Orbit {orbit_state}",
            f"VO {satellite_path} Pass3D Inherit Off "
            f"OrbitLead {orbit_extent} OrbitTrail {orbit_extent}",
        ]
        try:
            for command in commands:
                root.ExecuteCommand(command)
            configured_count += 1
        except Exception as exc:
            failed_count += 1
            print(f"    [卫星样式警告] {satellite_name} 设置失败: {exc}")
    print(
        f"  [卫星样式] 已将 {configured_count} 颗卫星统一设为绿色，"
        f"本次路由涉及 {len(route_satellites)} 颗卫星并显示其空间轨道"
        + (f"；失败 {failed_count} 颗。" if failed_count else "。")
    )
    return configured_count, failed_count


def show_route_satellite_sensors(root, object_maps, link_data, scene_start_time):
    """仅在卫星参与路由的时段显示绿色 Sensor，路径外的 Sensor 保持关闭。

    使用 STK 的 DisplayTimes，而不是把整段路由中出现过的 Sensor 全时打开。
    Sensor 与相邻 ObjectLine 使用相同的显示边界，切换时间步时关闭旧对象。
    """
    # 即使关闭 Sensor 展示，也要处理所有卫星，关闭上轮残留的 Sensor。
    intervals_by_satellite = (
        collect_route_satellite_intervals(link_data, object_maps)
        if SHOW_ROUTE_SATELLITE_SENSORS else {}
    )
    all_sensors = list(_iter_satellite_sensors(object_maps))
    enabled_count = 0
    failed_count = 0
    satellites_with_sensor = set()

    for satellite_name, sensor_name in all_sensors:
        sensor_path = f"*/Satellite/{satellite_name}/Sensor/{sensor_name}"
        try:
            # 每轮重新关闭并替换时段，避免上次路由留下的 Sensor 或显示区间。
            root.ExecuteCommand(f"Graphics {sensor_path} Show Off")
            sensor = GetBestInterface(
                object_maps["satellites"][satellite_name].Children.Item(sensor_name)
            )
            apply_satellite_sensor_color(sensor)
            intervals = intervals_by_satellite.get(satellite_name, [])
            if not intervals:
                continue
            # 禁止足迹在断链后残留，确保残影也受建链时段控制。
            root.ExecuteCommand(
                f"Graphics {sensor_path} Persist Time 0 UseDisplayTimesForOnOff On"
            )
            time_parts = [
                '"{}" "{}"'.format(
                    convert_relative_sec_to_utcg(scene_start_time, start),
                    convert_relative_sec_to_utcg(
                        scene_start_time, end + TIME_STEP - DISPLAY_INTERVAL_END_OFFSET_SEC
                    ),
                )
                for start, end in intervals
            ]
            # 先显式启用区间显示，再替换列表；仅 Replace 不会切换 STK 11 的显示模式。
            root.ExecuteCommand(f"DisplayTimes {sensor_path} State Interval")
            root.ExecuteCommand(
                f"DisplayTimes {sensor_path} Intervals Replace {len(intervals)} "
                + " ".join(time_parts)
            )
            # 时段设置成功后才开启，避免更新旧路由时短暂全时显示。
            root.ExecuteCommand(f"Graphics {sensor_path} Show On")
            enabled_count += 1
            satellites_with_sensor.add(satellite_name)
        except Exception as exc:
            # 设置失败时不退回全时显示，避免误展示未建链的 Sensor。
            execute_stk_command(root, f"Graphics {sensor_path} Show Off", quiet=True)
            failed_count += 1
            print(
                f"    [Sensor 警告] 设置 {satellite_name}/{sensor_name} 显示状态失败: {exc}"
            )

    missing_satellites = sorted(set(intervals_by_satellite) - satellites_with_sensor)
    if missing_satellites:
        print(
            "  [Sensor 警告] 以下选路卫星没有找到可显示的 Sensor: "
            + ", ".join(missing_satellites)
        )

    print(
        f"  [Sensor 显示] 已为 {enabled_count} 个绿色卫星 Sensor 配置建链显示时段"
        + (f"；失败 {failed_count} 个" if failed_count else "。")
    )
    return enabled_count, failed_count


def get_trunc_object_path(obj_name, object_maps):
    """
    获取 STK 对象的 TruncObjectPath，例如 Satellite/LEO_...。
    """
    satellites = object_maps.get("satellites", {})
    facilities = object_maps.get("facilities", {})
    aircrafts = object_maps.get("aircrafts", {})

    if obj_name in satellites:
        return f"Satellite/{obj_name}"
    if obj_name in facilities:
        return f"Facility/{obj_name}"
    if obj_name in aircrafts:
        return f"Aircraft/{obj_name}"

    return None


def get_connect_object_path(obj_name, object_maps):
    """
    获取 STK Connect 命令使用的完整对象路径，例如 */Satellite/LEO_...。
    """
    trunc_path = get_trunc_object_path(obj_name, object_maps)
    if trunc_path:
        return f"*/{trunc_path}"
    return None


def execute_stk_command(root, command, quiet=True):
    """
    执行 STK Connect 命令。

    quiet=True 时忽略失败提示，适合批量设置不同类型对象的显示属性。
    """
    try:
        root.ExecuteCommand(command)
        return True
    except Exception as e:
        if not quiet:
            print(f"    [警告] Connect 命令执行失败: {command} | {e}")
        return False


def clear_existing_object_lines(root):
    """
    清理上一次链路展示留下的 ObjectLine，避免旧路由和新路由叠加显示。
    """
    command = "VO * ObjectLine DeleteAll"

    if execute_stk_command(root, command, quiet=True):
        return True

    print("  [链路] 将逐条更新已有连线。")
    return False


def hide_computed_access_graphics(root, scenario):
    """Hide direct STK Access graphics without discarding computed access data."""
    command_ok = execute_stk_command(
        root,
        "Graphics * SetAccessGfx Computed Show Off ShowLine Off ShowAnim Off ShowStatic Off",
        quiet=False,
    )
    scenario_ok = False
    try:
        graphics = GetBestInterface(scenario.Graphics)
        graphics.AccessLinesVisible = False
        graphics.AccessAnimHigh = False
        graphics.AccessStatHigh = False
        scenario_ok = True
    except Exception as exc:
        print(f"  [Access 样式] 场景全局图形设置未完成: {exc}")
    if not command_ok and not scenario_ok:
        raise RuntimeError("无法关闭已计算的 STK Access 连线。")
    print("  [Access 样式] 已关闭场景中的直接 Access 连线和高亮。")


def clear_previous_analysis_graphics(root, scenario):
    """Remove visualization objects created by the platform's two analyses.

    CoverageDefinition1 and Chain_Flying_Terminal_N_Pro are generated by
    coverage_report.py and access_report_pro.py.  Their 3D graphics can outlive
    the previous analysis.  Removing these generated objects leaves the scene's
    satellites, terminals, and user-created analysis objects untouched.
    """
    removed = []
    children = scenario.Children
    for index in range(int(children.Count) - 1, -1, -1):
        child = GetBestInterface(children.Item(index))
        name = str(getattr(child, "InstanceName", ""))
        class_name = str(getattr(child, "ClassName", ""))
        platform_coverage = class_name == "CoverageDefinition" and name == "CoverageDefinition1"
        platform_access = class_name == "Chain" and ROUTE_ACCESS_CHAIN_RE.fullmatch(name)
        if platform_coverage or platform_access:
            child.Unload()
            removed.append(name)
    hide_computed_access_graphics(root, scenario)
    print("  [分析样式] 已移除平台生成的覆盖/可见性对象: " + (", ".join(removed) if removed else "无"))


def hide_previous_sensor_graphics(root, object_maps):
    """Close sensor cones from earlier analyses and route displays.

    The current route's satellite sensors are turned on again later by
    show_route_satellite_sensors().
    """
    hidden = 0
    failed = []
    for group_name, object_type in (("satellites", "Satellite"), ("aircrafts", "Aircraft")):
        for object_name, obj in object_maps.get(group_name, {}).items():
            if group_name == "aircrafts" and not object_name.startswith("Flying_Terminal_"):
                continue
            children = obj.Children
            for index in range(int(children.Count)):
                child = children.Item(index)
                if str(getattr(child, "ClassName", "")) != "Sensor":
                    continue
                sensor_name = str(child.InstanceName)
                if group_name == "aircrafts" and sensor_name != f"{object_name}_Sensor":
                    continue
                sensor_path = f"*/{object_type}/{object_name}/Sensor/{sensor_name}"
                if execute_stk_command(root, f"Graphics {sensor_path} Show Off", quiet=False):
                    hidden += 1
                else:
                    failed.append(sensor_path)
    if failed:
        raise RuntimeError("无法清理旧 Sensor 图形: " + ", ".join(failed))
    print(f"  [分析样式] 已关闭 {hidden} 个旧 Sensor 图形。")


def clear_object_lines_for_link_data(root, link_data, object_maps):
    """
    按链路数据逐条删除 ObjectLine，用于清理上一次展示留下的线。
    """
    deleted = 0
    seen = set()

    for group_name in iter_link_types(link_data):
        for link in link_data.get(group_name, []):
            from_node = link.get("from")
            to_node = link.get("to")
            if not from_node or not to_node:
                continue

            key = tuple(sorted((from_node, to_node)))
            if key in seen:
                continue
            seen.add(key)

            from_trunc = get_trunc_object_path(from_node, object_maps)
            to_trunc = get_trunc_object_path(to_node, object_maps)
            if not from_trunc or not to_trunc:
                continue

            if execute_stk_command(root, f"VO * ObjectLine Delete FromObj {from_trunc} ToObj {to_trunc}", quiet=True):
                deleted += 1

            execute_stk_command(root, f"VO * ObjectLine Delete FromObj {to_trunc} ToObj {from_trunc}", quiet=True)

    return deleted


def should_hide_chain_graphics(chain_name):
    """
    判断 Chain 是否属于链路展示前需要隐藏的覆盖性分析 Chain。

    默认只处理 access_report.py 创建的 Chain_ 前缀对象，避免影响用户手动创建的其他 Chain。
    """
    if not CHAIN_NAME_PREFIXES_TO_HIDE:
        return True

    return any(chain_name.startswith(prefix) for prefix in CHAIN_NAME_PREFIXES_TO_HIDE)


def set_chain_graphics_visible(root, chain_name, chain_obj, visible):
    """
    控制 Chain 的 2D/3D 图形显示。

    STK 版本和对象类型对 Connect/COM 图形接口支持不完全一致，因此这里按多种方式尝试；
    任一方式成功即可。失败会安静跳过，不影响后续 ObjectLine 链路展示。
    """
    ok = False
    show_state = "On" if visible else "Off"
    chain_path = f"*/Chain/{chain_name}"

    commands = [
        f"Graphics {chain_path} Show {show_state}",
        f"VO {chain_path} Show {show_state}",
        f"Graphics {chain_path} SetShow {show_state}",
        f"VO {chain_path} SetShow {show_state}",
    ]
    for command in commands:
        ok = execute_stk_command(root, command, quiet=True) or ok

    try:
        chain = GetBestInterface(chain_obj)

        for interface_name in ("Graphics", "VO"):
            try:
                interface = GetBestInterface(getattr(chain, interface_name))
            except Exception:
                continue

            for attr_name in ("Show", "Visible", "IsVisible"):
                try:
                    setattr(interface, attr_name, visible)
                    ok = True
                except Exception:
                    pass

            try:
                attrs = GetBestInterface(interface.Attributes)
                for attr_name in ("Show", "Visible", "IsVisible"):
                    try:
                        setattr(attrs, attr_name, visible)
                        ok = True
                    except Exception:
                        pass
            except Exception:
                pass
    except Exception:
        pass

    return ok


def hide_existing_chain_graphics(root, object_maps):
    """
    隐藏覆盖性分析脚本留下的 Chain 可视化红线，保留 Chain 对象本身。
    """
    chains = object_maps.get("chains", {})
    if not chains:
        return 0

    hidden_count = 0
    skipped_count = 0

    for chain_name, chain_obj in chains.items():
        if not should_hide_chain_graphics(chain_name):
            skipped_count += 1
            continue

        if set_chain_graphics_visible(root, chain_name, chain_obj, False):
            hidden_count += 1

    return hidden_count


def collect_route_nodes(link_data):
    """
    汇总本次链路展示涉及到的全部节点名称。
    """
    route_nodes = set()

    for link_type in iter_link_types(link_data):
        for link in link_data.get(link_type, []):
            route_nodes.add(link["from"])
            route_nodes.add(link["to"])

    return route_nodes


def configure_route_node_colors(root, object_maps):
    """恢复所有节点/ID/轨迹颜色，也兼容创建阶段尚未统一配色的旧场景。"""
    configured_count = 0
    failed_count = 0
    for group_name in ("satellites", "facilities", "aircrafts"):
        for obj_name, obj in object_maps.get(group_name, {}).items():
            try:
                apply_node_color(obj)
                configured_count += 1
            except Exception as exc:
                failed_count += 1
                print(f"    [节点样式警告] {obj_name} 设置失败: {exc}")
    print(
        f"  [节点样式] 已设置 {configured_count} 个节点及 ID：卫星/地面为绿色，飞行终端为黄色"
        + (f"；失败 {failed_count} 个。" if failed_count else "。")
    )
    return configured_count, failed_count


def show_only_route_aircraft_tracks(root, object_maps, link_data):
    """保留原来的轨迹筛选规则；只操作 Aircraft，发送端和接收端同样处理。"""
    route_nodes = collect_route_nodes(link_data)
    for obj_name, aircraft in object_maps.get("aircrafts", {}).items():
        try:
            set_aircraft_track_visible(root, aircraft, obj_name in route_nodes)
        except Exception as exc:
            print(f"    [飞行轨迹警告] {obj_name} 设置失败: {exc}")


# 旧实现已由共用样式函数替代；按需求注释保留，便于对照。
# def is_terminal_object(obj_name, object_maps):
#     """
#     判断对象是否属于需要控制轨迹线的通信终端。
#
#     固定终端通常是 Facility，飞行终端通常是 Aircraft。
#     """
#     node_type = classify_route_node(obj_name)
#     if node_type in ("fixed_terminal", "flying_terminal", "ground_station", "ttc_station"):
#         return True
#
#     return obj_name in object_maps.get("facilities", {}) or obj_name in object_maps.get("aircrafts", {})


# 旧实现已由共用样式函数替代；按需求注释保留，便于对照。
# def iter_terminal_objects(object_maps):
#     """
#     遍历场景中的全部终端对象，包括 Facility 和 Aircraft。
#     """
#     for group_name in ("facilities", "aircrafts"):
#         for obj_name, obj in object_maps.get(group_name, {}).items():
#             if is_terminal_object(obj_name, object_maps):
#                 yield obj_name, obj


# 旧实现已由共用样式函数替代；按需求注释保留，便于对照。
# def configure_route_terminal_graphics(root, object_maps):
#     """统一终端轨迹与节点颜色，不依赖其处于发送端还是接收端。
#
#     Aircraft（含旧 Aircraft 命名）及 Flying_Terminal 使用黄色；其余 Facility
#     地面节点使用绿色。Basic 关闭移动对象的场景颜色继承，使节点和轨迹同色。
#     静态 Facility 的继承和独立节点颜色通过其 Graphics 接口设置。
#     """
#     configured_count = 0
#     failed_count = 0
#     for obj_name, obj in iter_terminal_objects(object_maps):
#         obj_path = get_connect_object_path(obj_name, object_maps)
#         is_aircraft = obj_name in object_maps.get("aircrafts", {})
#         is_flying = is_aircraft or classify_route_node(obj_name) == "flying_terminal"
#         color = FLYING_TERMINAL_DISPLAY_COLOR if is_flying else GROUND_NODE_DISPLAY_COLOR
#         try:
#             if is_aircraft:
#                 root.ExecuteCommand(f"Graphics {obj_path} SetAttrType Basic")
#                 root.ExecuteCommand(f"Graphics {obj_path} Basic Inherit Off Color {color}")
#             else:
#                 graphics = GetBestInterface(GetBestInterface(obj).Graphics)
#                 graphics.InheritFromScenario = False
#             root.ExecuteCommand(f"Graphics {obj_path} SetColor {color}")
#             if not is_aircraft:
#                 # Facility 可独立覆盖节点颜色；显式刷新，避免旧展示样式残留。
#                 graphics.MarkerColor = 65535 if is_flying else 65280
#             configured_count += 1
#         except Exception as exc:
#             failed_count += 1
#             print(f"    [终端样式警告] {obj_name} 设置失败: {exc}")
#     print(
#         f"  [终端样式] 已设置 {configured_count} 个终端/地面节点："
#         "飞行终端轨迹与节点为黄色，其他地面节点为绿色"
#         + (f"；失败 {failed_count} 个。" if failed_count else "。")
#     )
#     return configured_count, failed_count


def set_object_label_visible(root, obj_name, obj, object_maps, visible):
    """
    控制 STK 对象名称标签的显示或隐藏。

    优先使用 Connect 命令：
        Graphics <ObjectPath> Label Show On/Off

    同时尝试通过 COM 属性设置 LabelVisible，以兼容不同 STK 对象类型。
    """
    ok = False
    show_state = "On" if visible else "Off"
    obj_path = get_connect_object_path(obj_name, object_maps)

    if obj_path:
        ok = execute_stk_command(root, f"Graphics {obj_path} Label Show {show_state}", quiet=True) or ok

    try:
        obj = GetBestInterface(obj)

        try:
            gfx = GetBestInterface(obj.Graphics)

            try:
                gfx.LabelVisible = visible
                ok = True
            except Exception:
                pass

            try:
                attrs = GetBestInterface(gfx.Attributes)
                attrs.LabelVisible = visible
                ok = True
            except Exception:
                pass
        except Exception:
            pass

        try:
            vo = GetBestInterface(obj.VO)

            for attr_name in ("Attributes",):
                try:
                    vo_attrs = GetBestInterface(getattr(vo, attr_name))
                    vo_attrs.LabelVisible = visible
                    ok = True
                except Exception:
                    pass

                try:
                    vo_attrs.IsLabelVisible = visible
                    ok = True
                except Exception:
                    pass

            try:
                vo.LabelVisible = visible
                ok = True
            except Exception:
                pass

            try:
                vo.IsLabelVisible = visible
                ok = True
            except Exception:
                pass
        except Exception:
            pass

    except Exception:
        return False

    return ok


# 旧实现已由共用样式函数替代；按需求注释保留，便于对照。
# def set_terminal_track_visible(root, obj_name, object_maps, visible):
#     """
#     控制终端轨迹线显示。
#
#     STK 中 2D 轨迹主要通过 Graphics Pass2D 控制，
#     3D 轨迹主要通过 VO Pass3D 控制。对于不支持轨迹的静态 Facility，
#     命令失败会被安静跳过。
#     """
#     obj_path = get_connect_object_path(obj_name, object_maps)
#     if not obj_path:
#         return False
#
#     if visible:
#         pass2d_cmd = f"Graphics {obj_path} Pass2D GrndLead All GrndTrail All"
#         pass3d_cmds = [
#             f"VO {obj_path} Pass3D Inherit Off",
#             f"VO {obj_path} Pass3D GroundLead All GroundTrail All",
#         ]
#     else:
#         pass2d_cmd = f"Graphics {obj_path} Pass2D GrndLead None GrndTrail None"
#         pass3d_cmds = [
#             f"VO {obj_path} Pass3D Inherit Off",
#             f"VO {obj_path} Pass3D GroundLead None GroundTrail None",
#         ]
#
#     ok = execute_stk_command(root, pass2d_cmd, quiet=True)
#     for cmd in pass3d_cmds:
#         ok = execute_stk_command(root, cmd, quiet=True) or ok
#
#     return ok


# 旧实现已由共用样式函数替代；按需求注释保留，便于对照。
# def show_only_route_terminal_tracks(root, object_maps, link_data):
#     """
#     隐藏所有终端轨迹线，只保留本次链路相关终端的轨迹线。
#     """
#     route_nodes = collect_route_nodes(link_data)
#
#     hidden_count = 0
#     for obj_name, _ in iter_terminal_objects(object_maps):
#         if set_terminal_track_visible(root, obj_name, object_maps, False):
#             hidden_count += 1
#
#     shown_count = 0
#     for obj_name in route_nodes:
#         if is_terminal_object(obj_name, object_maps):
#             if set_terminal_track_visible(root, obj_name, object_maps, True):
#                 shown_count += 1


def show_only_route_object_labels(root, object_maps, link_data):
    """
    隐藏所有对象 ID，只显示本次画线链路涉及到的对象 ID。
    """
    route_nodes = collect_route_nodes(link_data)

    execute_stk_command(root, "Graphics * Label Show Off", quiet=True)

    for group_name in ("satellites", "facilities", "aircrafts"):
        for obj_name, obj in object_maps[group_name].items():
            set_object_label_visible(root, obj_name, obj, object_maps, False)

    shown_count = 0

    for obj_name in route_nodes:
        if obj_name in object_maps["satellites"]:
            if set_object_label_visible(root, obj_name, object_maps["satellites"][obj_name], object_maps, True):
                shown_count += 1

        elif obj_name in object_maps["facilities"]:
            if set_object_label_visible(root, obj_name, object_maps["facilities"][obj_name], object_maps, True):
                shown_count += 1

        elif obj_name in object_maps["aircrafts"]:
            if set_object_label_visible(root, obj_name, object_maps["aircrafts"][obj_name], object_maps, True):
                shown_count += 1



def validate_link_objects(link_data, object_maps):
    """
    校验链路两端对象是否存在于当前 STK 场景中，并过滤无效链路。
    """
    all_objects = {
        **object_maps.get("satellites", {}),
        **object_maps.get("facilities", {}),
        **object_maps.get("aircrafts", {}),
    }

    valid_link_data = {link_type: [] for link_type in LINK_TYPE_ORDER}
    errors = []

    for link_type in iter_link_types(link_data):
        valid_link_data.setdefault(link_type, [])
        for link in link_data.get(link_type, []):
            from_exists = link["from"] in all_objects
            to_exists = link["to"] in all_objects

            if from_exists and to_exists:
                valid_link_data[link_type].append(link)
            else:
                if not from_exists:
                    errors.append(f"对象 {link['from']!r} 未找到")
                if not to_exists:
                    errors.append(f"对象 {link['to']!r} 未找到")

    if errors:
        print("\n  [对象错误]")
        for error in errors[:10]:
            print(f"    警告: {error}")
        if len(errors) > 10:
            print(f"    ... 还有 {len(errors) - 10} 个警告")

    return valid_link_data


# ===================== 第三部分：ObjectLine 创建与显示区间设置 =====================

def convert_relative_sec_to_utcg(scene_start_time, sec):
    """
    将相对秒数转换为 STK 可识别的 UTCG 绝对时间字符串。
    """
    try:
        time_str = scene_start_time.strip()

        if "." in time_str:
            start_dt = datetime.strptime(time_str, "%d %b %Y %H:%M:%S.%f")
        else:
            start_dt = datetime.strptime(time_str, "%d %b %Y %H:%M:%S")

        target_dt = start_dt + timedelta(seconds=sec)
        return target_dt.strftime("%d %b %Y %H:%M:%S.%f")[:-3]

    except Exception:
        return f"{sec} sec"


def create_or_update_object_line(root, from_obj_trunc, to_obj_trunc, color, line_width, draw_as_great_arc="Off"):
    """
    创建或更新一条 STK ObjectLine。

    如果同一对对象之间已经有旧连线，则先删除再重新创建。
    """
    try:
        delete_cmd = f"VO * ObjectLine Delete FromObj {from_obj_trunc} ToObj {to_obj_trunc}"
        try:
            root.ExecuteCommand(delete_cmd)
        except Exception:
            pass

        def add_object_line(line_color=None):
            color_option = f"Color {line_color} " if line_color else ""
            add_cmd = (
                f"VO * ObjectLine Add "
                f"FromObj {from_obj_trunc} "
                f"ToObj {to_obj_trunc} "
                f"Show On "
                f"{color_option}"
                f"LineWidth {line_width}"
            )
            root.ExecuteCommand(add_cmd)

        try:
            add_object_line(color)
            actual_color = color
        except Exception as color_error:
            if color == STK_OBJECTLINE_FALLBACK_COLOR:
                raise
            # STK Connect 对颜色名支持有限；样式色失败时用基础色兜底，保证线能创建。
            try:
                add_object_line(STK_OBJECTLINE_FALLBACK_COLOR)
                actual_color = STK_OBJECTLINE_FALLBACK_COLOR
                print(f"    [样式提示] 颜色 {color} 不可用，已改用 {STK_OBJECTLINE_FALLBACK_COLOR}。")
            except Exception as fallback_error:
                add_object_line()
                actual_color = "默认颜色"
                print("    [样式提示] 指定颜色不可用，已改用默认颜色。")

        apply_surface_line_mode(root, from_obj_trunc, to_obj_trunc, draw_as_great_arc)

        print(
            f"    [三维连线] {from_obj_trunc} <-> {to_obj_trunc}，"
            f"显示颜色 {actual_color}"
        )
        return True

    except Exception as e:
        print(f"    [错误] 创建连线失败: {e}")
        return False


def apply_display_intervals(root, from_obj_trunc, to_obj_trunc, intervals, scene_start_time, draw_as_great_arc="Off"):
    """
    为 ObjectLine 应用显示时间区间。

    每个区间覆盖 start_sec 到 end_sec 对应的时间步；停止时间设在下一时间步
    之前一毫秒，避免切换瞬间新旧连线重叠。
    """
    try:
        if not intervals:
            return True

        clear_cmd = (
            f"VO * ObjectLine Modify "
            f"FromObj {from_obj_trunc} "
            f"ToObj {to_obj_trunc} "
            f"DeleteAllIntervals"
        )

        try:
            root.ExecuteCommand(clear_cmd)
        except Exception:
            pass

        time_parts = []
        for start_sec, end_sec in intervals:
            actual_start = start_sec
            actual_end = end_sec + TIME_STEP - DISPLAY_INTERVAL_END_OFFSET_SEC

            start_utcg = convert_relative_sec_to_utcg(scene_start_time, actual_start)
            end_utcg = convert_relative_sec_to_utcg(scene_start_time, actual_end)
            time_parts.append(f'"{start_utcg}" "{end_utcg}"')

        interval_count = len(intervals)
        interval_str = " ".join(time_parts)

        add_interval_cmd = (
            f"VO * ObjectLine Modify "
            f"FromObj {from_obj_trunc} "
            f"ToObj {to_obj_trunc} "
            f"IntervalType UseIntervals "
            f"AddIntervals {interval_count} {interval_str}"
        )

        root.ExecuteCommand(add_interval_cmd)
        apply_surface_line_mode(root, from_obj_trunc, to_obj_trunc, draw_as_great_arc)
        print(f"    [显示时段] 已配置 {interval_count} 个")
        return True

    except Exception as e:
        print(f"    [错误] 设置区间失败: {e}")
        return False


def get_current_scenario_path(root):
    """
    返回 Timeline 等 Connect 命令需要的场景路径，例如 */Scenario/MyScenario。
    """
    try:
        scenario = root.CurrentScenario
        scenario_name = scenario.InstanceName
        if scenario_name:
            return f"*/Scenario/{scenario_name}"
    except Exception:
        pass
    return "*"


def ensure_timeline_view(root):
    """
    将 Timeline View 集成到 STK 主窗口底部。

    不同 STK11 安装对 Timeline 窗口命令兼容性略有差异：
    先尝试操作已有 Timeline，失败时再创建一个，避免每次运行都重复创建。
    """
    if not SHOW_TIMELINE_VIEW:
        return

    scenario_path = get_current_scenario_path(root)
    existing_ok = False
    for command in (
        f"Timeline {scenario_path} Integrate",
        f"Timeline {scenario_path} Dock Bottom",
        f"Timeline {scenario_path} Raise",
        f"Timeline {scenario_path} Refresh",
    ):
        existing_ok = execute_stk_command(root, command, quiet=True) or existing_ok

    if existing_ok:
        print("  [完成] 已显示并停靠 Timeline View。")
        return

    for command in (
        f"Timeline {scenario_path} CreateWindow",
        f"Timeline {scenario_path} Dock Bottom",
        f"Timeline {scenario_path} Raise",
        f"Timeline {scenario_path} Refresh",
    ):
        execute_stk_command(root, command, quiet=False)

    print("  [完成] 已创建并停靠 Timeline View。")


def configure_animation_settings(root):
    """
    配置 STK 播放步长和刷新间隔。

    TimeStep 控制每次播放跳过多少仿真时间；RefreshDelta 控制真实时间刷新节奏。
    当前链路结果按秒采样，默认 1 sec / 0.2 sec 可以较清楚地观察链路切换。
    """
    scenario_path = get_current_scenario_path(root)
    commands = [
        f"SetAnimation {scenario_path} AnimationMode Normal",
        f"SetAnimation {scenario_path} EndMode {ANIMATION_END_MODE}",
        f"SetAnimation {scenario_path} TimeStep {ANIMATION_TIME_STEP_SEC:g}",
        f"SetAnimation {scenario_path} RefreshMode RefreshDelta",
        f"SetAnimation {scenario_path} RefreshDelta {ANIMATION_REFRESH_DELTA_SEC:g}",
    ]

    ok = False
    for command in commands:
        ok = execute_stk_command(root, command, quiet=True) or ok


def prepare_stk_3d_display(root):
    """
    将 STK 工作区切到 3D 展示状态。

    不同 STK11 小版本对窗口 Connect 命令支持不完全一致，所以这里使用多条
    兼容命令逐个尝试；失败命令静默跳过，不影响链路显示结果。
    """
    if not AUTO_OPEN_STK_3D_VIEW:
        return

    configure_animation_settings(root)

    # 链路展示只保留独立的 3D 画面：隐藏 Object Browser，关闭/最小化
    # 2D 和 Timeline，并把现有 3D Graphics 窗口从 STK 主工作区浮动出来。
    # STK 进程仍负责场景和渲染，但用户看到的是单独的 3D 窗口。
    from Scenario_Create.stk_connector import prepare_3d_only_display

    prepare_3d_only_display(root)
    commands = []

    if AUTO_START_ANIMATION:
        commands.extend([
            "Animate * Start",
            "Animate * PlayForward",
        ])

    for command in commands:
        execute_stk_command(root, command, quiet=True)

    if SHOW_TIMELINE_VIEW:
        ensure_timeline_view(root)

    print("  [画面] 已切换为独立三维视图，动画处于暂停状态。")


def control_stk_animation(action):
    """控制已有 STK 场景的播放/暂停，供图形界面按钮调用。"""
    try:
        comtypes.CoInitialize()
    except Exception:
        pass

    try:
        ui_app = GetActiveObject("STK11.Application")
        root = ui_app.Personality2
        root.UnitPreferences
    except Exception as exc:
        print(f"  [错误] 当前没有可控制的三维画面: {exc}")
        return False

    commands_by_action = {
        "play": ("Animate * Start", "Animate * PlayForward"),
        "pause": ("Animate * Pause",),
        "reset": ("Animate * Reset",),
    }
    commands = commands_by_action.get(action)
    if not commands:
        print(f"  [错误] 不支持的动画控制动作: {action}")
        return False

    success = False
    for command in commands:
        success = execute_stk_command(root, command, quiet=True) or success

    if success:
        action_text = {"play": "播放", "pause": "暂停", "reset": "回退到起点"}[action]
        print(f"  [动画] 已{action_text}。")
    else:
        action_text = {"play": "播放", "pause": "暂停", "reset": "回退"}[action]
        print(f"  [错误] 动画{action_text}失败。")
    return success


def apply_surface_line_mode(root, from_obj_trunc, to_obj_trunc, draw_as_great_arc="Off"):
    """
    尝试把 ObjectLine 设置为 3D Graphics 界面里的 Surface Line。

    STK11 的公开 ObjectLine Connect 文档主要暴露 DrawAsGreatArc。
    地面站-地面站链路需要 GreatArc On，否则直线可能穿过地球内部而不可见。
    部分版本支持 SurfaceLine/SurfaceLineType 相关参数；这里逐个尝试，
    不支持时静默跳过，避免影响主 ObjectLine 创建。
    """
    commands = [
        (
            f"VO * ObjectLine Modify "
            f"FromObj {from_obj_trunc} "
            f"ToObj {to_obj_trunc} "
            f"DrawAsGreatArc {draw_as_great_arc}"
        ),
        (
            f"VO * ObjectLine Modify "
            f"FromObj {from_obj_trunc} "
            f"ToObj {to_obj_trunc} "
            f"SurfaceLineType {SURFACE_LINE_TYPE}"
        ),
        (
            f"VO * ObjectLine Modify "
            f"FromObj {from_obj_trunc} "
            f"ToObj {to_obj_trunc} "
            f"SurfaceLine On"
        ),
    ]

    for command in commands:
        try:
            root.ExecuteCommand(command)
            return True
        except Exception:
            continue

    return False


def configure_links(root, links, link_type, object_maps, scene_start_time):
    """
    配置一组链路，包括创建连线和应用显示时间区间。
    """
    style = LINK_TYPE_STYLES.get(link_type, LINK_TYPE_STYLES["unknown_link"])
    color = style["color"]
    line_width = style["line_width"]
    draw_as_great_arc = style.get("draw_as_great_arc", "Off")

    success_count = 0
    fail_count = 0

    for link in links:
        from_trunc = get_trunc_object_path(link["from"], object_maps)
        to_trunc = get_trunc_object_path(link["to"], object_maps)

        if not from_trunc or not to_trunc:
            print(f"    [跳过] 对象路径无效: {link['from']} <-> {link['to']}")
            fail_count += 1
            continue

        if create_or_update_object_line(root, from_trunc, to_trunc, color, line_width, draw_as_great_arc):
            if apply_display_intervals(root, from_trunc, to_trunc, link["intervals"], scene_start_time, draw_as_great_arc):
                success_count += 1
            else:
                fail_count += 1
        else:
            fail_count += 1

    return success_count, fail_count


def configure_all_links(root, link_data, object_maps, scene_start_time):
    """
    配置所有链路类型。
    """
    print("\n开始配置三维动态链路...")

    total_success = 0
    total_fail = 0
    for link_type in LINK_TYPE_ORDER:
        links = link_data.get(link_type, [])
        if not links:
            continue
        style = LINK_TYPE_STYLES.get(link_type, LINK_TYPE_STYLES["unknown_link"])
        print(f"\n【{style['label']}】待配置节点对连线 {len(links)} 条")
        success_count, fail_count = configure_links(
            root,
            links,
            link_type,
            object_maps,
            scene_start_time,
        )
        total_success += success_count
        total_fail += fail_count

    print(
        f"\n[链路配置结果] 成功 {total_success} 条，失败或跳过 {total_fail} 条。"
    )
    return total_success, total_fail


# ===================== 第四部分：主流程 =====================

def main():
    print("链路动态展示")
    print(f"时间范围: {SCENARIO_START_TIME} — {SCENARIO_STOP_TIME}")

    try:
        records = load_route_result_csv(ROUTE_RESULT_CSV, DISPLAY_TIME_INDEX)
    except Exception as e:
        print(f"[错误] 无法读取链路结果: {e}")
        return False

    if not records:
        print("[结果] 没有可展示的有效链路。")
        root = connect_stk()
        if root is not None:
            scenario = load_scenario(root, SCENARIO_FILE_PATH)
            if scenario is not None:
                clear_previous_analysis_graphics(root, scenario)
                object_maps = build_all_object_maps(scenario)
                hide_previous_sensor_graphics(root, object_maps)
                configure_route_node_colors(root, object_maps)
                configure_route_satellite_graphics(root, object_maps, {}, scenario)
                show_only_route_object_labels(root, object_maps, {})
                show_only_route_aircraft_tracks(root, object_maps, {})
                if HIDE_EXISTING_CHAIN_GRAPHICS:
                    hide_existing_chain_graphics(root, object_maps)
            if CLEAR_EXISTING_OBJECT_LINES:
                clear_existing_object_lines(root)
        return False

    link_data = process_route_data(records)
    warn_overlapping_route_nodes(records)

    script_dir = os.path.dirname(os.path.abspath(__file__))
    output_path = os.path.join(script_dir, INTERVAL_JSON_OUTPUT)
    previous_link_data = load_link_data_from_json(output_path)

    if EXPORT_INTERVAL_JSON:
        export_link_data_to_json(link_data, output_path)

    print_link_summary(link_data)

    root = connect_stk()
    if root is None:
        print("[错误] 无法启动三维画面。")
        return False

    # 场景加载和渲染开始前先隐藏非三维界面，避免对象树或二维窗口短暂出现。
    execute_stk_command(root, "ObjectBrowser / Hide", quiet=True)
    execute_stk_command(root, "Window2D * Minimize", quiet=True)

    scenario = load_scenario(root, SCENARIO_FILE_PATH)
    if scenario is None:
        print("[错误] 场景加载失败。")
        return False

    set_unit_preferences(root)
    # 先清除上轮链路和覆盖/可见性分析在当前场景留下的三维样式。
    clear_previous_analysis_graphics(root, scenario)
    object_maps = build_all_object_maps(scenario)
    hide_previous_sensor_graphics(root, object_maps)

    if CLEAR_EXISTING_OBJECT_LINES:
        clear_existing_object_lines(root)

    if HIDE_EXISTING_CHAIN_GRAPHICS:
        hide_existing_chain_graphics(root, object_maps)

    if CLEAR_EXISTING_OBJECT_LINES:
        clear_object_lines_for_link_data(root, previous_link_data, object_maps)
        clear_object_lines_for_link_data(root, link_data, object_maps)

    # 旧图形清理完毕后再将三维展示窗口置于前台。
    prepare_stk_3d_display(root)

    valid_link_data = validate_link_objects(link_data, object_maps)

    configure_route_node_colors(root, object_maps)
    show_only_route_object_labels(root, object_maps, valid_link_data)
    show_only_route_aircraft_tracks(root, object_maps, valid_link_data)
    _, orbit_fail_count = configure_route_satellite_graphics(
        root, object_maps, valid_link_data, scenario
    )
    # 使用实际打开的场景起点，避免加载的场景与配置时间不一致时显示时段错位。
    scene_start_time = str(scenario.StartTime)
    show_route_satellite_sensors(
        root,
        object_maps,
        valid_link_data,
        scene_start_time,
    )

    success_count, fail_count = configure_all_links(
        root,
        valid_link_data,
        object_maps,
        scene_start_time,
    )

    if orbit_fail_count:
        print(f"[展示不完整] 卫星轨道/样式配置失败 {orbit_fail_count} 项；通信连线仍按路由显示。")
    if success_count > 0:
        display_interval_count = sum(
            len(link.get("intervals", []))
            for link_type in LINK_TYPE_ORDER
            for link in valid_link_data.get(link_type, [])
        )
        print(
            f"[{'部分完成' if orbit_fail_count else '完成'}] 三维动态链路画面已就绪，共配置 {success_count} 条节点对连线，"
            f"包含 {display_interval_count} 个显示时段；"
            "同一节点对重复出现时会合并到对应连线的显示时段中。"
        )
    else:
        print("[错误] 没有成功绘制任何链路。")

    return success_count > 0 and not orbit_fail_count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="路由链路三维展示与动画控制")
    parser.add_argument(
        "--control",
        choices=("play", "pause", "reset"),
        help="只控制已有三维动画，不重新读取数据或创建链路",
    )
    args = parser.parse_args()

    success = control_stk_animation(args.control) if args.control else main()
    if not success:
        exit(1)
