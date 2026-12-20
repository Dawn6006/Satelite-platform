# -*- coding: utf-8 -*-
"""
routing_runner.py
=================

选路执行支撑模块。

本文件不再作为推荐的命令行主入口。清晰的选路主流程放在
routing_main.py 中，本文件只提供主流程需要调用的执行函数和工具函数。

主要职责：
    1. 通过 ScenarioHelper 初始化真实卫星、地面站、固定终端、飞行终端和 TTC 测控站；
    2. 每个时间步更新位置并重置切换标志，保留背景节点已有的资源占用；
    3. 基于背景跨步保留的占用调用核心算法，生成并评分独立路径候选；
    4. 对候选做方向性业务波束预检查，正式提交第一条仍可分配的路径；
    5. UI 提交后跳过 A、B，维护背景必要切换、未接入重试及停用节点资源清理；
       提供节点查找、飞行终端 TTC 展示列补充和选路结果 CSV 写出能力；
    6. 保留 run_ui_request_test()/run_ui_request_batch_test() 等兼容测试包装函数。

Python 版本：
    Python 3.8

命名说明：为兼容现有对象和 CSV，代码仍使用 ``snr_db`` 字段；当前底层公式
实际返回 C/N0（dB-Hz）。runner 只负责传递、写回和输出该兼容字段。
"""

from __future__ import annotations

import csv
import os
import sys
from copy import deepcopy
from dataclasses import dataclass, field
from shutil import rmtree
from typing import Any, Dict, List, Optional

# 确保项目根目录在搜索路径中
current_dir = os.path.dirname(os.path.abspath(__file__))
# current_dir 示例：.../Simulation_Analysis/algorithms/routing_v1
# 需要上溯 3 级到达项目根目录（routing_v1 -> algorithms -> Simulation_Analysis -> 项目根）
project_root = os.path.dirname(os.path.dirname(os.path.dirname(current_dir)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)


def _resolve_project_path(path: Any) -> str:
    """将配置中的相对路径解析为项目根目录下的绝对路径。"""
    path_str = os.fspath(path)
    if os.path.isabs(path_str):
        return os.path.normpath(path_str)
    return os.path.normpath(os.path.join(project_root, path_str))


def _format_project_path(path: Any) -> str:
    """日志中优先显示相对项目根目录的路径，便于阅读。"""
    path_str = os.path.normpath(os.fspath(path))
    resolved = _resolve_project_path(path_str)
    try:
        rel_path = os.path.relpath(resolved, project_root)
    except ValueError:
        return path_str
    if rel_path.startswith(".."):
        return path_str
    return rel_path


from Simulation_Analysis.algorithms.routing_v1.inter_system_routing import (
    RouteSearchResult,
    build_mixed_topology,
    infer_system_type,
    search_route_candidates,
)
from Simulation_Analysis.algorithms.routing_v1.routing_snr_adapter import (
    RoutingSnrLinkQualityProvider,
)
from Simulation_Analysis.algorithms.routing_v1.routing_access_capacity import (
    DETAIL_FIELDS as ACCESS_CAPACITY_DETAIL_FIELDS,
    DIRECTIONS as ACCESS_CAPACITY_DIRECTIONS,
    ENDPOINT_ROLES as ACCESS_CAPACITY_ROLES,
    STATUS_LABELS as ACCESS_CAPACITY_STATUS_LABELS,
    RouteAccessCapacityEvaluator,
)
from Simulation_Analysis.algorithms.routing_v1.routing_config import (
    ROUTING_CONFIG,
    RoutingOptions,
    build_ui_request_from_config,
)
from Config import analysis_config
from Simulation_Analysis.core.scenario_helper import ScenarioHelper

# ---------------------------------------------------------------------------
# 默认配置（从 routing_config.py 统一读取，修改参数请改 routing_config.py）
# ---------------------------------------------------------------------------

# 调试输出控制
_DEBUG_VERBOSE = False


@dataclass
class RoutingContext:
    """
    routing_v1 选路运行上下文。

    initialize_routing_context() 负责一次性构造本对象。后续主流程只需要把
    RoutingContext 传给 run_routing_time_loop() 和 write_routing_outputs()，
    避免在 routing_main.py 中散落大量节点、配置和 helper 变量。

    字段含义：
        helper/nodes_dict:
            ScenarioHelper 及其初始化得到的真实节点对象集合。
        time_indices:
            本次选路需要遍历的时间步。
        source_node/target_node:
            当前 UI 请求指定的发送端和接收端真实对象。
        leo_satellites/geo_satellites/ground_stations:
            传给核心选路算法的节点列表。TTC 查询统一通过 helper 的新版接口完成。
        snr_provider:
            RoutingSnrLinkQualityProvider；核心算法生成接入候选时用它试算链路
            C/N0 和方向性业务波束（公开字段仍沿用 snr 命名）。
        routing_options:
            本次运行唯一的不可变选路配置，集中保存所有门限、权重、链路方向和
            时延参数。核心搜索不再同时读取散落字段和 business_info。
    """

    helper: ScenarioHelper
    nodes_dict: Dict[str, List[Any]]
    ui_request: Dict[str, Any]
    time_indices: List[int]
    source_node: Any
    target_node: Any
    source_node_id: str
    target_node_id: str
    source_node_type: str
    target_node_type: str
    leo_satellites: List[Any]
    geo_satellites: List[Any]
    ground_stations: List[Any]
    snr_provider: RoutingSnrLinkQualityProvider
    routing_options: RoutingOptions
    position_dir: str
    output_dir: Optional[str]
    step_interval: int
    common_max_time_index: int
    access_capacity_evaluator: RouteAccessCapacityEvaluator = field(
        default_factory=RouteAccessCapacityEvaluator,
    )


def _load_nodes_via_scenario_helper():
    """
    通过 ScenarioHelper 初始化并加载真实节点对象。

    本函数会创建 ScenarioHelper，并依次初始化 LEO、GEO、飞行终端、固定终端、
    TTC 测控站和地面站。返回的 nodes_dict 供后续上下文初始化查找节点并构造
    卫星、地面站和 TTC 实体集合。

    返回结构与原 routing_v1 兼容：
        {
            "leo_tilted": [...], "leo_polar": [...], "geo": [...],
            "ground_station": [...], "fixed_terminal": [...],
            "flying_terminal": [...], "ttc_station": [...],
        }

    注意：本函数只负责初始化对象，不在这里执行选路。
    """
    helper = ScenarioHelper(config_module=analysis_config)
    helper.initialize_simulation_state()
    helper.initialize_leo_satellites()
    helper.initialize_geo_satellites()
    helper.initialize_flying_terminals()
    helper.initialize_fixed_terminals()
    helper.initialize_ttc_stations()
    helper.initialize_ground_stations()

    leo_tilted = []
    leo_polar = []
    for sat_id, sat_obj in helper.leo_satellite_map.items():
        if sat_id.startswith("LEO_Tilted_"):
            leo_tilted.append(sat_obj)
        elif sat_id.startswith("LEO_Polar_"):
            leo_polar.append(sat_obj)

    nodes_dict = {
        "leo_tilted": leo_tilted,
        "leo_polar": leo_polar,
        "geo": list(helper.geo_satellite_map.values()),
        "ground_station": list(helper.ground_station_map.values()),
        "fixed_terminal": list(helper.fixed_terminal_map.values()),
        "flying_terminal": list(helper.flying_terminal_map.values()),
        "ttc_station": list(helper.ttc_station_map.values()),
    }
    return nodes_dict, helper


def prepare_routing_step_state(
    helper: ScenarioHelper,
    time_index: int,
) -> None:
    """
    准备一次 UI 选路所需的时间、位置和切换标志状态。

    调用位置：
        run_single_routing_step() 的第 1 阶段。

    处理流程：
        1. 设置 ``helper.current_time``；
        2. 严格按 LEO、GEO、飞行终端、固定终端、TTC、地面站的既有顺序
           更新六类真实节点位置；
        3. 分别重置飞行终端、固定终端、地面站、TTC 的卫星切换标志；
        4. 另行重置飞行终端的 TTC 切换标志。

    参数：
        helper:
            当前时间循环唯一的 ScenarioHelper，持有全部真实场景实体。
        time_index:
            当前轨迹采样时刻，单位和项目位置数据索引一致（当前为秒索引）。

    返回值：
        无返回值。

    状态影响：
        更新 ``helper.current_time``、六类节点位置和五类切换标志；不选择服务星、
        不占用波束，也不执行背景接入或切换。

    必须保持的规则：
        本函数只准备位置和标志。run_single_routing_step() 保留背景对象的上一
        时间步资源，搜索并提交 A、B 路径，再通过 ScenarioHelper 的 *_except
        包装器维护背景必要切换及未接入节点。

    routing_v1 采用“位置准备 → UI 搜索提交 → 背景接入/切换维护”的顺序。
    排除集合防止背景维护覆盖 A、B 已有的方向性服务关系。

    本函数没有仰角门限和“是否首步”参数，因为它不做接入判断。实际门限在
    候选生成和背景节点阶段使用，背景节点根据是否已接入决定处理方式。
    """
    helper.current_time = time_index
    helper.update_leo_satellite_positions()
    helper.update_geo_satellite_positions()
    helper.update_flying_terminal_positions()
    helper.update_fixed_terminal_positions()
    helper.update_ttc_station_positions()
    helper.update_ground_station_positions()

    print("  [ScenarioHelper] 已更新节点位置；保留背景资源占用并执行 UI 选路")
    # 显式列出四类“连接卫星”的节点，避免把 all_terminals 误解为包含 TTC。
    helper.reset_handover_flags_for_flying_terminals()
    helper.reset_handover_flags_for_fixed_terminals()
    helper.reset_handover_flags_for_ground_stations()
    helper.reset_handover_flags_for_ttc_stations()
    # 这是另一条关系：飞行终端切换所连接的 TTC，而不是 TTC 切换服务卫星。
    helper.reset_fly_handover_flags_for_flying_terminals()


# ---------------------------------------------------------------------------
# 节点查找函数
# ---------------------------------------------------------------------------

def _node_id_of(node: Any) -> Optional[str]:
    """返回卫星、地面站、TTC 测控站或终端的统一节点 ID。"""
    return (
        getattr(node, "satellite_id", None)
        or getattr(node, "station_id", None)
        or getattr(node, "terminal_id", None)
    )


def _format_loaded_node_summary(nodes_dict: Dict[str, List[Any]], max_examples: int = 8) -> str:
    """格式化已加载节点数量和示例 ID，用于日志和错误提示。"""
    parts = []
    for key, node_list in nodes_dict.items():
        examples = []
        for node in node_list[:max_examples]:
            node_id = _node_id_of(node)
            if node_id:
                examples.append(node_id)
        parts.append("{}={} 示例={}".format(key, len(node_list), examples))
    return "; ".join(parts)


def find_node_by_id(nodes_dict: Dict[str, List[Any]], node_id: str) -> Any:
    """
    根据节点 ID 在节点字典中查找节点对象。

    输入参数：
        nodes_dict: dict
            节点字典，key 为节点类型，value 为节点对象列表。
        node_id: str
            节点 ID。

    返回值：
        Any
            节点对象。

    异常：
        ValueError
            未找到节点时抛出。
    """
    for node_list in nodes_dict.values():
        for node in node_list:
            if _node_id_of(node) == node_id:
                return node
    raise ValueError(
        "未找到节点: {}。当前 Position 已加载节点: {}".format(
            node_id,
            _format_loaded_node_summary(nodes_dict),
        )
    )


def find_terminal_by_id(nodes_dict: Dict[str, List[Any]], terminal_id: str) -> Any:
    """
    根据终端 ID 在节点字典中查找终端对象。

    输入参数：
        nodes_dict: dict
            节点字典。
        terminal_id: str
            终端 ID。

    返回值：
        Any
            终端对象。

    异常：
        ValueError
            未找到终端时抛出。
    """
    for key in ("fixed_terminal", "flying_terminal"):
        for terminal in nodes_dict.get(key, []):
            if terminal.terminal_id == terminal_id:
                return terminal
    raise ValueError(
        "未找到终端: {}。当前 Position 已加载终端: {}".format(
            terminal_id,
            _format_loaded_node_summary(
                {
                    "fixed_terminal": nodes_dict.get("fixed_terminal", []),
                    "flying_terminal": nodes_dict.get("flying_terminal", []),
                }
            ),
        )
    )


def get_node_type_by_id(node_id: str) -> str:
    """
    根据节点 ID 前缀推断节点类型。

    输入参数：
        node_id: str
            节点 ID 字符串。

    返回值：
        str
            节点类型字符串，可能的值包括：
            - "satellite": 卫星节点（LEO 或 GEO）
            - "ground_station": 地面站节点
            - "flying_terminal": 飞行终端节点
            - "fixed_terminal": 固定终端节点
            - "unknown": 未知节点类型
    """
    if node_id.startswith("LEO_"):
        return "satellite"  # LEO 卫星节点
    if node_id.startswith("GEO_"):
        return "satellite"  # GEO 卫星节点
    if node_id.startswith("GroundStation"):
        return "ground_station"  # 地面站节点
    if node_id.startswith("TTC_Station"):
        return "ttc_station"  # 测控站节点
    if node_id.startswith("Flying_Terminal"):
        return "flying_terminal"  # 飞行终端节点
    if node_id.startswith("Fixed_Terminal"):
        return "fixed_terminal"  # 固定终端节点
    return "unknown"  # 未知节点类型


def _evaluate_ttc_display_station_id(
    helper: ScenarioHelper,
    flying_terminal: Any,
    min_elevation_deg: float,
) -> str:
    """
    为单个飞行终端选择当前时间步可连接的 TTC 测控站。

    fill_route_display_fields() 只在选路失败时调用本函数，为
    ui_route_result.csv 中的 TTC 展示列提供值。

    只调用新版 ScenarioHelper.evaluate_ttc_access_for_flying_terminal()。由 helper
    统一遍历场景 TTC、按仰角门限过滤并选择最大仰角者；runner 不再绕过 helper
    直接调用底层 access_selection.py，也不再静默吞掉接口异常。

    返回值：
        str
            最优 TTC_Station ID；如果没有任何 TTC 达到仰角门限，则返回空字符串。

    注意：
        本函数只用于展示飞行终端沿航线连接哪个 TTC，不会改变 total_path，
        也不会参与核心路径评分。
    """
    if flying_terminal is None:
        return ""

    selection_result = helper.evaluate_ttc_access_for_flying_terminal(
        flying_terminal=flying_terminal,
        min_elevation_deg=min_elevation_deg,
    )

    if not selection_result.get("is_selected", False):
        return ""
    return selection_result.get("selected_ttc_station_id") or ""


def fill_route_display_fields(
    helper: ScenarioHelper,
    result: Dict[str, Any],
    source_node: Any,
    target_node: Any,
    min_elevation_deg: float,
) -> Dict[str, Any]:
    """
    在一次选路的第 5 阶段补齐飞行终端 TTC 展示列。

    run_single_routing_step() 在 UI 搜索、正式提交及背景维护完成后调用本函数。它只在源端或目标端
    是 Flying_Terminal 时填充对应列：
        source_flying_terminal_ttc_station_id
        target_flying_terminal_ttc_station_id

    填充逻辑：
        - 直连候选已经指定 TTC 时保留原字段，绝不重新选择覆盖；
        - 成功路径读取提交阶段已经写回飞行终端的 TTC 状态，不重复做选择；
        - 失败路径继续调用只读 TTC 评估，保持历史失败展示行为；
        - 非飞行终端侧或没有可用 TTC 时保持空字符串。

    参数与返回值：
        ``helper`` 是当前 ScenarioHelper；``source_node`` 和 ``target_node`` 是
        UI 两端真实对象；``min_elevation_deg`` 单位为度，仅用于失败路径的只读
        展示查询；``result`` 是提交阶段产生的最终结果。本函数
        原地补充并返回 ``result``；不会改写 ``total_path``、候选或 cost。

    状态影响：
        只读取飞行终端状态或执行只读评估，不写回 TTC、卫星或波束关系。

    注意：
        这两个字段只服务于前端链路展示，表示“飞行终端当前连接哪个测控站”。
        它们不插入 total_path，不参与 Dijkstra，也不参与综合 cost 评分。
    """
    result.setdefault("source_flying_terminal_ttc_station_id", "")
    result.setdefault("target_flying_terminal_ttc_station_id", "")

    source_id = _node_id_of(source_node) or result.get("source_node_id", "")
    target_id = _node_id_of(target_node) or result.get("target_node_id", "")

    def _display_ttc_id(node: Any) -> str:
        """按“成功读状态、失败只读评估”的规则取得单侧 TTC 展示 ID。"""
        if result.get("is_success", False):
            # 成功提交时 TTC 关系已由 apply_selected_route_to_scenario_helper()
            # 写回；这里只读状态，避免展示阶段再次选择出不同的 TTC。
            return getattr(node, "get_fly_serving_ttc_station_id", lambda: None)() or ""
        # 失败路径没有正式写回，继续沿用旧的只读展示查询。
        return _evaluate_ttc_display_station_id(helper, node, min_elevation_deg)

    if source_id and get_node_type_by_id(source_id) == "flying_terminal":
        if not result.get("source_flying_terminal_ttc_station_id"):
            result["source_flying_terminal_ttc_station_id"] = _display_ttc_id(source_node)
    if target_id and get_node_type_by_id(target_id) == "flying_terminal":
        if not result.get("target_flying_terminal_ttc_station_id"):
            result["target_flying_terminal_ttc_station_id"] = _display_ttc_id(target_node)
    return result


# ---------------------------------------------------------------------------
# CSV 输出
# ---------------------------------------------------------------------------

def _ensure_output_dir(output_dir: str) -> None:
    """确保输出目录存在。"""
    os.makedirs(_resolve_project_path(output_dir), exist_ok=True)


def _detect_position_common_max_time_index(position_dir: str) -> int:
    """
    根据 Position CSV 文件推断所有节点共同可用的最大时间步。

    Position 文件按时间步逐行输出，选路循环使用整数秒更新 ScenarioHelper。
    因此对每个节点文件，最大时间步为 data_row_count - 1；全局自动范围取
    所有节点文件的最小值，避免某类节点位置数据不足时越界。
    """
    max_indices: List[int] = []
    resolved_position_dir = _resolve_project_path(position_dir)
    if not os.path.isdir(resolved_position_dir):
        return 0

    for root, _, files in os.walk(resolved_position_dir):
        for filename in files:
            if not filename.lower().endswith(".csv"):
                continue
            csv_path = os.path.join(root, filename)
            try:
                with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
                    data_row_count = sum(1 for _ in f) - 1
            except OSError:
                continue
            if data_row_count <= 0:
                continue
            max_indices.append(data_row_count - 1)

    return min(max_indices) if max_indices else 0


def _write_route_result_csv(
    results: List[Dict[str, Any]],
    output_path: str,
) -> None:
    """写入 UI 主结果表，包含最优路径和两端接入链路的速率。"""
    if not results:
        return

    resolved_output_path = _resolve_project_path(output_path)
    os.makedirs(os.path.dirname(resolved_output_path), exist_ok=True)

    fieldnames = [
        "time_index",
        "source_node_id",
        "source_node_type",
        "target_node_id",
        "target_node_type",
        "total_path",
        "source_flying_terminal_ttc_station_id",
        "target_flying_terminal_ttc_station_id",
    ]

    header_labels = [
        "仿真时间", "发送节点编号", "发送节点类型", "接收节点编号",
        "接收节点类型", "完整路径", "发送端飞行终端接入测控站",
        "接收端飞行终端接入测控站",
    ]
    for role, label in zip(ACCESS_CAPACITY_ROLES, ("发送端", "接收端")):
        fieldnames.append(f"{role}_access_satellite_id")
        header_labels.append(f"{label}接入卫星编号")
    for suffix, label in (("max_rate_kbps", "最大信息速率(kbps)"), ("status", "状态")):
        for role, endpoint_label in zip(ACCESS_CAPACITY_ROLES, ("发送端", "接收端")):
            for direction, direction_label in zip(ACCESS_CAPACITY_DIRECTIONS, ("上行", "下行")):
                fieldnames.append(f"{role}_{direction}_{suffix}")
                header_labels.append(f"{endpoint_label}{direction_label}{label}")
    with open(resolved_output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writerow(dict(zip(fieldnames, header_labels)))

        for result in results:
            row = dict(result)
            # 接入星来自已提交的路径。地面站虽不评估终端速率，路径仍可能经过接入星。
            if not result.get("is_success"):
                for role in ACCESS_CAPACITY_ROLES:
                    row[f"{role}_access_satellite_id"] = None
            for access in result.get("access_capacity", ()):
                role = access["endpoint_role"]
                prefix = f'{role}_{access["direction"]}'
                row[f"{prefix}_max_rate_kbps"] = access.get("max_information_rate_kbps")
                status = access.get("status", "")
                row[f"{prefix}_status"] = ACCESS_CAPACITY_STATUS_LABELS.get(status, status)

            total_path_value = row.get("total_path")
            if isinstance(total_path_value, list):
                row["total_path"] = " -> ".join(str(node) for node in total_path_value)
            elif not isinstance(total_path_value, str):
                path_value = row.get("path")
                row["total_path"] = " -> ".join(str(node) for node in path_value) if isinstance(path_value, list) else ""
            
            if "source_node_id" not in row and "source_terminal_id" in row:
                row["source_node_id"] = row["source_terminal_id"]
            if "source_node_type" not in row and "source_terminal_id" in row:
                row["source_node_type"] = get_node_type_by_id(row["source_terminal_id"])

            if "target_node_id" not in row:
                row["target_node_id"] = row.get("target_terminal_id")
            if "target_node_type" not in row:
                row["target_node_type"] = row.get("target_terminal_type") or get_node_type_by_id(row.get("target_node_id", ""))

            writer.writerow({field: row.get(field, "") for field in fieldnames})


def _write_route_access_capacity_csv(results: List[Dict[str, Any]], output_path: str) -> None:
    """每个时刻写出两端各两个方向，保留缺失记录供曲线断线和定位原因。"""
    with open(_resolve_project_path(output_path), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=ACCESS_CAPACITY_DETAIL_FIELDS)
        writer.writeheader()
        writer.writerows(access for result in results for access in result.get("access_capacity", ()))


def _write_route_snr_csv(
    results: List[Dict[str, Any]],
    output_path: str,
) -> None:
    """写入每个时刻每条选路的发送端/接收端接入 SNR 及有效 SNR。"""
    if not results:
        return

    resolved_output_path = _resolve_project_path(output_path)
    os.makedirs(os.path.dirname(resolved_output_path), exist_ok=True)

    fieldnames = [
        "time_index",
        "source_node_id",
        "target_node_id",
        "source_access_satellite_id",
        "target_access_satellite_id",
        "source_access_snr_db",
        "target_access_snr_db",
        "effective_snr_db",
        "is_success",
    ]

    with open(resolved_output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for result in results:
            writer.writerow({field: result.get(field, "") for field in fieldnames})


def _format_full_candidate_value(value: Any) -> Any:
    """将列表和 None 等值转换为适合写入 CSV 的标量字符串。"""
    if isinstance(value, list):
        return " -> ".join(str(item) for item in value)
    if value is None:
        return ""
    return value


def _same_selected_candidate(candidate: Dict[str, Any], selected: Dict[str, Any]) -> bool:
    """判断全候选表中的某一行是否为最终选中的最优路径。"""
    if candidate is selected:
        return bool(selected.get("is_success", False))

    candidate_path = candidate.get("total_path", candidate.get("path"))
    selected_path = selected.get("total_path", selected.get("path"))
    if candidate_path != selected_path:
        return False

    for field in ("source_access_satellite_id", "target_access_satellite_id"):
        if candidate.get(field) != selected.get(field):
            return False

    candidate_cost = candidate.get("cost")
    selected_cost = selected.get("cost")
    try:
        if abs(float(candidate_cost) - float(selected_cost)) > 1e-12:
            return False
    except (TypeError, ValueError):
        if candidate_cost != selected_cost:
            return False

    return bool(selected.get("is_success", False))


def _write_route_full_candidates_csv(
    results: List[Dict[str, Any]],
    output_path: str,
) -> None:
    """按“一个时间步的一条候选路径一行”写出选路调试 CSV。

    这张表的目标不是保存所有内部变量，而是让人工排查时能够独立回答四个问题：

    1. 候选是否满足仰角、SNR、方向性波束和最大星间跳数等硬约束；
    2. 路径具体经过哪些节点、系统切换和地面中转次数是否正确；
    3. 总时延是否等于各段传播时延、处理时延和排队时延之和；
    4. cost 是否能够由归一化分项、权重和惩罚项重新计算出来。

    因此这里只保留上述核对所需字段，并主动删除以下重复/误导字段：

    - ``path``：它只是 ``total_path`` 去掉端点后的内部版本；
    - ``involved_system_types``：可由 ``path_system_sequence`` 去重得到；
    - ``access_delay_ms``、``propagation_delay_ms``：可由保留的时延分项相加得到；
    - ``effective_elevation_deg``、``min_access_elevation_deg``：都可由双端接入
      仰角直接取较小值得到；
    - 源端 Tx 波束、目标端 Rx 波束：当前单向业务实际不占用这两个方向。

    ``step_is_success`` 表示该时间步最终是否成功提交；
    ``candidate_is_feasible`` 仅表示这一行候选在路径搜索阶段是否可行。
    二者分开可以避免“最终提交失败，但候选行仍显示 is_success=True”的歧义。
    """
    if not results:
        return

    resolved_output_path = _resolve_project_path(output_path)
    os.makedirs(os.path.dirname(resolved_output_path), exist_ok=True)

    fieldnames = [
        "time_index",
        "candidate_index",
        "cost_rank",
        "selection_rank",
        "selection_priority",
        "same_leo_constellation",
        "leo_internal_ground_fallback",
        "candidate_count",
        "is_selected",
        "step_is_success",
        "candidate_is_feasible",
        "step_failure_reason",
        "source_node_id",
        "source_node_type",
        "target_node_id",
        "target_node_type",
        "source_access_satellite_id",
        "source_access_system_type",
        "source_access_system_id",
        "source_access_rx_beam_id",
        "target_access_satellite_id",
        "target_access_system_type",
        "target_access_system_id",
        "target_access_tx_beam_id",
        "path_system_sequence",
        "total_path",
        "hop_count",
        "isl_hop_count",
        "max_isl_hops",
        "system_switch_count",
        "ground_relay_count",
        "source_access_distance_m",
        "target_access_distance_m",
        "source_access_delay_ms",
        "target_access_delay_ms",
        "inter_delay_ms",
        "processing_delay_ms",
        "queue_delay_ms",
        "total_delay_ms",
        "source_elevation_deg",
        "source_elevation_threshold_deg",
        "target_elevation_deg",
        "target_elevation_threshold_deg",
        "source_access_snr_db",
        "target_access_snr_db",
        "effective_snr_db",
        "snr_threshold_db",
        "cost",
        "delay_cost",
        "snr_reward",
        "elevation_reward",
        "system_switch_cost",
        "ground_relay_cost",
        "delay_weight",
        "snr_weight",
        "elevation_weight",
        "system_switch_weight",
        "ground_relay_weight",
        "delay_reference_ms",
        "snr_ref_db",
        "elevation_reference_deg",
        "direct_link_type",
        "route_policy",
    ]

    with open(resolved_output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()

        for result in results:
            candidates = result.get("route_candidates")
            has_route_candidates = isinstance(candidates, list) and bool(candidates)
            candidate_count = len(candidates) if has_route_candidates else 0
            if not has_route_candidates:
                # 即使当前时间步连一条可行候选都没有，也写一行失败摘要，保证
                # 时间序列不会断行；此时 candidate_count=0、cost_rank 留空。
                candidates = [result]

            # candidate_index 是候选生成顺序，不等于优劣顺序。这里按最终 cost
            # 另算cost_rank；selection_rank使用提交时的优先级加cost排序，二者不能混用。
            ranked_candidates = sorted(
                (
                    candidate
                    for candidate in candidates
                    if isinstance(candidate, dict)
                    and candidate.get("is_success", False)
                    and _candidate_cost(candidate) < float("inf")
                ),
                key=_candidate_cost,
            )
            cost_rank_by_object_id = {
                id(candidate): rank
                for rank, candidate in enumerate(ranked_candidates, start=1)
            }
            selection_rank_by_object_id = {
                id(candidate): rank for rank, candidate in enumerate(
                    sorted(ranked_candidates, key=_candidate_order_key), start=1
                )
            }

            for fallback_index, candidate in enumerate(candidates):
                row = dict(candidate)
                row.setdefault("time_index", result.get("time_index", ""))
                row.setdefault("candidate_index", fallback_index)
                row.setdefault("source_node_id", result.get("source_node_id", result.get("source_terminal_id", "")))
                row.setdefault("source_node_type", result.get("source_node_type", ""))
                row.setdefault("target_node_id", result.get("target_node_id", result.get("target_terminal_id", "")))
                row.setdefault("target_node_type", result.get("target_node_type", result.get("target_terminal_type", "")))
                row["cost_rank"] = cost_rank_by_object_id.get(id(candidate), "")
                row["selection_rank"] = selection_rank_by_object_id.get(id(candidate), "")
                row["candidate_count"] = candidate_count
                row["is_selected"] = _same_selected_candidate(candidate, result)
                row["step_is_success"] = bool(result.get("is_success", False))
                row["candidate_is_feasible"] = bool(candidate.get("is_success", False))
                row["step_failure_reason"] = result.get("reason", "")

                writer.writerow({
                    field: _format_full_candidate_value(row.get(field, ""))
                    for field in fieldnames
                })


def _write_route_detail_csv(
    results: List[Dict[str, Any]],
    output_path: str,
) -> None:
    """为每条选路结果写入一行时延明细。"""
    if not results:
        return

    resolved_output_path = _resolve_project_path(output_path)
    os.makedirs(os.path.dirname(resolved_output_path), exist_ok=True)

    fieldnames = [
        "time_index",
        "source_node_id",
        "source_node_type",
        "target_node_id",
        "target_node_type",
        "total_path",
        "source_access_delay_ms",
        "target_access_delay_ms",
        "access_delay_ms",
        "processing_delay_ms",
        "total_delay_ms",
    ]

    rows = []
    for result in results:
        time_index = result.get("time_index", "")
        source_id = result.get("source_node_id", result.get("source_terminal_id", ""))
        source_type = result.get("source_node_type", get_node_type_by_id(source_id) if source_id else "")
        target_id = result.get("target_node_id", result.get("target_terminal_id", ""))
        target_type = result.get("target_node_type", result.get("target_terminal_type", get_node_type_by_id(target_id) if target_id else ""))
        total_path = result.get("total_path", result.get("path", []))
        if isinstance(total_path, (list, tuple)):
            total_path = " -> ".join(str(node_id) for node_id in total_path)
        source_access_delay_ms = result.get("source_access_delay_ms", 0.0)
        target_access_delay_ms = result.get("target_access_delay_ms", 0.0)
        access_delay_ms = result.get(
            "access_delay_ms",
            float(source_access_delay_ms or 0.0) + float(target_access_delay_ms or 0.0),
        )
        processing_delay_ms = result.get("processing_delay_ms")
        if processing_delay_ms is None and result.get("is_success"):
            processing_delay_ms = ROUTING_CONFIG["e2e_fixed_processing_delay_ms"]

        rows.append({
            "time_index": time_index,
            "source_node_id": source_id,
            "source_node_type": source_type,
            "target_node_id": target_id,
            "target_node_type": target_type,
            "total_path": total_path or "",
            "source_access_delay_ms": source_access_delay_ms,
            "target_access_delay_ms": target_access_delay_ms,
            "access_delay_ms": access_delay_ms,
            "processing_delay_ms": processing_delay_ms,
            "total_delay_ms": result.get("total_delay_ms", ""),
        })

    with open(resolved_output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _draw_delay_figures_after_routing(route_detail_path: str) -> None:
    """在选路明细 CSV 写出后生成端到端时延图。"""
    try:
        from Result_Display.Performance_Results.e2e_delay_drawer import (
            draw_e2e_delay_result,
        )

        generated = draw_e2e_delay_result(
            input_csv_path=route_detail_path,
            clear_existing=True,
        )
    except Exception as exc:
        print("[routing_runner] 警告：时延图生成失败: {}".format(exc))
        return

    print("[routing_runner] 时延图已生成:")
    for path in generated:
        print("  {}".format(_format_project_path(path)))


def _draw_access_rate_figures_after_routing(route_access_capacity_path: str) -> List[str]:
    try:
        from Result_Display.Performance_Results.route_access_rate_drawer import (
            draw_route_access_rate_result,
        )

        return [
            os.fspath(path) for path in draw_route_access_rate_result(route_access_capacity_path)
        ]
    except Exception as exc:
        print("[routing_runner] 警告：接入最大速率图生成失败: {}（明细：{}）".format(
            exc, _format_project_path(route_access_capacity_path),
        ))
        return []


# ---------------------------------------------------------------------------
# 公开编排函数：routing_main.py 只调用这一层，不直接调用下划线工具函数
# ---------------------------------------------------------------------------

def initialize_routing_context(
    position_dir: str = ROUTING_CONFIG["position_dir"],
    output_dir: Optional[str] = ROUTING_CONFIG["output_dir"],
    ui_request: Optional[Dict[str, Any]] = None,
    min_elevation_deg: float = ROUTING_CONFIG["min_elevation_deg"],
    ttc_flying_min_elevation_deg: float = ROUTING_CONFIG.get(
        "ttc_flying_min_elevation_deg",
        ROUTING_CONFIG["min_elevation_deg"],
    ),
    ttc_satellite_min_elevation_deg: float = ROUTING_CONFIG.get(
        "ttc_satellite_min_elevation_deg",
        ROUTING_CONFIG["min_elevation_deg"],
    ),
    max_leo_isl_distance_m: float = ROUTING_CONFIG["max_leo_isl_distance_m"],
    max_isl_hops: Optional[int] = ROUTING_CONFIG.get("max_isl_hops"),
    enable_snr: bool = ROUTING_CONFIG["enable_snr"],
    delay_ref_ms: float = ROUTING_CONFIG["delay_ref_ms"],
    snr_ref_db: float = ROUTING_CONFIG["snr_ref_db"],
    w_delay: float = ROUTING_CONFIG["w_delay"],
    w_snr: float = ROUTING_CONFIG["w_snr"],
    w_elevation: float = ROUTING_CONFIG["w_elevation"],
    missing_snr_score: float = ROUTING_CONFIG["missing_snr_score"],
    additional_loss_db: float = ROUTING_CONFIG["additional_loss_db"],
    log_prefix: str = "[routing_runner]",
) -> RoutingContext:
    """
    初始化一次 UI 选路运行所需的完整上下文。

    本函数是 routing_main.py 的第一层公开调用入口，内部完成：
        1. 调用 build_ui_request_from_config() 构造 UI 请求；
        2. 调用 _load_nodes_via_scenario_helper() 初始化 ScenarioHelper 和所有节点；
        3. 调用 _detect_position_common_max_time_index() 解析可用时间范围；
        4. 调用 find_node_by_id() 找到收发节点对象；
        5. 创建 RoutingSnrLinkQualityProvider，供核心算法逐候选试算 C/N0 和波束。

    配置优先级：
        UI 请求中允许覆盖的字段优先，其次使用本函数实参和 ROUTING_CONFIG 默认值。
        仰角策略将系统通用仰角用作卫星接入门限，剩余服务时长策略使用路由配置的仰角。

    参数：
        position_dir / output_dir:
            Position 输入目录与可选 CSV 输出目录；``output_dir=None`` 表示不写 CSV。
        ui_request:
            UI 端点、时间范围和允许覆盖项；``None`` 时由静态配置生成。
        min_elevation_deg / ttc_flying_min_elevation_deg /
        ttc_satellite_min_elevation_deg:
            普通卫星、TTC—飞行终端直连、TTC—卫星接入仰角门限，单位为度。
        max_leo_isl_distance_m / max_isl_hops:
            LEO 星间最大距离（米）和最大星间跳数；跳数为 ``None`` 或负数时关闭。
        enable_snr / additional_loss_db:
            是否计算候选 C/N0，以及链路预算额外损耗（dB）。关闭 C/N0 时仍查波束。
        delay_ref_ms / snr_ref_db:
            初始评分兼容参考值；普通候选最终由动态归一化覆盖。
        w_delay / w_snr / w_elevation / missing_snr_score:
            既有评分权重和链路质量缺失惩罚，不改变现有公式。
        log_prefix:
            初始化日志前缀，不进入结果和 CSV。

    返回值与状态影响：
        返回 RoutingContext。初始化真实场景对象并读取位置文件范围，但不更新到
        某个时间步、不执行路径搜索、不选择服务星，也不占用波束。

    失败处理：
        节点不存在、时间范围为空或位置数据不完整时抛出明确异常；集成错误不会
        静默退回旧 helper 或另一套算法。
    """
    if ui_request is None:
        ui_request = build_ui_request_from_config(ROUTING_CONFIG)

    print("{} 步骤 1: 初始化 ScenarioHelper 与节点对象".format(log_prefix))
    nodes_dict, helper = _load_nodes_via_scenario_helper()
    print("  节点加载摘要: {}".format(_format_loaded_node_summary(nodes_dict, max_examples=3)))

    print("{} 步骤 2: 解析时间范围与收发节点".format(log_prefix))

    # Position 目录下每类节点都有自己的位置 CSV。选路时同一个时间步需要同时读取
    # 卫星、终端、地面站、TTC 的位置，所以这里不能只看某一个文件的最大时间步，
    # 而是取所有 Position 文件共同可用的最大时间步，避免后续更新时间时越界。
    common_max_time_index = _detect_position_common_max_time_index(position_dir)

    # step_interval 控制选路采样间隔。例如 time_range=[0, 300] 且 step_interval=10，
    # 则只在 0, 10, 20, ... 300 秒执行选路，用于降低长时间仿真的计算量。
    step_interval = int(ui_request.get("step_interval", ROUTING_CONFIG["step_interval"]))

    # ui_request 的时间配置支持三种模式：
    #   1. time_range=None 且没有 time_index：
    #      自动使用 Position 数据的完整共同时间范围，即 0 ~ common_max_time_index。
    #   2. time_range=[start, end]：
    #      使用用户指定时间范围；如果超过 Position 数据上限，则截断到共同上限。
    #   3. time_index=某个整数：
    #      只计算一个时间步；如果超过 Position 数据上限，也截断到共同上限。
    #
    # 注意：这里仅解析时间步列表，不更新任何节点位置。真正的位置更新发生在
    # run_single_routing_step() -> prepare_routing_step_state() 中。
    requested_time_range = ui_request.get("time_range")

    if requested_time_range is None and "time_index" not in ui_request:
        # 模式 1：未指定单点或区间时，默认跑完整 Position 共同时间范围。
        start_time, end_time = 0, common_max_time_index
    elif requested_time_range is not None:
        # 模式 2：指定时间区间时，优先尊重用户配置，但必须保证不超过所有节点
        # Position 数据共同覆盖的上限，否则某些节点在后续时间步没有位置可用。
        start_time, end_time = requested_time_range
        if start_time > common_max_time_index:
            print("  警告: 请求起始时间步 {} 超出共同上限 {}，已截断。".format(
                start_time,
                common_max_time_index,
            ))
            start_time = common_max_time_index
        if end_time > common_max_time_index:
            print("  警告: 请求结束时间步 {} 超出共同上限 {}，已截断。".format(
                end_time,
                common_max_time_index,
            ))
            end_time = common_max_time_index
    else:
        # 模式 3：指定单个 time_index 时，只生成一个时间步，常用于前端点击某一时刻
        # 或调试某个具体时间点的路径结果。
        start_time = end_time = int(ui_request.get("time_index", 0))
        if start_time > common_max_time_index:
            print("  警告: 请求时间步 {} 超出共同上限 {}，已截断。".format(
                start_time,
                common_max_time_index,
            ))
            start_time = end_time = common_max_time_index

    # 根据解析后的起止时间和步长生成本次选路真正要遍历的时间步列表。
    # 后续 run_routing_time_loop() 会逐个取出 time_index 进行状态准备和选路。
    time_indices = list(range(int(start_time), int(end_time) + 1, step_interval))
    if not time_indices:
        raise ValueError("选路时间范围为空，请检查 routing_config.py 的 time_range 和 step_interval。")

    source_node_id = ui_request["source_node_id"]
    source_node_type = ui_request.get("source_node_type", get_node_type_by_id(source_node_id))
    # target_node_* 是当前统一名称；target_terminal_* 仅用于兼容旧 UI 请求。
    # 两者都可以指向飞行终端、固定终端、TTC 或地面站。
    target_node_id = ui_request.get("target_node_id", ui_request.get("target_terminal_id"))
    if not target_node_id:
        raise ValueError("ui_request 必须包含 target_node_id 或 target_terminal_id。")
    target_node_type = ui_request.get(
        "target_node_type",
        ui_request.get("target_terminal_type", get_node_type_by_id(target_node_id)),
    )

    ttc_flying_min_elevation_deg = float(
        ui_request.get("ttc_flying_min_elevation_deg", ttc_flying_min_elevation_deg)
    )
    ttc_satellite_min_elevation_deg = float(
        ui_request.get("ttc_satellite_min_elevation_deg", ttc_satellite_min_elevation_deg)
    )

    handover_policy = getattr(analysis_config, "handover_policy", "max_elevation")
    if handover_policy == "max_elevation":
        min_elevation_deg = analysis_config.min_elevation_deg
        ttc_satellite_min_elevation_deg = min_elevation_deg

    source_node = find_node_by_id(nodes_dict, source_node_id)
    target_node = find_node_by_id(nodes_dict, target_node_id)

    inferred_source_node_type = get_node_type_by_id(source_node_id)
    inferred_target_node_type = get_node_type_by_id(target_node_id)
    if inferred_source_node_type != "unknown" and source_node_type != inferred_source_node_type:
        print(
            "  警告: 发送端类型配置为 {}，但根据节点 ID {} 推断应为 {}，已按推断类型处理。".format(
                source_node_type,
                source_node_id,
                inferred_source_node_type,
            )
        )
        source_node_type = inferred_source_node_type
        ui_request["source_node_type"] = inferred_source_node_type
    if inferred_target_node_type != "unknown" and target_node_type != inferred_target_node_type:
        print(
            "  警告: 接收端类型配置为 {}，但根据节点 ID {} 推断应为 {}，已按推断类型处理。".format(
                target_node_type,
                target_node_id,
                inferred_target_node_type,
            )
        )
        target_node_type = inferred_target_node_type
        ui_request["target_node_type"] = inferred_target_node_type
        ui_request["target_terminal_type"] = inferred_target_node_type

    leo_satellites = nodes_dict.get("leo_tilted", []) + nodes_dict.get("leo_polar", [])
    geo_satellites = nodes_dict.get("geo", [])
    ground_stations = nodes_dict.get("ground_station", [])

    print("  发送端: {} ({})".format(source_node_id, source_node_type))
    print("  接收端: {} ({})".format(target_node_id, target_node_type))
    print("  Position 共同最大时间步: {}".format(common_max_time_index))
    print("  实际选路时间范围: {} ~ {}, 步长: {}, 时间步数: {}".format(
        time_indices[0],
        time_indices[-1],
        step_interval,
        len(time_indices),
    ))

    print("{} 步骤 3: 构造统一选路参数与 SNR provider".format(log_prefix))
    # 以下取值顺序逐项复刻旧 business_info + setdefault 流程：UI 请求中原本
    # 允许覆盖的字段仍优先，其余字段继续采用 initialize 参数或 ROUTING_CONFIG。
    routing_options = RoutingOptions(
        # 不强制把整型门限改成浮点型：CSV 历史值需要继续写成 ``10`` 而非
        # ``10.0``。数值算法本身接受 int/float，两者比较语义一致。
        min_elevation_deg=min_elevation_deg,
        ttc_flying_min_elevation_deg=float(ttc_flying_min_elevation_deg),
        ttc_satellite_min_elevation_deg=float(ttc_satellite_min_elevation_deg),
        max_leo_isl_distance_m=float(max_leo_isl_distance_m),
        max_geo_isl_distance_m=ui_request.get(
            "max_geo_isl_distance_m", ROUTING_CONFIG.get("max_geo_isl_distance_m")
        ),
        include_min_ground_path=bool(ui_request.get(
            "include_min_ground_path", ROUTING_CONFIG.get("include_min_ground_path", True)
        )),
        leo_internal_ground_fallback=bool(ui_request.get(
            "leo_internal_ground_fallback", ROUTING_CONFIG.get("leo_internal_ground_fallback", False)
        )),
        prefer_no_ground_relay=bool(ui_request.get(
            "prefer_no_ground_relay", ROUTING_CONFIG.get("prefer_no_ground_relay", False)
        )),
        max_isl_hops=ui_request.get("max_isl_hops", max_isl_hops),
        access_candidate_count=max(
            1,
            int(
                ui_request.get(
                    "access_candidate_count",
                    ROUTING_CONFIG.get("access_candidate_count", 5),
                )
            ),
        ),
        internal_path_candidate_count=max(
            1,
            int(
                ui_request.get(
                    "internal_path_candidate_count",
                    ROUTING_CONFIG.get("internal_path_candidate_count", 1),
                )
            ),
        ),
        enable_snr=bool(enable_snr),
        snr_threshold_db=(ui_request.get("snr_threshold_db") if enable_snr else None),
        delay_weight=float(w_delay),
        snr_weight=float(w_snr),
        elevation_weight=float(w_elevation),
        system_switch_weight=float(ui_request.get(
            "w_system_switch",
            ui_request.get("system_switch_weight", ROUTING_CONFIG.get("w_system_switch", 0.0)),
        )),
        ground_relay_weight=float(ui_request.get(
            "w_ground_relay",
            ui_request.get("ground_relay_weight", ROUTING_CONFIG.get("w_ground_relay", 0.0)),
        )),
        missing_snr_score=float(missing_snr_score),
        fixed_processing_delay_ms=float(ROUTING_CONFIG["e2e_fixed_processing_delay_ms"]),
        queue_delay_ms=float(ROUTING_CONFIG.get("e2e_queue_delay_ms", 0.0)),
        source_access_link_type=str(
            ui_request.get("source_access_link_type", "service_uplink")
        ),
        target_access_link_type=str(
            ui_request.get("target_access_link_type", "service_downlink")
        ),
        delay_reference_ms=float(delay_ref_ms),
        snr_reference_db=float(snr_ref_db),
        elevation_reference_deg=float(ROUTING_CONFIG["elevation_ref_deg"]),
    )

    print(
        "  规范化选路参数: 切换策略={}, 卫星仰角={:.3f}°, TTC直连仰角={:.3f}°, "
        "TTC卫星仰角={:.3f}°, C/N0={} / 门限={}, 最大ISL跳数={}, "
        "单侧接入候选数={}, 每组内部路径数={}, "
        "权重(delay/snr/elevation/switch/ground)={}/{}/{}/{}/{}, "
        "链路方向={}->{}".format(
            handover_policy,
            routing_options.min_elevation_deg,
            routing_options.ttc_flying_min_elevation_deg,
            routing_options.ttc_satellite_min_elevation_deg,
            "开启" if routing_options.enable_snr else "关闭",
            routing_options.snr_threshold_db,
            routing_options.max_isl_hops,
            routing_options.access_candidate_count,
            routing_options.internal_path_candidate_count,
            routing_options.delay_weight,
            routing_options.snr_weight,
            routing_options.elevation_weight,
            routing_options.system_switch_weight,
            routing_options.ground_relay_weight,
            routing_options.source_access_link_type,
            routing_options.target_access_link_type,
        )
    )

    print("  选路策略: 同星座LEO地面回退={}，无地面中转候选优先={}".format(
        routing_options.leo_internal_ground_fallback, routing_options.prefer_no_ground_relay
    ))
    # 即使关闭 SNR，也保留 provider 做方向性业务波束可用性检查。
    snr_provider = RoutingSnrLinkQualityProvider(
        additional_loss_db=additional_loss_db,
        scenario_helper=helper,
        calculate_snr=enable_snr,
    )
    if enable_snr:
        print("  SNR provider: 已启用，逐候选链路计算 SNR。")
    else:
        print("  SNR provider: 未启用；仍检查方向性业务波束资源。")

    return RoutingContext(
        helper=helper,
        nodes_dict=nodes_dict,
        ui_request=ui_request,
        time_indices=time_indices,
        source_node=source_node,
        target_node=target_node,
        source_node_id=source_node_id,
        target_node_id=target_node_id,
        source_node_type=source_node_type,
        target_node_type=target_node_type,
        leo_satellites=leo_satellites,
        geo_satellites=geo_satellites,
        ground_stations=ground_stations,
        snr_provider=snr_provider,
        routing_options=routing_options,
        position_dir=position_dir,
        output_dir=output_dir,
        step_interval=step_interval,
        common_max_time_index=common_max_time_index,
    )


def _build_current_ui_exclusion_sets(context: RoutingContext) -> Dict[str, set]:
    """根据当前 UI 源端/目标端类型构造 ScenarioHelper 背景批量切换的排除集合。"""
    excluded_terminal_ids = set()
    excluded_ground_station_ids = set()
    excluded_ttc_station_ids = set()

    for node_id, node_type in (
        (context.source_node_id, context.source_node_type),
        (context.target_node_id, context.target_node_type),
    ):
        if node_type in {"flying_terminal", "fixed_terminal"}:
            excluded_terminal_ids.add(node_id)
        elif node_type == "ground_station":
            excluded_ground_station_ids.add(node_id)
        elif node_type == "ttc_station":
            excluded_ttc_station_ids.add(node_id)

    return {
        "terminal": excluded_terminal_ids,
        "ground_station": excluded_ground_station_ids,
        "ttc_station": excluded_ttc_station_ids,
    }


def _is_access_object_type(node_type: str) -> bool:
    """判断节点类型是否需要把最终接入卫星写回 ScenarioHelper。"""
    return node_type in {"flying_terminal", "fixed_terminal", "ttc_station"}


def _set_terminal_current_snr_for_selected_access(
    terminal: Any,
    candidate: Dict[str, Any],
    role_name: str,
) -> None:
    """把最终选中接入段的链路预算摘要写回终端/TTC 当前状态字段。

    为兼容实体接口仍调用 ``set_current_*_snr_db``；写入数值当前实际是底层
    channel.py 返回的 C/N0（dB-Hz）。
    """
    snr_db = candidate.get("snr_db")
    snr_detail = candidate.get("snr_detail") or {}

    if role_name == "source":
        if hasattr(terminal, "set_current_uplink_snr_db"):
            terminal.set_current_uplink_snr_db(snr_db)
        if hasattr(terminal, "set_current_uplink_eirp_dbw"):
            terminal.set_current_uplink_eirp_dbw(snr_detail.get("eirp_dbw"))
        if hasattr(terminal, "set_current_uplink_g_over_t_db_per_k"):
            terminal.set_current_uplink_g_over_t_db_per_k(snr_detail.get("g_over_t_db_per_k"))
        if hasattr(terminal, "set_current_uplink_tx_gain_db"):
            terminal.set_current_uplink_tx_gain_db(snr_detail.get("tx_gain_db"))
        if hasattr(terminal, "set_current_uplink_rx_gain_db"):
            terminal.set_current_uplink_rx_gain_db(snr_detail.get("rx_gain_db"))
        if hasattr(terminal, "set_current_uplink_path_loss_db"):
            terminal.set_current_uplink_path_loss_db(snr_detail.get("path_loss_db"))
        return

    if hasattr(terminal, "set_current_downlink_snr_db"):
        terminal.set_current_downlink_snr_db(snr_db)
    if hasattr(terminal, "set_current_downlink_eirp_dbw"):
        terminal.set_current_downlink_eirp_dbw(snr_detail.get("eirp_dbw"))
    if hasattr(terminal, "set_current_downlink_g_over_t_db_per_k"):
        terminal.set_current_downlink_g_over_t_db_per_k(snr_detail.get("g_over_t_db_per_k"))
    if hasattr(terminal, "set_current_downlink_tx_gain_db"):
        terminal.set_current_downlink_tx_gain_db(snr_detail.get("tx_gain_db"))
    if hasattr(terminal, "set_current_downlink_rx_gain_db"):
        terminal.set_current_downlink_rx_gain_db(snr_detail.get("rx_gain_db"))
    if hasattr(terminal, "set_current_downlink_path_loss_db"):
        terminal.set_current_downlink_path_loss_db(snr_detail.get("path_loss_db"))


def _apply_selected_satellite_access_to_helper(
    helper: ScenarioHelper,
    node: Any,
    candidate: Optional[Dict[str, Any]],
    role_name: str,
) -> bool:
    """
    将最终选中路径的一侧方向性卫星接入正式写回 ScenarioHelper。

    role_name 为 source 时表示终端/TTC 上行接入卫星；为 target 时表示卫星下行
    到终端/TTC。候选来自 search_route_candidates() 返回的
    _source_access_candidate / _target_access_candidate。

    参数说明：
        helper:
            当前真实场景的 ScenarioHelper。
        node:
            当前路径一侧的飞行终端、固定终端或 TTC。
        candidate:
            核心选路选中的卫星接入候选，包含卫星 ID、方向性 beam_id、SNR、
            仰角、距离和链路预算明细。
        role_name:
            ``"source"`` 表示发送端，只写上行 Rx service 波束；
            ``"target"`` 表示接收端，只写下行 Tx service 波束。

    返回值：
        ``True`` 表示服务卫星和方向性波束已经正式写回；``False`` 表示候选
        不完整或 ScenarioHelper 在正式写回前发现资源已经不可用。

    注意：
        本函数不再调用 assign_default_beam_to_terminal()，也不再手工覆盖 beam_id。
        真正的终端—波束双向关系全部由 ScenarioHelper 的 routing_v1 专用接口维护。
    """
    if not candidate:
        return False

    selected_satellite_id = candidate.get("satellite_id")
    if not selected_satellite_id:
        return False

    selection_result = {
        "is_selected": True,
        "selected_satellite_id": selected_satellite_id,
        "selected_elevation_deg": candidate.get("elevation_deg"),
        "selected_distance_m": candidate.get("distance_m"),
        "selection_policy": "routing_v1_selected_route",
        "visible_candidate_infos": [
            {
                "satellite_id": selected_satellite_id,
                "elevation_deg": candidate.get("elevation_deg"),
                "distance_m": candidate.get("distance_m"),
            }
        ],
    }

    if role_name == "source":
        link_direction = "uplink"
        beam_id = candidate.get("rx_beam_id")
    elif role_name == "target":
        link_direction = "downlink"
        beam_id = candidate.get("tx_beam_id")
    else:
        raise ValueError("role_name must be 'source' or 'target'.")

    applied = helper.apply_routing_v1_directional_access_selection(
        terminal=node,
        selection_result=selection_result,
        link_direction=link_direction,
        beam_id=beam_id,
    )
    if not applied:
        return False

    _set_terminal_current_snr_for_selected_access(
        terminal=node,
        candidate=candidate,
        role_name=role_name,
    )
    return True


def _preflight_selected_satellite_access(
    helper: ScenarioHelper,
    node: Any,
    candidate: Optional[Dict[str, Any]],
    role_name: str,
) -> bool:
    """在正式写回之前，无副作用地复查一侧候选波束是否仍可分配。

    为什么需要预检查：
        候选 SNR 试算与最终路径提交是两个阶段。虽然当前程序没有并发分配，
        但终端已有连接和前序状态可能发生变化，因此提交前必须再次确认候选
        中记录的那个具体 beam_id 仍然可用，不能只确认“还有某个波束”。

    参数说明：
        helper / node / candidate:
            分别为 ScenarioHelper、当前端点对象和最终候选接入字典。
        role_name:
            source 检查候选 ``rx_beam_id``，对应终端上行；
            target 检查候选 ``tx_beam_id``，对应卫星下行。

    返回值：
        ``True``：ScenarioHelper 当前返回的可用波束与候选中的 beam_id 完全一致；
        ``False``：缺少候选、缺少 beam_id、没有可用波束或具体波束已经变化。

    状态影响：
        本函数只查询，不清理旧连接，也不占用新波束。因此返回 False 时可以
        安全尝试下一条候选路径，并完整保留上一时间步连接。
    """
    # 候选或服务星信息不完整时，不能进入正式提交阶段。
    if not candidate or not candidate.get("satellite_id"):
        return False
    # 根据路径角色确定业务方向以及候选中必须存在的 beam_id 字段。
    if role_name == "source":
        link_direction = "uplink"
        expected_beam_id = candidate.get("rx_beam_id")
    elif role_name == "target":
        link_direction = "downlink"
        expected_beam_id = candidate.get("tx_beam_id")
    else:
        raise ValueError("role_name must be 'source' or 'target'.")
    if not expected_beam_id:
        return False

    # 重新按当前场景状态查询波束，并要求与候选试算时的具体 ID 一致。
    satellite = helper.get_satellite_by_id(candidate["satellite_id"])
    available_beam = helper.get_routing_v1_directional_service_beam(
        terminal=node,
        satellite=satellite,
        link_direction=link_direction,
    )
    return (
        available_beam is not None
        and str(getattr(available_beam, "beam_id", "")) == str(expected_beam_id)
    )


def _iter_routing_v1_beams(helper: ScenarioHelper):
    """遍历当前 ScenarioHelper 中具有波束状态特征的真实波束对象并去重。

    不依赖各系统具体的波束容器字段名，因而兼容 GEO 抛物面与 LEO 相控阵对象
    的现有装配结构。该生成器只用于提交事务快照，不修改任何对象。
    """
    seen_object_ids = set()
    satellite_maps = (
        getattr(helper, "leo_satellite_map", {}),
        getattr(helper, "geo_satellite_map", {}),
    )
    for satellite_map in satellite_maps:
        for satellite in satellite_map.values():
            for value in vars(satellite).values():
                if isinstance(value, dict):
                    values = list(value.values())
                elif isinstance(value, (list, tuple, set)):
                    values = value
                else:
                    values = [value]
                for item in values:
                    if (
                        item is not None
                        and hasattr(item, "beam_id")
                        and hasattr(item, "served_terminal_ids")
                        and id(item) not in seen_object_ids
                    ):
                        seen_object_ids.add(id(item))
                        yield item


def _snapshot_routing_v1_commit_state(
    helper: ScenarioHelper,
    access_objects: List[Any],
) -> Dict[str, Any]:
    """保存一次双侧正式提交可能修改的全部关系，用于异常时原地回滚。

    终端保存完整 ``__dict__``，覆盖服务星、四类波束 ID、状态、仰角、距离、
    C/N0、天线和运行参数；卫星与波束只保存提交会修改的服务列表和活动标志。
    快照不更换真实实体对象本身，因此其它模块持有的对象引用在回滚后仍有效。
    """
    endpoint_states = [
        (access_object, deepcopy(vars(access_object)))
        for access_object in access_objects
    ]
    satellite_states = []
    for satellite_map in (
        getattr(helper, "leo_satellite_map", {}),
        getattr(helper, "geo_satellite_map", {}),
    ):
        for satellite in satellite_map.values():
            satellite_states.append(
                (
                    satellite,
                    deepcopy(getattr(satellite, "served_terminal_ids", None)),
                )
            )
    beam_states = [
        (
            beam,
            deepcopy(getattr(beam, "served_terminal_ids", None)),
            getattr(beam, "is_active", None),
        )
        for beam in _iter_routing_v1_beams(helper)
    ]
    return {
        "endpoints": endpoint_states,
        "satellites": satellite_states,
        "beams": beam_states,
    }


def _restore_routing_v1_commit_state(snapshot: Dict[str, Any]) -> None:
    """把失败提交恢复到候选尝试前；本函数只由提交异常/失败分支调用。"""
    for access_object, object_state in snapshot.get("endpoints", []):
        vars(access_object).clear()
        vars(access_object).update(deepcopy(object_state))
    for satellite, served_terminal_ids in snapshot.get("satellites", []):
        if served_terminal_ids is None:
            if hasattr(satellite, "served_terminal_ids"):
                delattr(satellite, "served_terminal_ids")
        else:
            satellite.served_terminal_ids = deepcopy(served_terminal_ids)
    for beam, served_terminal_ids, is_active in snapshot.get("beams", []):
        beam.served_terminal_ids = deepcopy(served_terminal_ids)
        if is_active is not None:
            beam.is_active = is_active


def _apply_flying_terminal_ttc_access_to_helper(
    helper: ScenarioHelper,
    flying_terminal: Any,
    min_elevation_deg: float,
) -> str:
    """通过新版 ScenarioHelper 选择当前 TTC，并写回飞行终端 fly_ 状态字段。"""
    if flying_terminal is None:
        return ""

    selection_result = helper.evaluate_ttc_access_for_flying_terminal(
        flying_terminal=flying_terminal,
        min_elevation_deg=min_elevation_deg,
    )
    helper.apply_ttc_access_selection_result_to_flying_terminal(
        flying_terminal=flying_terminal,
        selection_result=selection_result,
    )
    if not selection_result.get("is_selected", False):
        return ""
    return selection_result.get("selected_ttc_station_id") or ""


def _apply_direct_ttc_flying_access_to_helper(
    helper: ScenarioHelper,
    result: Dict[str, Any],
    source_node: Any,
    target_node: Any,
) -> None:
    """显式 TTC-Flying 直连成功时，把该指定 TTC 写回飞行终端测控接入状态。"""
    if result.get("direct_link_type") != "TTC_FLYING_DIRECT":
        return

    source_type = result.get("source_node_type")
    target_type = result.get("target_node_type")
    if source_type == "ttc_station" and target_type == "flying_terminal":
        ttc_node = source_node
        flying_node = target_node
        result["target_flying_terminal_ttc_station_id"] = _node_id_of(ttc_node) or ""
    elif source_type == "flying_terminal" and target_type == "ttc_station":
        ttc_node = target_node
        flying_node = source_node
        result["source_flying_terminal_ttc_station_id"] = _node_id_of(ttc_node) or ""
    else:
        return

    ttc_station_id = _node_id_of(ttc_node)
    selection_result = {
        "is_selected": True,
        "selected_ttc_station_id": ttc_station_id,
        "selected_elevation_deg": result.get("min_access_elevation_deg"),
        "selected_distance_m": result.get("direct_distance_m"),
        "selection_policy": "routing_v1_direct_ttc_flying",
        "visible_candidate_infos": [{"ttc_station_id": ttc_station_id}],
    }
    helper.apply_ttc_access_selection_result_to_flying_terminal(
        flying_terminal=flying_node,
        selection_result=selection_result,
    )


def apply_selected_route_to_scenario_helper(
    context: RoutingContext,
    result: Dict[str, Any],
) -> bool:
    """
    把 routing_v1 最终选中的当前 UI 路径写回 ScenarioHelper。

    候选 SNR 试算阶段不会永久修改终端状态；只有本函数在路径最终确定后，才把
    源端/目标端的服务星、波束、SNR 摘要和 TTC 接入关系正式写回。

    返回值：
        True 表示所需端点均通过预检查并完成正式写回；False 表示路径本身
        失败或至少一侧波束不可提交，调用方应继续尝试下一条候选路径。

    执行顺序：
        1. 失败结果直接返回，不改变当前 UI 端点状态；
        2. TTC—飞行终端直连只写 TTC 直连关系，不分配卫星业务波束；
        3. 普通卫星路径先同时预检查发送端上行和接收端下行；
        4. 两侧均通过后再分别正式写回方向性接入；
        5. 按 analysis_main.py 口径调用单节点上/下行 SNR 函数刷新正式状态；
        6. 最后维护飞行终端用于展示的 TTC 接入关系。
    """
    helper = context.helper

    if not result.get("is_success", False):
        return False

    if result.get("direct_link_type") == "TTC_FLYING_DIRECT":
        _apply_direct_ttc_flying_access_to_helper(
            helper=helper,
            result=result,
            source_node=context.source_node,
            target_node=context.target_node,
        )
        return True

    # 同一真实接入实体不能同时作为源端和目标端：两次方向性提交都会先清理该
    # 实体的旧关系，第二次会覆盖第一次，无法形成一致的单实体双向事务。
    if (
        _is_access_object_type(context.source_node_type)
        and _is_access_object_type(context.target_node_type)
        and context.source_node is context.target_node
    ):
        result["commit_failure_reason"] = "same_access_object_as_source_and_target"
        return False

    # 两侧都先做无写回预检查；任一侧失败时不得清理上一时间步连接。
    if _is_access_object_type(context.source_node_type) and not _preflight_selected_satellite_access(
        helper=helper,
        node=context.source_node,
        candidate=result.get("_source_access_candidate"),
        role_name="source",
    ):
        return False
    if _is_access_object_type(context.target_node_type) and not _preflight_selected_satellite_access(
        helper=helper,
        node=context.target_node,
        candidate=result.get("_target_access_candidate"),
        role_name="target",
    ):
        return False

    access_objects = []
    if _is_access_object_type(context.source_node_type):
        access_objects.append(context.source_node)
    if (
        _is_access_object_type(context.target_node_type)
        and all(context.target_node is not item for item in access_objects)
    ):
        access_objects.append(context.target_node)
    old_satellite_ids = {
        id(access_object): (
            access_object.get_serving_satellite_id()
            if callable(getattr(access_object, "get_serving_satellite_id", None))
            else getattr(access_object, "serving_satellite_id", None)
        )
        for access_object in access_objects
    }
    snapshot = _snapshot_routing_v1_commit_state(helper, access_objects)

    # 从第一次有状态写回到正式 C/N0 刷新结束构成一个事务。任何一侧失败或链路
    # 预算异常都会恢复两侧、卫星和波束快照，让上层安全尝试下一条 cost 候选。
    try:
        if _is_access_object_type(context.source_node_type):
            if not _apply_selected_satellite_access_to_helper(
                helper=helper,
                node=context.source_node,
                candidate=result.get("_source_access_candidate"),
                role_name="source",
            ):
                raise RuntimeError("source_directional_access_commit_failed")

        if _is_access_object_type(context.target_node_type):
            if not _apply_selected_satellite_access_to_helper(
                helper=helper,
                node=context.target_node,
                candidate=result.get("_target_access_candidate"),
                role_name="target",
            ):
                raise RuntimeError("target_directional_access_commit_failed")

        additional_loss_db = float(
            getattr(context.snr_provider, "additional_loss_db", 0.0) or 0.0
        )
        source_snr = None
        target_snr = None
        if context.routing_options.enable_snr and _is_access_object_type(context.source_node_type):
            source_snr = helper.calculate_terminal_uplink_snr(
                terminal=context.source_node,
                additional_loss_db=additional_loss_db,
            )
            if source_snr is None:
                raise RuntimeError("source_formal_cn0_refresh_failed")
        if context.routing_options.enable_snr and _is_access_object_type(context.target_node_type):
            target_snr = helper.calculate_terminal_downlink_snr(
                terminal=context.target_node,
                additional_loss_db=additional_loss_db,
            )
            if target_snr is None:
                raise RuntimeError("target_formal_cn0_refresh_failed")
    except Exception as exc:
        _restore_routing_v1_commit_state(snapshot)
        result["commit_failure_reason"] = str(exc)
        return False

    if context.routing_options.enable_snr and _is_access_object_type(context.source_node_type):
        result["source_access_snr_db"] = source_snr
    if context.routing_options.enable_snr and _is_access_object_type(context.target_node_type):
        result["target_access_snr_db"] = target_snr

    # 标志只在两侧提交和正式 C/N0 刷新全部成功后落地；首次接入和保持原星均为 False。
    for access_object in access_objects:
        helper.finalize_routing_v1_handover_flag(
            access_object=access_object,
            old_satellite_id=old_satellite_ids[id(access_object)],
        )

    if result.get("direct_link_type") != "TTC_FLYING_DIRECT":
        if context.source_node_type == "flying_terminal":
            result["source_flying_terminal_ttc_station_id"] = _apply_flying_terminal_ttc_access_to_helper(
                helper=helper,
                flying_terminal=context.source_node,
                min_elevation_deg=context.routing_options.ttc_flying_min_elevation_deg,
            )
        if context.target_node_type == "flying_terminal":
            result["target_flying_terminal_ttc_station_id"] = _apply_flying_terminal_ttc_access_to_helper(
                helper=helper,
                flying_terminal=context.target_node,
                min_elevation_deg=context.routing_options.ttc_flying_min_elevation_deg,
            )
    return True


def _candidate_cost(candidate: Dict[str, Any]) -> float:
    """读取候选路径 cost，并转换为可稳定排序的浮点数。

    正常候选的 cost 是数值，数值越小优先级越高。如果字段缺失、为 None 或
    不能转换为 float，则返回正无穷，使异常候选排到最后，而不是让排序过程
    抛出 TypeError 中断整个时间步。本函数不修改候选字典。
    """
    try:
        return float(candidate.get("cost"))
    except (TypeError, ValueError):
        return float("inf")


def _candidate_order_key(candidate):
    """与候选CSV的selection_rank使用同一排序口径；cost_rank仍保留原含义。"""
    return candidate.get("selection_priority", 0), _candidate_cost(candidate)


def commit_best_route_candidate(
    context: RoutingContext,
    search_result: RouteSearchResult,
) -> Dict[str, Any]:
    """按候选优先级、综合代价顺序提交第一条可分配路径。

    调用位置：
        ``run_single_routing_step()`` 的第三阶段，在只读候选搜索完成后、背景节点
        处理之前调用。本函数是当前时间步唯一决定最终 UI 路径的入口。

    参数说明：
        context:
            当前时间步的 RoutingContext，包含 ScenarioHelper、源/目标真实对象、
            SNR 配置及全部场景节点。
        search_result:
            ``search_route_candidates()`` 返回的独立搜索结果。候选字典内部不再
            嵌套候选列表，因此不会形成循环引用。

    返回值：
        - 搜索本身已失败：返回原失败字段，不写场景状态；
        - TTC—飞行终端直连：写回直连关系后返回独立最终结果；
        - 普通卫星路径：返回第一条预检查和正式写回均成功候选的独立副本；
        - 所有候选均无法提交：返回 is_success=False，并保留原 route_candidates
          供 CSV 排查，失败原因固定为方向性业务波束不可分配。

    状态安全：
        每条候选在正式写回前都会调用无副作用预检查。预检查失败只会继续下一
        候选，不会清理源端或目标端的上一连接；因此全部候选失败时旧连接保留。

    与 cost 的关系：
        本函数不重新计算 cost，只对核心算法已经计算好的候选按selection_priority、cost升序尝试，
        默认所有候选同级，选择综合代价最低的可提交路径；启用无地面中转优先时才分层。
    """
    # 搜索阶段已经失败时，不得进入资源写回；原失败字段保持不变。
    if search_result.failure_result is not None:
        return search_result.failure_result

    route_candidates = search_result.candidates
    if not route_candidates:
        raise ValueError("successful route search must contain non-empty candidates")

    # 显式 TTC—飞行终端直连没有卫星接入段，也没有第二条卫星候选可回退。
    if route_candidates[0].get("direct_link_type") == "TTC_FLYING_DIRECT":
        direct_candidate = route_candidates[0]
        apply_selected_route_to_scenario_helper(context, direct_candidate)
        final_result = dict(direct_candidate)
        final_result["route_candidates"] = route_candidates
        return final_result

    # 默认所有候选同级，按综合代价排序；资源失败时继续尝试下一条。
    ordered_candidates = sorted(
        (
            candidate
            for candidate in route_candidates
            if isinstance(candidate, dict) and candidate.get("is_success", False)
        ),
        key=_candidate_order_key,
    )
    # apply_selected_route_to_scenario_helper() 内部先预检查；失败则安全尝试下一条。
    for candidate in ordered_candidates:
        if apply_selected_route_to_scenario_helper(context, candidate):
            final_result = dict(candidate)
            final_result["route_candidates"] = route_candidates
            return final_result

    # 所有候选都无法正式分配时，只构造失败结果，不清理旧服务关系。
    failure_result = dict(ordered_candidates[0])
    failure_result.update(
        {
            "is_success": False,
            "reason": "no route with allocatable directional service beams",
            "route_candidates": route_candidates,
        }
    )
    return failure_result


def _refresh_background_terminal_params_after_ui_route(
    context: RoutingContext,
    exclusions: Dict[str, set],
) -> None:
    """为 UI 选路后保持连接或完成接入/切换的背景终端刷新所属系统参数。

    调用位置：
        update_background_nodes_after_ui_route() 完成背景接入/切换维护后调用。

    参数：
        context:
            当前运行上下文，提供唯一 ScenarioHelper。
        exclusions:
            按节点类别划分的 UI 端点 ID 集合；这些节点必须跳过，防止背景维护
            抢占或改写 UI 端点自身维护的服务星和方向性业务波束。
    状态影响：
        只调用 ScenarioHelper 已有的单终端天线参数和运行参数刷新函数；不分配
        任何波束。背景 Flying/Fixed/TTC 在实际接入或切换时，已通过 routing_v1
        专用 ``*_except`` 函数立即完成四束分配；保持原连接时直接沿用已有四束。
        若此处再次调用分束函数，会造成同一对象二次分束和资源泄漏。
    """
    helper = context.helper

    for terminal_map, excluded_ids in (
        (helper.flying_terminal_map, exclusions["terminal"]),
        (helper.fixed_terminal_map, exclusions["terminal"]),
        (helper.ttc_station_map, exclusions["ttc_station"]),
    ):
        for terminal in terminal_map.values():
            terminal_id = _node_id_of(terminal)
            if terminal_id in excluded_ids:
                continue
            if getattr(terminal, "state", None) != "CONNECTED":
                continue
            helper.update_antenna_params_for_terminal_by_serving_system(terminal)
            helper.update_terminal_runtime_params_for_terminal_by_serving_system(terminal)


def update_background_nodes_after_ui_route(
    context: RoutingContext,
) -> None:
    """
    在 UI 路径提交后维护非 UI 背景节点的持续接入和必要切换。

    调用位置：
        run_single_routing_step() 完成 UI 搜索和提交之后调用。

    参数：
        context:
            持有当前 UI 两端、ScenarioHelper 和统一 RoutingOptions 的运行上下文。
    使用 scenario_helper.py 中 routing_v1 专用区域的 ``*_except`` wrapper，跳过
    当前 UI 源端/目标端。包装器直接调用正常仿真已有的候选准入、apply 和立即
    四束分配函数，没有在 runner 中复制波束选择或接入算法。

    已接入背景节点保留上一时间步的服务星和波束，仅在已有切换规则要求时
    尝试切换。先维护已有连接，再仅为未接入节点尝试初始接入，避免新接入节点
    在同一步立即被再次切换。全部背景流程跳过 A、B；GroundStation 和
    Flying-TTC 仍保持各自原有资源规则。首次接入失败的节点会在后续步重试。
    初始接入包装器显式启用 preserve_existing_connections=True，停用节点仍清理。
    本阶段释放或新增的背景资源在下一时间步才参与 UI 搜索；首步背景尚未接入时，
    仍先执行 UI 选路。本函数复用现有切换失败保持连接规则，不强制释放失效链路。
    """
    helper = context.helper
    exclusions = _build_current_ui_exclusion_sets(context)

    print("  [ScenarioHelper] 保留背景连接，维护必要切换与未接入节点（跳过当前 UI 端点）")
    helper.handover_trigger_for_flying_terminal_except(
        excluded_terminal_ids=exclusions["terminal"],
    )
    helper.handover_trigger_for_fixed_terminal_except(
        excluded_terminal_ids=exclusions["terminal"],
    )
    helper.handover_trigger_for_ground_station_except(
        excluded_station_ids=exclusions["ground_station"],
    )
    helper.handover_trigger_for_ttc_station_except(
        excluded_station_ids=exclusions["ttc_station"],
    )
    helper.handover_trigger_for_flying_terminal_ttc_station_except(
        excluded_terminal_ids=exclusions["terminal"],
    )
    helper.update_flying_terminal_access_selection_except(
        min_elevation_deg=context.routing_options.min_elevation_deg,
        excluded_terminal_ids=exclusions["terminal"],
        preserve_existing_connections=True,
    )
    helper.update_fixed_terminal_access_selection_except(
        min_elevation_deg=context.routing_options.min_elevation_deg,
        excluded_terminal_ids=exclusions["terminal"],
        preserve_existing_connections=True,
    )
    helper.update_ground_station_access_selection_except(
        min_elevation_deg=context.routing_options.min_elevation_deg,
        excluded_station_ids=exclusions["ground_station"],
        preserve_existing_connections=True,
    )
    helper.update_ttc_station_access_selection_except(
        min_elevation_deg=context.routing_options.ttc_satellite_min_elevation_deg,
        excluded_station_ids=exclusions["ttc_station"],
        preserve_existing_connections=True,
    )
    helper.update_flying_terminal_ttc_access_selection_except(
        fly_min_elevation_deg=context.routing_options.ttc_flying_min_elevation_deg,
        excluded_terminal_ids=exclusions["terminal"],
        preserve_existing_connections=True,
    )

    _refresh_background_terminal_params_after_ui_route(
        context=context,
        exclusions=exclusions,
    )


def _search_route_for_target(context: RoutingContext, target_node: Any) -> RouteSearchResult:
    return search_route_candidates(
        source_node=context.source_node,
        target_node=target_node,
        leo_satellites=context.leo_satellites,
        geo_satellites=context.geo_satellites,
        ground_stations=context.ground_stations,
        scenario_helper=context.helper,
        link_quality_provider=context.snr_provider,
        options=context.routing_options,
    )


def _collect_flying_terminal_route_previews(
    context: RoutingContext,
    time_index: int,
    batch_results: Dict[str, List[Dict[str, Any]]],
) -> None:
    """在主路径提交前，用当前资源状态试算其他飞行终端的路径。"""
    for target_node in context.nodes_dict["flying_terminal"]:
        target_id = _node_id_of(target_node)
        if not target_id or target_id in (context.source_node_id, context.target_node_id):
            continue

        search_result = _search_route_for_target(context, target_node)
        failure = search_result.failure_result
        best = min(search_result.candidates, key=_candidate_order_key) if failure is None else {}
        batch_results.setdefault(target_id, []).append({
            "time_index": time_index,
            "source_node_id": context.source_node_id,
            "target_node_id": target_id,
            "total_path": " -> ".join(best.get("total_path", [])),
            "total_delay_ms": best.get("total_delay_ms", ""),
            "status": "no_route" if failure is not None else "candidate_found",
            "reason": failure.get("reason", "") if failure is not None else "",
        })


def run_single_routing_step(
    context: RoutingContext,
    time_index: int,
    step_idx: int,
    *,
    batch_results: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """
    在保留背景资源占用的情况下执行一个时间步的端到端选路。

    参数：
        context:
            initialize_routing_context() 创建的运行上下文，其中 routing_options
            是本时间循环唯一配置来源。
        time_index:
            当前位置数据时间索引。
        step_idx:
            当前循环中的从零开始序号；背景按连接状态维护，不按该序号重建连接。
        batch_results:
            提供时，且 UI 接收端为飞行终端，在提交前追加其他飞行终端的试算结果。

    返回值：
        返回可直接写入现有 CSV 的最终结果。成功和失败结果都包含端点与时间
        字段；最终结果保留 ``route_candidates``，但候选内部不再嵌套该字段。

    状态影响与失败处理：
        位置更新后保留所有背景接入资源，UI 搜索看到上一时间步保留的真实占用。
        UI 候选只试算并恢复，正式提交由快照保护。随后维护背景必要切换和未接入
        节点，未触发切换的已连接背景节点不清理、不重复分配。

    严格调用顺序：
        1. prepare_routing_step_state()
           更新全网位置并重置切换标志；
        2. search_route_candidates()
           完成 TTC 直连优先、卫星回退、候选枚举、Dijkstra 和综合评分，只返回
           独立候选列表或搜索失败结果，不修改真实服务关系；
        3. commit_best_route_candidate()
           按候选优先级和综合代价预检查真实波束，正式提交第一条仍可分配的候选；
        4. 评估最终路径两端的接入能力，记录正式值和只读补算值；
        5. update_background_nodes_after_ui_route()
           跳过 A、B，保留背景连接并维护必要切换；未接入对象尝试初始接入；
        6. fill_route_display_fields()
           补充飞行终端当前连接 TTC 的展示列。

    首个时间步若背景均未接入，仍先完成 UI 选路再进行背景初始接入。
    排除集合保证背景维护不会覆盖 A、B 的方向性服务关系。
    """
    prepare_routing_step_state(
        helper=context.helper,
        time_index=time_index,
    )

    # 背景占用跨步保留，未接入节点在每步 UI 选路后重试。
    _ = step_idx

    search_result = _search_route_for_target(context, context.target_node)
    if batch_results is not None and context.target_node_type == "flying_terminal":
        _collect_flying_terminal_route_previews(context, time_index, batch_results)

    result = commit_best_route_candidate(
        context=context,
        search_result=search_result,
    )

    result["time_index"] = time_index
    result.setdefault("source_node_id", context.source_node_id)
    result.setdefault("source_node_type", context.source_node_type)
    result.setdefault("target_node_id", context.target_node_id)
    result.setdefault("target_node_type", context.target_node_type)
    # 保留旧输出字段，避免现有 CSV/UI 消费方中断；核心选路只使用 target_node_*。
    result.setdefault("target_terminal_id", context.target_node_id)
    result.setdefault("target_terminal_type", context.target_node_type)

    # 以 UI 刚提交时的资源状态补算，结果只用于输出。
    result["access_capacity"] = context.access_capacity_evaluator.evaluate_selected_route_access_capacity(
        context, result,
    )

    # 无论 UI 是否成功，都维护背景连接；只有接入/切换才按需更新资源。
    update_background_nodes_after_ui_route(context=context)

    fill_route_display_fields(
        helper=context.helper,
        result=result,
        source_node=context.source_node,
        target_node=context.target_node,
        min_elevation_deg=context.routing_options.ttc_flying_min_elevation_deg,
    )
    return result


def run_routing_time_loop(
    context: RoutingContext,
    log_prefix: str = "[routing_runner]",
    *,
    batch_results: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> List[Dict[str, Any]]:
    """
    按 RoutingContext.time_indices 循环执行选路。

    routing_main.py 调用本函数即可完成全部时间步选路；本函数逐步调用
    run_single_routing_step()、收集结果并打印成功/失败日志，但不直接写 CSV。
    batch_results 用于按接收端收集其他飞行终端的试算行，返回值仍为 UI 主结果。
    """
    print("{} 步骤 4: 按时间步准备 ScenarioHelper 状态并执行选路".format(log_prefix))
    all_results: List[Dict[str, Any]] = []

    for step_idx, time_index in enumerate(context.time_indices):
        print("{} 处理时间步: {}".format(log_prefix, time_index))
        result = run_single_routing_step(
            context=context,
            time_index=time_index,
            step_idx=step_idx,
            batch_results=batch_results,
        )
        all_results.append(result)

        if result.get("is_success", False):
            path_str = " -> ".join(result.get("total_path", []))
            print("  选路成功: {}".format(path_str))
        else:
            print("  选路失败: {}".format(result.get("reason", "unknown")))

    return all_results


def write_flying_terminal_batch_outputs(
    batch_results: Dict[str, List[Dict[str, Any]]],
    output_dir: Optional[str],
) -> Optional[str]:
    """清空批量结果目录，再将本次逐秒试算表直接写入该目录。"""
    if not batch_results or output_dir is None:
        return None

    output_root = os.path.realpath(_resolve_project_path(output_dir))
    batch_root = os.path.join(output_root, "batch_flying_terminals")
    if os.path.normcase(os.path.realpath(batch_root)) != os.path.normcase(batch_root):
        raise ValueError("批量结果目录指向其他位置，无法清理：{}".format(batch_root))
    if os.path.isdir(batch_root):
        rmtree(batch_root)
    _ensure_output_dir(batch_root)
    fieldnames = (
        "time_index", "source_node_id", "target_node_id", "total_path",
        "total_delay_ms", "status", "reason",
    )
    for target_id, rows in batch_results.items():
        output_path = os.path.join(batch_root, "{}.csv".format(target_id))
        with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    return batch_root


def write_routing_outputs(
    results: List[Dict[str, Any]],
    output_dir: Optional[str],
    result_filename: str = "ui_route_result.csv",
    detail_filename: str = "ui_route_detail.csv",
    snr_filename: str = "ui_route_SNR.csv",
    full_candidates_filename: str = "ui_route_full_candidates.csv",
    write_full_candidates: bool = ROUTING_CONFIG.get("write_full_candidates_csv", False),
    draw_delay_figures: bool = True,
    log_prefix: str = "[routing_runner]",
) -> Dict[str, Any]:
    """
    统一写出选路结果文件。

    调用关系：
        _write_route_result_csv(): UI 总览表；
        _write_route_detail_csv(): 时延拆分表；
        _write_route_snr_csv(): 接入链路 SNR 摘要表；
        _write_route_access_capacity_csv(): 两端各方向接入能力明细；
        _write_route_full_candidates_csv(): 可选候选路径调试表；
        _draw_delay_figures_after_routing(): 可选生成端到端时延图。
        _draw_access_rate_figures_after_routing(): 自动生成接入最大速率图。
    """
    if output_dir is None:
        return {
            "route_result_path": None,
            "route_detail_path": None,
            "route_snr_path": None,
            "route_full_candidates_path": None,
            "route_access_capacity_path": None,
            "route_access_rate_picture_paths": [],
        }

    print("{} 步骤 5: 写出选路结果 CSV".format(log_prefix))
    _ensure_output_dir(output_dir)

    route_result_path = os.path.join(output_dir, result_filename)
    route_detail_path = os.path.join(output_dir, detail_filename)
    route_snr_path = os.path.join(output_dir, snr_filename)
    route_access_capacity_path = os.path.join(output_dir, "ui_route_access_capacity.csv")

    _write_route_result_csv(results, route_result_path)
    _write_route_detail_csv(results, route_detail_path)
    _write_route_snr_csv(results, route_snr_path)
    _write_route_access_capacity_csv(results, route_access_capacity_path)

    route_full_candidates_path = None
    if write_full_candidates:
        route_full_candidates_path = os.path.join(output_dir, full_candidates_filename)
        _write_route_full_candidates_csv(results, route_full_candidates_path)

    if draw_delay_figures:
        _draw_delay_figures_after_routing(route_detail_path)

    access_rate_picture_paths = _draw_access_rate_figures_after_routing(route_access_capacity_path)
    return {
        "route_result_path": route_result_path,
        "route_detail_path": route_detail_path,
        "route_snr_path": route_snr_path,
        "route_full_candidates_path": route_full_candidates_path,
        "route_access_capacity_path": route_access_capacity_path,
        "route_access_rate_picture_paths": access_rate_picture_paths,
    }


# ---------------------------------------------------------------------------
# 模拟 UI 请求测试函数
# ---------------------------------------------------------------------------

def run_ui_request_test(
    position_dir: str = ROUTING_CONFIG["position_dir"],
    ui_request: Optional[Dict[str, Any]] = None,
    min_elevation_deg: float = ROUTING_CONFIG["min_elevation_deg"],
    ttc_flying_min_elevation_deg: float = ROUTING_CONFIG.get(
        "ttc_flying_min_elevation_deg",
        ROUTING_CONFIG["min_elevation_deg"],
    ),
    ttc_satellite_min_elevation_deg: float = ROUTING_CONFIG.get(
        "ttc_satellite_min_elevation_deg",
        ROUTING_CONFIG["min_elevation_deg"],
    ),
    max_leo_isl_distance_m: float = ROUTING_CONFIG["max_leo_isl_distance_m"],
    max_isl_hops: Optional[int] = ROUTING_CONFIG.get("max_isl_hops"),
    output_dir: Optional[str] = None,
    enable_snr: bool = ROUTING_CONFIG["enable_snr"],
    delay_ref_ms: float = ROUTING_CONFIG["delay_ref_ms"],
    snr_ref_db: float = ROUTING_CONFIG["snr_ref_db"],
    w_delay: float = ROUTING_CONFIG["w_delay"],
    w_snr: float = ROUTING_CONFIG["w_snr"],
    w_elevation: float = ROUTING_CONFIG["w_elevation"],
    missing_snr_score: float = ROUTING_CONFIG["missing_snr_score"],
    additional_loss_db: float = ROUTING_CONFIG["additional_loss_db"],
) -> List[Dict[str, Any]]:
    """
    模拟 UI 请求执行选路测试，支持按时间范围循环。

    输入参数：
        position_dir: str
            Position 目录绝对路径。
        ui_request: dict
            UI 请求数据字典，包含以下字段：
            - source_node_id: 发送端节点 ID
            - source_node_type: 发送端类型（可选）
            - target_node_id / target_terminal_id: 接收端节点 ID
            - target_node_type / target_terminal_type: 接收端类型（可选）
            - time_index: 单个仿真时间步（可选，与 time_range 二选一）
            - time_range: 仿真时间范围，格式为 [start_time, end_time]（可选）
            - step_interval: 选路步长间隔，默认 1
        min_elevation_deg: float
            最小接入仰角门限，单位度。
        max_leo_isl_distance_m: float
            LEO-LEO 星间链路距离异常检查阈值，单位米。
        output_dir: str or None
            输出目录路径。若为 None，不输出 CSV。

    返回值：
        list
            每个时间步的选路结果列表。
    """
    context = initialize_routing_context(
        position_dir=position_dir,
        output_dir=output_dir,
        ui_request=ui_request,
        min_elevation_deg=min_elevation_deg,
        ttc_flying_min_elevation_deg=ttc_flying_min_elevation_deg,
        ttc_satellite_min_elevation_deg=ttc_satellite_min_elevation_deg,
        max_leo_isl_distance_m=max_leo_isl_distance_m,
        max_isl_hops=max_isl_hops,
        enable_snr=enable_snr,
        delay_ref_ms=delay_ref_ms,
        snr_ref_db=snr_ref_db,
        w_delay=w_delay,
        w_snr=w_snr,
        w_elevation=w_elevation,
        missing_snr_score=missing_snr_score,
        additional_loss_db=additional_loss_db,
        log_prefix="[run_ui_request_test]",
    )

    print("\n[run_ui_request_test] 开始执行选路仿真:")
    print("  发送端: {} ({})".format(context.source_node_id, context.source_node_type))
    print("  接收端: {} ({})".format(context.target_node_id, context.target_node_type))
    print("  时间范围: {} 到 {}".format(context.time_indices[0], context.time_indices[-1]))
    print("  步长间隔: {}".format(context.step_interval))
    print("  总时间步数: {}".format(len(context.time_indices)))
    print("")

    all_results = run_routing_time_loop(
        context=context,
        log_prefix="[run_ui_request_test]",
    )

    if output_dir is not None:
        write_routing_outputs(
            results=all_results,
            output_dir=output_dir,
            log_prefix="[run_ui_request_test]",
        )
        print("\n[run_ui_request_test] 结果已保存到: {}".format(output_dir))

    return all_results


def run_ui_request_batch_test(
    position_dir: str = ROUTING_CONFIG["position_dir"],
    ui_requests: Optional[List[Dict[str, Any]]] = None,
    min_elevation_deg: float = ROUTING_CONFIG["min_elevation_deg"],
    ttc_flying_min_elevation_deg: float = ROUTING_CONFIG.get(
        "ttc_flying_min_elevation_deg",
        ROUTING_CONFIG["min_elevation_deg"],
    ),
    ttc_satellite_min_elevation_deg: float = ROUTING_CONFIG.get(
        "ttc_satellite_min_elevation_deg",
        ROUTING_CONFIG["min_elevation_deg"],
    ),
    max_leo_isl_distance_m: float = ROUTING_CONFIG["max_leo_isl_distance_m"],
    max_isl_hops: Optional[int] = ROUTING_CONFIG.get("max_isl_hops"),
    output_dir: Optional[str] = None,
    enable_snr: bool = ROUTING_CONFIG["enable_snr"],
    delay_ref_ms: float = ROUTING_CONFIG["delay_ref_ms"],
    snr_ref_db: float = ROUTING_CONFIG["snr_ref_db"],
    w_delay: float = ROUTING_CONFIG["w_delay"],
    w_snr: float = ROUTING_CONFIG["w_snr"],
    w_elevation: float = ROUTING_CONFIG["w_elevation"],
    missing_snr_score: float = ROUTING_CONFIG["missing_snr_score"],
    additional_loss_db: float = ROUTING_CONFIG["additional_loss_db"],
) -> List[Dict[str, Any]]:
    """
    批量执行 UI 请求测试。

    输入参数：
        position_dir: str
            Position 目录绝对路径。
        ui_requests: list
            UI 请求数据列表。
        min_elevation_deg: float
            最小接入仰角门限，单位度。
        max_leo_isl_distance_m: float
            LEO-LEO 星间链路距离异常检查阈值，单位米。
        output_dir: str or None
            输出目录路径。若为 None，不输出 CSV。

    返回值：
        list
            全部选路结果列表。
    """
    # 如果没传 ui_requests，就用 routing_config 构建一个单请求列表
    if ui_requests is None or len(ui_requests) == 0:
        ui_requests = [build_ui_request_from_config(ROUTING_CONFIG)]

    all_results = []

    for idx, ui_request in enumerate(ui_requests):
        print("\n[run_ui_request_batch_test] 处理请求 {}/{}".format(idx + 1, len(ui_requests)))
        results = run_ui_request_test(
            position_dir=position_dir,
            ui_request=ui_request,
            min_elevation_deg=min_elevation_deg,
            ttc_flying_min_elevation_deg=ttc_flying_min_elevation_deg,
            ttc_satellite_min_elevation_deg=ttc_satellite_min_elevation_deg,
            max_leo_isl_distance_m=max_leo_isl_distance_m,
            max_isl_hops=max_isl_hops,
            output_dir=None,
            enable_snr=enable_snr,

            delay_ref_ms=delay_ref_ms,
            snr_ref_db=snr_ref_db,
            w_delay=w_delay,
            w_snr=w_snr,
            w_elevation=w_elevation,
            missing_snr_score=missing_snr_score,
            additional_loss_db=additional_loss_db,
        )
        all_results.extend(results)

    if output_dir is not None:
        write_routing_outputs(
            results=all_results,
            output_dir=output_dir,
            write_full_candidates=ROUTING_CONFIG.get("write_full_candidates_csv", False),
            log_prefix="[run_ui_request_batch_test]",
        )
        print("\n[run_ui_request_batch_test] 结果已保存到: {}".format(output_dir))

    return all_results


TEST_REQUESTS = []
